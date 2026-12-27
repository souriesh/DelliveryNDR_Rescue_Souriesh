import asyncio
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from alembic import command
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

import main
from api.ndrs import poller as poller_module
from api.ndrs.models import IngestionRun, NDREvent, QuarantinedNDR
from api.ndrs.poller import Poller
from api.ndrs.routes import router
from api.ndrs.service import ingest_records, normalise_phone
from tests.database import alembic_config, prepare, with_database
from tests.fakes import FakeFeed, FakeTime, make_client

PHONE = "9999988888"
NAME = "Asha Test"
LINE1 = "1 Secret Street"
CUSTOMER_DATA = (PHONE, NAME, LINE1, "400021")


def ndr(number=1, **changes):
    record = {
        "ndr_id": f"NDR{number}",
        "awb": f"DLV{number}",
        "brand": "Plum",
        "reason_code": "ADDRESS_ISSUE",
        "courier_remark": "Pincode mismatch",
        "attempt_no": 1,
        "attempted_at": "2026-12-20T01:03:51.567Z",
        "payment_mode": "COD",
        "cod_amount": 399,
        "customer": {"name": NAME, "phone": PHONE, "preferred_language": None},
        "address": {"line1": LINE1, "city": "Mumbai", "pincode": "400021"},
        "items": [{"sku": "SKU1", "name": "Kurta", "qty": 1}],
    }
    return record | changes


def ndrs(start, stop):
    return [ndr(i) for i in range(start, stop)]


async def new_run(sessions, tenant="t1"):
    async with sessions.begin() as session:
        run = IngestionRun(tenant_id=tenant, kind="full", status="running")
        session.add(run)
        await session.flush()
        return run.id


async def ingest(sessions, *records, tenant="t1"):
    run_id = await new_run(sessions, tenant)
    async with sessions.begin() as session:
        counts = await ingest_records(session, list(records), tenant_id=tenant, run_id=run_id)
    return counts.accepted, counts.duplicate, counts.quarantined


async def rows(sessions, model):
    async with sessions() as session:
        return list(await session.scalars(select(model).order_by(model.id)))


async def count(sessions, model):
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model))


# Storing


def test_valid_record_is_stored_completely():
    async def body(sessions):
        assert await ingest(sessions, ndr()) == (1, 0, 0)
        [event] = await rows(sessions, NDREvent)
        assert (event.ndr_id, event.awb, event.phone, event.pincode) == ("NDR1", "DLV1", PHONE, "400021")
        assert event.attempted_at == datetime(2026, 12, 20, 1, 3, 51, 567000, tzinfo=UTC)
        assert event.items == [{"sku": "SKU1", "name": "Kurta", "qty": 1}]
        assert event.warnings == []

    with_database(body)


def test_same_ndr_is_stored_once():
    async def body(sessions):
        assert await ingest(sessions, ndr(1), ndr(1)) == (1, 1, 0)
        assert await ingest(sessions, ndr(1), ndr(2)) == (1, 1, 0)
        assert await count(sessions, NDREvent) == 2

    with_database(body)


def test_new_ndr_on_a_known_awb_is_stored():
    async def body(sessions):
        assert await ingest(sessions, ndr(1, awb="SAME"), ndr(2, awb="SAME", attempt_no=2)) == (2, 0, 0)

    with_database(body)


def test_tenants_do_not_share_ndr_ids():
    async def body(sessions):
        assert await ingest(sessions, ndr(1), tenant="t1") == (1, 0, 0)
        assert await ingest(sessions, ndr(1), tenant="t2") == (1, 0, 0)

    with_database(body)


def test_concurrent_inserts_store_one_copy():
    async def body(sessions):
        results = await asyncio.gather(*(ingest(sessions, *ndrs(0, 20)) for _ in range(5)))
        assert sum(accepted for accepted, _, _ in results) == 20
        assert await count(sessions, NDREvent) == 20

    with_database(body)


# Validation


@pytest.mark.parametrize(
    "record, reason",
    [
        (None, "record:model_type"),
        ("text", "record:model_type"),
        ({k: v for k, v in ndr().items() if k != "ndr_id"}, "ndr_id:missing"),
        (ndr(ndr_id=""), "ndr_id:string_pattern_mismatch"),
        (ndr(ndr_id=7), "ndr_id:string_type"),
        (ndr(awb="has space"), "awb:string_pattern_mismatch"),
        (ndr(brand=" "), "brand:string_pattern_mismatch"),
        (ndr(brand="a\x00b"), "brand:value_error"),
        (ndr(attempt_no=0), "attempt_no:greater_than_equal"),
        (ndr(attempt_no="1"), "attempt_no:int_type"),
        (ndr(attempted_at="yesterday"), "attempted_at:datetime_from_date_parsing"),
        (ndr(attempted_at="2026-12-20T01:03:51"), "attempted_at:timezone_aware"),
        (ndr(attempted_at=(datetime.now(UTC) + timedelta(days=1)).isoformat()), "attempted_at:in_future"),
        (ndr(cod_amount=-1), "cod_amount:greater_than_equal"),
        (ndr(cod_amount=10**12), "cod_amount:decimal_max_digits"),
        (ndr(customer=None), "customer:model_type"),
        (ndr(customer={"name": NAME}), "customer.phone:missing"),
        (ndr(customer={"name": NAME, "phone": "12345"}), "customer.phone:invalid"),
        (ndr(items=[{"sku": "S", "name": "N", "qty": "many"}]), "items.0.qty:int_parsing"),
    ],
)
def test_bad_record_is_quarantined_and_the_rest_of_the_page_is_stored(record, reason):
    async def body(sessions):
        assert await ingest(sessions, ndr(100), record, ndr(200)) == (2, 0, 1)
        [bad] = await rows(sessions, QuarantinedNDR)
        assert bad.reasons == [reason]

    with_database(body)


@pytest.mark.parametrize(
    "changes, warnings",
    [
        ({"reason_code": "BRAND_NEW_REASON"}, ["unknown_reason_code"]),
        ({"customer": {"name": "", "phone": PHONE, "preferred_language": "fr"}}, ["unknown_language"]),
        ({"courier_remark": None}, []),
        ({"address": {"line1": "", "city": "Mumbai", "pincode": "4000"}}, []),  # the NDR may be about this
        ({"extra_field": 1}, []),
    ],
)
def test_odd_but_usable_record_is_stored(changes, warnings):
    async def body(sessions):
        assert await ingest(sessions, ndr(**changes)) == (1, 0, 0)
        [event] = await rows(sessions, NDREvent)
        assert event.warnings == warnings

    with_database(body)


@pytest.mark.parametrize(
    "phone, expected",
    [
        (PHONE, PHONE),
        (f"+91 {PHONE}", PHONE),
        (f"91{PHONE}", PHONE),
        (f"0{PHONE}", PHONE),
        ("99999-88888", PHONE),
        ("1999988888", None),
        ("99999888", None),
        ("call me", None),
    ],
)
def test_normalise_phone(phone, expected):
    assert normalise_phone(phone) == expected


# Quarantine


def test_repeated_bad_record_updates_one_row():
    async def body(sessions):
        for _ in range(3):
            await ingest(sessions, ndr(attempt_no=0), ndr(attempt_no=0))
        [bad] = await rows(sessions, QuarantinedNDR)
        assert bad.times_seen == 3
        assert bad.last_run_id == 3

    with_database(body)


def test_quarantined_record_is_resolved_once_fixed_and_reopened_if_it_returns():
    async def body(sessions):
        await ingest(sessions, ndr(attempt_no=0))
        assert await ingest(sessions, ndr()) == (1, 0, 0)
        [bad] = await rows(sessions, QuarantinedNDR)
        assert bad.resolved_at is not None

        await ingest(sessions, ndr(attempt_no=0))
        [bad] = await rows(sessions, QuarantinedNDR)
        assert bad.resolved_at is None

    with_database(body)


def test_quarantine_holds_no_customer_data():
    async def body(sessions):
        misplaced = ndr(ndr_id=PHONE, awb=LINE1, attempt_no=PHONE)
        await ingest(sessions, misplaced)
        [bad] = await rows(sessions, QuarantinedNDR)
        text = str({c.name: getattr(bad, c.name) for c in QuarantinedNDR.__table__.columns})
        assert not any(value in text for value in CUSTOMER_DATA)

    with_database(body)


# Polling


async def with_poller(sessions, handler, body):
    fake = FakeTime()
    async with make_client(handler, fake) as tms:
        poller = Poller(tms, sessions, "t1", clock=fake.clock)
        return await body(poller, fake)


def test_full_scan_then_rescan_adds_nothing():
    async def body(sessions):
        async def scans(poller, fake):
            assert await poller.full_scan()
            assert await poller.full_scan()

        await with_poller(sessions, FakeFeed(ndrs(0, 120)), scans)
        first, second = await rows(sessions, IngestionRun)
        assert (first.status, first.pages, first.fetched, first.accepted) == ("completed", 3, 120, 120)
        assert (second.accepted, second.duplicate) == (0, 120)
        assert first.finished_at is not None
        assert await count(sessions, NDREvent) == 120

    with_database(body)


def test_failure_mid_scan_keeps_earlier_pages_and_the_next_scan_recovers():
    down = [True]
    feed = FakeFeed(ndrs(0, 120))

    def flaky(request):
        if request.url.params["page"] == "2" and down[0]:
            return httpx.Response(500)
        return feed(request)

    async def body(sessions):
        async def scans(poller, fake):
            assert not await poller.full_scan()
            assert await count(sessions, NDREvent) == 50
            down[0] = False
            assert await poller.full_scan()

        await with_poller(sessions, flaky, scans)
        failed, recovered = await rows(sessions, IngestionRun)
        assert failed.status == "failed"
        assert failed.error == "TMS unavailable after 5 attempts (last: 500)"
        assert (recovered.status, recovered.accepted, recovered.duplicate) == ("completed", 70, 50)

    with_database(body)


def test_page_and_its_counters_are_saved_together(monkeypatch):
    """A crash while saving a page must leave neither its NDRs nor its counts."""
    real, calls = ingest_records, []

    async def crash_on_page_two(*args, **kwargs):
        counts = await real(*args, **kwargs)
        calls.append(counts)
        if len(calls) == 2:
            raise RuntimeError("crash")
        return counts

    monkeypatch.setattr(poller_module, "ingest_records", crash_on_page_two)

    async def body(sessions):
        async def crash_then_restart(poller, fake):
            with pytest.raises(RuntimeError):
                await poller.full_scan()
            [run] = await rows(sessions, IngestionRun)
            assert (run.status, run.pages, run.accepted) == ("running", 1, 50)
            assert await count(sessions, NDREvent) == 50
            assert await poller.full_scan()

        await with_poller(sessions, FakeFeed(ndrs(0, 100)), crash_then_restart)
        crashed, restarted = await rows(sessions, IngestionRun)
        assert crashed.status == "interrupted"
        assert restarted.accepted == 50
        assert await count(sessions, NDREvent) == 100

    with_database(body)


def test_ndrs_missed_when_pages_shift_are_stored_by_the_next_scan():
    def close_first_50(records):
        del records[:50]

    async def body(sessions):
        async def scans(poller, fake):
            await poller.full_scan()
            assert await count(sessions, NDREvent) == 100
            await poller.full_scan()

        await with_poller(sessions, FakeFeed(ndrs(0, 150), before={2: close_first_50}), scans)
        assert await count(sessions, NDREvent) == 150

    with_database(body)


def test_schedule_uses_tail_checks_between_full_scans():
    async def body(sessions):
        feed = FakeFeed(ndrs(0, 120))

        async def schedule(poller, fake):
            await poller.run_once()
            feed.records.append(ndr(120))
            fake.now += 60
            await poller.run_once()
            assert await count(sessions, NDREvent) == 121
            fake.now += 240
            await poller.run_once()

        await with_poller(sessions, feed, schedule)
        assert [run.kind for run in await rows(sessions, IngestionRun)] == ["full", "tail", "full"]

    with_database(body)


def test_failed_full_scan_is_retried_at_the_next_turn():
    async def body(sessions):
        async def schedule(poller, fake):
            await poller.run_once()
            await poller.run_once()

        await with_poller(sessions, lambda request: httpx.Response(401, json={}), schedule)
        runs = await rows(sessions, IngestionRun)
        assert [(run.kind, run.status) for run in runs] == [("full", "failed"), ("full", "failed")]
        assert "401" in runs[0].error

    with_database(body)


def test_database_failure_does_not_stop_polling_or_log_customer_data(monkeypatch, caplog):
    caplog.set_level("DEBUG")
    errors = []

    async def body(sessions):
        async def broken(session, records, **kwargs):
            # A real database error whose statement holds customer data.
            row = {"tenant_id": None, "phone": PHONE, "customer_name": NAME, "address_line1": LINE1}
            try:
                await session.execute(NDREvent.__table__.insert().values(**row))
            except IntegrityError as exc:
                errors.append(str(exc))
                raise

        monkeypatch.setattr(poller_module, "ingest_records", broken)

        async def schedule(poller, fake):
            await poller.run_once()  # does not raise

        await with_poller(sessions, FakeFeed(ndrs(0, 1)), schedule)

    with_database(body)
    assert "Ingestion failed: IntegrityError" in caplog.text
    assert not any(value in caplog.text + errors[0] for value in CUSTOMER_DATA)


def test_webhook_wakes_the_poller(monkeypatch):
    monkeypatch.setattr(poller_module, "MIN_GAP", 0.0)

    async def body(sessions):
        feed = FakeFeed(ndrs(0, 1))

        async def wait_for(condition):
            async with asyncio.timeout(5):
                while not await condition():
                    await asyncio.sleep(0.01)

        async def schedule(poller, fake):
            async def stored(expected):
                return await count(sessions, NDREvent) == expected

            polling = asyncio.create_task(poller.run_forever())
            await wait_for(lambda: stored(1))
            feed.records.append(ndr(1))
            async with api_client(sessions, poller) as client:
                response = await client.post("/ndrs/webhook", content=b"not json")
                assert response.status_code == 202
            await wait_for(lambda: stored(2))  # far sooner than the 60 second schedule
            polling.cancel()

        await with_poller(sessions, feed, schedule)

    with_database(body)


def test_the_feed_is_checked_again_and_again_by_itself(monkeypatch):
    monkeypatch.setattr(poller_module, "MIN_GAP", 0.0)
    monkeypatch.setattr(poller_module, "TAIL_CHECK_EVERY", 0.02)

    async def body(sessions):
        feed = FakeFeed(ndrs(0, 1))

        async def schedule(poller, fake):
            polling = asyncio.create_task(poller.run_forever())
            async with asyncio.timeout(5):
                while len(feed.pages) < 4:
                    await asyncio.sleep(0.01)
            polling.cancel()

        await with_poller(sessions, feed, schedule)

    with_database(body)


def test_a_test_ndr_is_created_in_the_tms_and_fetched_from_the_feed(monkeypatch):
    monkeypatch.setattr(poller_module, "MIN_GAP", 0.0)

    async def body(sessions):
        feed = FakeFeed(ndrs(0, 120))
        sent = []

        def tms(request):
            if request.method == "GET":
                return feed(request)
            sent.append((request.url.path, json.loads(request.content)))
            feed.records.append(ndr(500))
            return httpx.Response(201, json=ndr(500))

        async def schedule(poller, fake):
            await poller.run_once()  # knows where the feed ends
            fake.now += 1000  # a full scan is due, but the demo should not wait for it
            async with api_client(sessions, poller) as client:
                client._transport.app.state.tms = poller._tms
                wanted = {"reason_code": "COD_NOT_READY", "language": "ta"}
                assert (await client.post("/ndrs/test", json=wanted)).json() == {"ndr_id": "NDR500"}
                assert (await client.post("/ndrs/test", json=wanted | {"language": "fr"})).status_code == 422
                polling = asyncio.create_task(poller.run_forever())
                async with asyncio.timeout(5):
                    while await count(sessions, NDREvent) < 121:
                        await asyncio.sleep(0.01)
            polling.cancel()
            assert sent == [("/v1/sandbox/ndr", wanted | {"customer_name": "Test Customer"})]
            assert feed.pages == [1, 2, 3, 3]

        await with_poller(sessions, tms, schedule)

    with_database(body)


# API


def api_client(sessions, poller=None):
    app = FastAPI()
    app.include_router(router)
    app.add_api_route("/health", main.health)
    app.state.sessions, app.state.tenant_id, app.state.poller = sessions, "t1", poller
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def test_api_reports_state_without_customer_data():
    async def body(sessions):
        newest = ndr(2, attempted_at="2026-12-21T00:00:00Z")
        await ingest(sessions, ndr(1), newest, ndr(3, attempt_no=0))
        await ingest(sessions, ndr(9), tenant="other")

        async with api_client(sessions) as client:
            listed = (await client.get("/ndrs", params={"limit": 1})).json()
            status = (await client.get("/ndrs/ingestion")).json()
            quarantine = (await client.get("/ndrs/quarantine")).json()
            assert (await client.get("/ndrs", params={"limit": 101})).status_code == 422
            for query, found in (
                ({"search": "dlv1"}, ["NDR1"]),
                ({"search": "NDR2"}, ["NDR2"]),
                ({"search": "%"}, []),
                ({"brand": "Plum", "reason": "ADDRESS_ISSUE"}, ["NDR2", "NDR1"]),
                ({"brand": "boAt"}, []),
            ):
                reply = (await client.get("/ndrs", params=query)).json()
                assert [item["ndr_id"] for item in reply["items"]] == found, query
                assert (reply["brands"], reply["total"]) == (["Plum"], len(found))
            assert (await client.get("/health")).json() == {"database": "ok"}

        assert listed["total"] == 2
        assert [item["ndr_id"] for item in listed["items"]] == ["NDR2"]
        assert (status["ndrs"], status["quarantined"], len(status["recent_runs"])) == (2, 1, 1)
        assert quarantine[0]["ndr_id"] == "NDR3"
        assert quarantine[0]["reasons"] == ["attempt_no:greater_than_equal"]
        text = f"{listed} {status} {quarantine}"
        assert not any(value in text for value in CUSTOMER_DATA)

    with_database(body)


def test_health_reports_an_unavailable_database():
    def broken():
        raise OSError("connection refused")

    async def body():
        async with api_client(broken) as client:
            response = await client.get("/health")
            assert response.status_code == 503
            assert response.json() == {"database": "unavailable"}

    asyncio.run(body())


# Migrations


def test_migrations_match_the_models_and_can_be_undone():
    prepare()
    config = alembic_config()
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
