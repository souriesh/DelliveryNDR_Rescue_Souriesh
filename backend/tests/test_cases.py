"""Rescue rules and TMS writes, against a fake TMS that allows what the real one allows."""

import asyncio
import contextlib
import json
import logging
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from api.cases import service
from api.cases.models import AuditEvent, OptOut, RescueCase, TMSOperation
from api.cases.routes import router
from api.cases.rules import IST, available_slots, slot_problem
from api.cases.schemas import ResolutionBody
from api.cases.writer import Writer
from api.ndrs.models import IngestionRun, NDREvent
from api.ndrs.service import ingest_records
from integrations.tms.models import Slot
from tests.database import with_database
from tests.fakes import FakeTime, FakeTMS, make_client

NOW = datetime(2026, 12, 23, 9, 0, tzinfo=IST)  # a Wednesday
TOMORROW = "2026-12-24"
PHONE = "9999988888"

parse = TypeAdapter(ResolutionBody).validate_python
RESCHEDULE = parse({"type": "reschedule", "date": TOMORROW, "slot": "morning"})
OTHER_SLOT = parse({"type": "reschedule", "date": TOMORROW, "slot": "evening"})
ADDRESS_BODY = {
    "type": "correct_address",
    "line1": "Flat 302, Secret Apartments",
    "landmark": "SBI ATM",
    "pincode": "400021",
    "date": TOMORROW,
    "slot": "morning",
}
ADDRESS = parse(ADDRESS_BODY)
PAY = parse({"type": "pay_online", "date": TOMORROW, "slot": "morning"})
RTO = parse({"type": "return_to_origin", "reason": "no_longer_wants", "confirmed": True})


class World:
    """One stored NDR, the fake TMS and the writer, sharing a clock the test controls."""

    def __init__(self, sessions):
        self.sessions = sessions
        self.fake = FakeTMS()
        self.tms = make_client(self.fake, FakeTime())
        self.now = NOW
        self.writer = self.new_writer()

    def new_writer(self):
        return Writer(self.tms, self.sessions, "t1", now=lambda: self.now)

    async def store(self, ndr_id="NDR1", awb="DLV1", attempted_at="2026-12-22T05:00:00Z", **changes):
        record = {
            "ndr_id": ndr_id,
            "awb": awb,
            "brand": "Plum",
            "reason_code": "ADDRESS_ISSUE",
            "attempt_no": 1,
            "attempted_at": attempted_at,
            "payment_mode": "COD",
            "cod_amount": 399,
            "customer": {"name": "Asha Test", "phone": PHONE},
            "address": {"line1": "1 Secret Street", "city": "Mumbai", "pincode": "400021"},
            "items": [],
        }
        async with self.sessions.begin() as session:
            run = IngestionRun(tenant_id="t1", kind="full", status="running")
            session.add(run)
            await session.flush()
            counts = await ingest_records(session, [record | changes], tenant_id="t1", run_id=run.id)
            assert counts.quarantined == 0

    async def choose(self, choice, ndr_id="NDR1", tenant="t1"):
        await service.choose_resolution(
            self.sessions, self.tms, tenant, ndr_id, choice, actor="console", now=self.now
        )

    async def stop(self, ndr_id="NDR1"):
        await service.opt_out(self.sessions, "t1", ndr_id, actor="console", now=self.now)

    async def rows(self, model):
        async with self.sessions() as session:
            return list(await session.scalars(select(model).order_by(model.id)))

    async def case(self):
        [case] = await self.rows(RescueCase)
        return case

    async def operations(self):
        return [(op.kind, op.status, op.error) for op in await self.rows(TMSOperation)]


def rescue(body):
    """Run a test against one stored NDR."""

    async def run(sessions):
        world = World(sessions)
        await world.store()
        await body(world)

    with_database(run)


# Date rules


@pytest.mark.parametrize(
    ("now", "day", "slot", "problem"),
    [
        ("2026-12-23T09:00", "2026-12-23", "morning", None),
        ("2026-12-23T11:59", "2026-12-23", "morning", None),
        ("2026-12-23T12:00", "2026-12-23", "morning", "slot_passed"),
        ("2026-12-23T16:00", "2026-12-23", "afternoon", "slot_passed"),
        ("2026-12-23T19:59", "2026-12-23", "evening", None),
        ("2026-12-23T20:00", "2026-12-23", "evening", "slot_passed"),
        ("2026-12-23T09:00", "2026-12-22", "evening", "date_in_past"),
        ("2026-12-23T09:00", "2026-12-26", "evening", None),
        ("2026-12-23T09:00", "2026-12-27", "evening", "date_too_far"),
        ("2026-12-24T09:00", "2026-12-27", "evening", "no_sunday_delivery"),
        ("2026-12-27T09:00", "2026-12-27", "evening", "no_sunday_delivery"),
        ("2026-12-31T09:00", "2027-01-02", "morning", None),
        # Just after midnight in India it is still the day before in UTC.
        ("2026-12-24T00:01", "2026-12-23", "evening", "date_in_past"),
        ("2026-12-24T00:01", "2026-12-24", "morning", None),
        ("2026-12-23T00:01", "2026-12-26", "morning", None),
    ],
)
def test_slot_rules_use_india_time(now, day, slot, problem):
    moment = datetime.fromisoformat(now).replace(tzinfo=IST).astimezone(UTC)
    assert slot_problem(date.fromisoformat(day), Slot(slot), moment) == problem


def test_available_slots_leave_out_sunday_and_past_slots():
    now = datetime(2026, 12, 24, 13, 0, tzinfo=IST)  # Thursday, so Sunday is 3 days ahead
    assert available_slots(now) == [
        (date(2026, 12, 24), [Slot.AFTERNOON, Slot.EVENING]),
        (date(2026, 12, 25), list(Slot)),
        (date(2026, 12, 26), list(Slot)),
    ]


# Requests


@pytest.mark.parametrize(
    "body",
    [
        ADDRESS_BODY | {"line1": "Secret Apartments"},  # no house number
        ADDRESS_BODY | {"landmark": "  "},
        ADDRESS_BODY | {"landmark": "-"},
        ADDRESS_BODY | {"pincode": "40002"},
        ADDRESS_BODY | {"pincode": "4000211"},
        {k: v for k, v in ADDRESS_BODY.items() if k != "slot"},
        {"type": "reschedule", "date": TOMORROW, "slot": "night"},
        {"type": "return_to_origin", "reason": "no_longer_wants"},
        {"type": "return_to_origin", "reason": "no_longer_wants", "confirmed": False},
        {"type": "return_to_origin", "confirmed": True},
        {"type": "refund"},
    ],
)
def test_incomplete_requests_are_refused(body):
    with pytest.raises(ValidationError):
        parse(body)


@pytest.mark.parametrize(
    "line1, allowed", [("1 Secret Street", True), ("Flat 302, Secret Apartments", False)]
)
def test_only_the_house_we_have_may_go_without_a_landmark(line1, allowed):
    async def body(world):
        choice = parse({k: v for k, v in ADDRESS_BODY.items() if k != "landmark"} | {"line1": line1})
        if allowed:
            await world.choose(choice)
            await world.writer.run_due()
            assert world.fake.actions() == ["address", "reattempt"]
            assert "landmark" not in world.fake.applied[0][1]
        else:
            with pytest.raises(service.NotAllowed, match="landmark_required"):
                await world.choose(choice)

    rescue(body)


def test_address_does_not_appear_in_repr():
    assert "Secret" not in repr(ADDRESS) and "SBI" not in repr(ADDRESS) and "400021" not in repr(ADDRESS)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"pincode": "110001"}, "pincode_not_serviceable"),
        ({"pincode": "999998"}, "pincode_not_valid"),
        ({"date": "2026-12-22"}, "date_in_past"),
        ({"date": "2026-12-27"}, "date_too_far"),
    ],
)
def test_refused_choice_saves_nothing(changes, code):
    async def body(world):
        with pytest.raises(service.NotAllowed, match=code):
            await world.choose(parse(ADDRESS_BODY | changes))
        await world.writer.run_due()
        assert world.fake.calls == []
        assert await world.operations() == [] and await world.rows(RescueCase) == []

    rescue(body)


def test_only_the_latest_ndr_of_a_shipment_can_be_acted_on():
    async def body(world):
        await world.store("NDR2", attempted_at="2026-12-22T09:00:00Z")
        with pytest.raises(service.NotAllowed, match="newer_ndr_exists"):
            await world.choose(RESCHEDULE)
        await world.choose(RESCHEDULE, "NDR2")
        await world.writer.run_due()
        assert world.fake.actions() == ["reattempt"]

    rescue(body)


def test_prepaid_order_cannot_switch_to_prepaid():
    async def body(world):
        await world.store("NDR2", awb="DLV2", payment_mode="PREPAID")
        with pytest.raises(service.NotAllowed, match="not_cash_on_delivery"):
            await world.choose(PAY, "NDR2")

    rescue(body)


def test_another_tenants_ndr_is_unknown():
    async def body(world):
        with pytest.raises(service.UnknownNDR):
            await world.choose(RESCHEDULE, tenant="t2")

    rescue(body)


# Writing


@pytest.mark.parametrize(
    ("choice", "actions"),
    [
        (RESCHEDULE, ["reattempt"]),
        (ADDRESS, ["address", "reattempt"]),
        (PAY, ["payment-mode", "reattempt"]),
        (RTO, ["rto"]),
    ],
)
def test_choice_is_written_in_order_and_then_resolved(choice, actions):
    async def body(world):
        await world.choose(choice)
        assert (await world.case()).status == "writing"  # not resolved before the TMS confirms
        await world.writer.run_due()
        assert world.fake.actions() == actions
        assert (await world.case()).status == "resolved"
        assert {status for _, status, _ in await world.operations()} == {"succeeded"}
        await world.writer.run_due()
        assert len(world.fake.calls) == len(actions)

    rescue(body)


def test_address_keeps_the_known_city_unless_one_is_given():
    async def body(world):
        await world.choose(ADDRESS)
        await world.writer.run_due()
        assert world.fake.applied[0][1] == {
            "line1": "Flat 302, Secret Apartments",
            "landmark": "SBI ATM",
            "city": "Mumbai",
            "pincode": "400021",
        }

    rescue(body)


def test_repeated_and_concurrent_requests_make_one_booking():
    async def body(world):
        await asyncio.gather(*[world.choose(RESCHEDULE) for _ in range(10)])
        await asyncio.gather(world.writer.run_due(), world.writer.run_due())
        await world.choose(RESCHEDULE)
        await world.writer.run_due()
        assert world.fake.actions() == ["reattempt"] and len(world.fake.calls) == 1
        assert (await world.case()).status == "resolved"

    rescue(body)


def test_concurrent_different_choices_make_one_booking():
    async def body(world):
        await asyncio.gather(world.choose(RESCHEDULE), world.choose(OTHER_SLOT), world.choose(RTO))
        await world.writer.run_due()
        assert len(world.fake.applied) == 1
        case = await world.case()
        assert (case.status, case.handoff_reason) == ("operations", "change_requested")

    rescue(body)


def test_concurrent_choices_on_an_existing_case_take_turns():
    async def body(world):
        [ndr] = await world.rows(NDREvent)
        async with world.sessions.begin() as session:
            session.add(RescueCase(tenant_id="t1", ndr_event_id=ndr.id))
        await asyncio.gather(*[world.choose(choice) for choice in (RESCHEDULE, OTHER_SLOT, RTO)])
        await world.writer.run_due()
        assert len(world.fake.applied) == 1
        assert (await world.case()).handoff_reason == "change_requested"

    rescue(body)


@pytest.mark.parametrize("change", [OTHER_SLOT, RTO, PAY])
def test_change_after_booking_goes_to_operations(change):
    async def body(world):
        await world.choose(RESCHEDULE)
        await world.writer.run_due()
        await world.choose(change)
        await world.writer.run_due()
        assert world.fake.actions() == ["reattempt"]
        case = await world.case()
        assert (case.status, case.handoff_reason) == ("operations", "change_requested")
        assert case.resolution["slot"] == "morning"  # what was booked, not what was asked later

    rescue(body)


@pytest.mark.parametrize("kinds", [("reattempt", "reattempt"), ("reattempt", "rto"), ("address", "address")])
def test_database_refuses_a_second_final_write(kinds):
    async def body(world):
        await world.stop()
        case = await world.case()
        with pytest.raises(IntegrityError):
            async with world.sessions.begin() as session:
                for number, kind in enumerate(kinds):
                    session.add(
                        TMSOperation(case_id=case.id, kind=kind, params={}, idempotency_key=str(number))
                    )

    rescue(body)


# Failures


@pytest.mark.parametrize("choice", [RESCHEDULE, ADDRESS, PAY, RTO])
@pytest.mark.parametrize("fault", ["500", "timeout", "lost"])
def test_every_write_survives_a_failure_without_repeating(choice, fault):
    """Fault the last write for the client's 5 tries, then let the next round finish."""

    async def body(world):
        last = {"return_to_origin": "rto"}.get(choice.type, "reattempt")
        world.fake.faults[last] = [fault] * 5
        await world.choose(choice)
        await world.writer.run_due()
        case = await world.case()
        assert case.status == "writing" and case.failures == 1 and case.last_error

        await world.writer.run_due()  # not due yet
        assert (await world.case()).failures == 1

        world.now += timedelta(seconds=31)
        await world.writer.run_due()
        case = await world.case()
        assert (case.status, case.failures, case.last_error) == ("resolved", 0, None)
        assert world.fake.actions().count(last) == 1
        assert len({key for action, key in world.fake.calls if action == last}) == 1

    rescue(body)


def test_waits_get_longer_up_to_a_limit():
    async def body(world):
        await world.choose(RTO)
        waits = []
        for _ in range(7):
            world.fake.faults["DLV1"] = ["500"] * 5  # the shipment read
            await world.writer.run_due()
            case = await world.case()
            waits.append((case.next_try_at - world.now).total_seconds())
            world.now = case.next_try_at
        assert waits == [30, 60, 120, 240, 480, 900, 900]
        assert world.fake.calls == []  # never writes without first reading the shipment

    rescue(body)


@pytest.mark.parametrize("lost", [True, False])
def test_restart_finishes_a_write_that_was_cut_off(lost):
    """Cancel mid-write, as a shutdown does, before or after the TMS applied it."""

    async def body(world):
        reached = asyncio.Event()
        real = world.tms.schedule_reattempt

        async def cut_off(*args, **kwargs):
            if lost:
                await real(*args, **kwargs)
            reached.set()
            await asyncio.Event().wait()

        await world.choose(ADDRESS)
        world.tms.schedule_reattempt = cut_off
        running = asyncio.create_task(world.writer.run_forever())
        await asyncio.wait_for(reached.wait(), 5)
        running.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await running
        assert (await world.case()).status == "writing"

        world.tms.schedule_reattempt = real
        await world.new_writer().run_due()
        assert (await world.case()).status == "resolved"
        assert world.fake.actions() == ["address", "reattempt"]

    rescue(body)


def test_slot_that_passes_while_the_tms_is_down_is_not_booked():
    async def body(world):
        world.fake.faults["reattempt"] = ["500"] * 5
        await world.choose(parse({"type": "reschedule", "date": "2026-12-23", "slot": "morning"}))
        await world.writer.run_due()
        world.now = NOW + timedelta(hours=4)
        await world.writer.run_due()
        assert world.fake.applied == []
        case = await world.case()
        assert (case.status, case.handoff_reason) == ("operations", "slot_passed")

    rescue(body)


def test_booking_applied_before_the_slot_passed_is_recognised():
    async def body(world):
        world.fake.faults["reattempt"] = ["lost"] * 5
        await world.choose(parse({"type": "reschedule", "date": "2026-12-23", "slot": "morning"}))
        await world.writer.run_due()
        world.now = NOW + timedelta(hours=4)
        await world.writer.run_due()
        assert (await world.case()).status == "resolved"

    rescue(body)


@pytest.mark.parametrize(
    "state",
    [
        {"status": "RTO_CONFIRMED"},
        {"status": "DELIVERED"},
        {"status": "REATTEMPT_SCHEDULED", "next_attempt": {"date": TOMORROW, "slot": "evening"}},
    ],
)
def test_shipment_already_closed_elsewhere_is_left_alone(state):
    async def body(world):
        world.fake.state |= state
        await world.choose(ADDRESS)
        await world.writer.run_due()
        assert world.fake.calls == []
        case = await world.case()
        assert (case.status, case.handoff_reason) == ("operations", "shipment_not_open")
        assert [status for _, status, _ in await world.operations()] == ["failed", "cancelled"]

    rescue(body)


def test_rejected_write_stops_the_rest_and_goes_to_operations():
    async def body(world):
        world.fake.faults["address"] = [422]
        await world.choose(ADDRESS)
        await world.writer.run_due()
        assert world.fake.applied == []
        assert await world.operations() == [
            ("address", "failed", "CODE_422"),
            ("reattempt", "cancelled", None),
        ]
        case = await world.case()
        assert (case.status, case.handoff_reason) == ("operations", "CODE_422")

    rescue(body)


def test_rejection_after_an_unclear_attempt_is_checked_before_giving_up():
    """The booking went through, but the answer was lost and the retry was refused."""

    async def body(world):
        world.fake.faults["reattempt"] = ["lost", 409]
        await world.choose(RESCHEDULE)
        await world.writer.run_due()
        assert (await world.case()).status == "writing"
        world.now += timedelta(seconds=31)
        await world.writer.run_due()
        assert (await world.case()).status == "resolved"
        assert world.fake.actions() == ["reattempt"]

    rescue(body)


def test_wrong_api_key_is_retried_not_handed_over():
    async def body(world):
        world.fake.faults["reattempt"] = [401]
        await world.choose(RESCHEDULE)
        await world.writer.run_due()
        assert (await world.case()).status == "writing"
        world.now += timedelta(seconds=31)
        await world.writer.run_due()
        assert (await world.case()).status == "resolved"

    rescue(body)


def test_unknown_shipment_goes_to_operations():
    async def body(world):
        world.fake.faults["DLV1"] = [404, 404]
        await world.choose(RESCHEDULE)
        await world.stop()
        await world.writer.run_due()
        await world.writer.run_due()
        assert [status for _, status, _ in await world.operations()] == ["failed", "failed"]
        assert (await world.case()).status == "operations"

    rescue(body)


# STOP


def test_stop_suppresses_the_phone_before_the_tms_is_called():
    async def body(world):
        await world.stop()
        [suppressed] = await world.rows(OptOut)
        assert suppressed.phone == PHONE and world.fake.calls == []
        await world.writer.run_due()
        await world.stop()
        await world.writer.run_due()
        assert world.fake.actions() == ["opt-out"] and len(world.fake.calls) == 1
        assert (await world.case()).status == "opted_out"
        with pytest.raises(service.NotAllowed, match="opted_out"):
            await world.choose(RESCHEDULE)

    rescue(body)


def test_stop_after_a_choice_is_sent_after_it():
    async def body(world):
        world.fake.faults["address"] = ["500"] * 5
        await world.choose(ADDRESS)
        await world.writer.run_due()
        await world.stop()  # while the booking is still waiting for the TMS
        await world.writer.run_due()
        assert world.fake.actions() == ["address", "reattempt", "opt-out"]
        assert (await world.case()).status == "resolved"

    rescue(body)


def test_stop_is_still_sent_when_the_choice_fails():
    async def body(world):
        world.fake.faults["address"] = [422]
        await world.choose(ADDRESS)
        await world.stop()
        await world.writer.run_due()
        assert world.fake.actions() == ["opt-out"]
        assert (await world.case()).status == "operations"

    rescue(body)


def test_stop_works_for_a_shipment_that_is_already_closed():
    async def body(world):
        world.fake.state["status"] = "DELIVERED"
        await world.stop()
        await world.writer.run_due()
        assert world.fake.actions() == ["opt-out"]

    rescue(body)


# API


def test_api_shows_progress_and_no_customer_data(caplog):
    caplog.set_level(logging.DEBUG)

    async def body(world):
        app = FastAPI()
        app.include_router(router)
        app.state.sessions, app.state.tenant_id = world.sessions, "t1"
        app.state.tms, app.state.writer = world.tms, world.writer
        world.now = datetime.now(UTC)
        day, slots = available_slots(world.now)[-1]
        pick = {"date": day.isoformat(), "slot": slots[-1].value}
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            replies = [await client.get("/cases/NDR1")]
            assert replies[0].json()["status"] == "open"
            assert (await client.get("/cases")).json()["total"] == 0  # looking creates nothing
            replies.append(await client.post("/cases/NDR1/resolution", json=ADDRESS_BODY | pick))
            assert (replies[-1].status_code, replies[-1].json()["status"]) == (202, "writing")
            world.now = datetime.now(UTC)
            await world.writer.run_due()
            replies.append(await client.post("/cases/NDR1/opt-out"))
            world.now = datetime.now(UTC)
            await world.writer.run_due()
            replies += [await client.get("/cases/NDR1"), await client.get("/cases")]
            case = replies[-2].json()
            assert case["status"] == "resolved" and case["opted_out"]
            assert case["delivery_date"] == pick["date"] and case["delivery_slot"] == pick["slot"]
            assert [event["event"] for event in case["history"]] == [
                "resolution_chosen",
                "tms_confirmed",
                "tms_confirmed",
                "opt_out_requested",
                "tms_confirmed",
            ]
            assert replies[-1].json()["total"] == 1

            assert (await client.get("/cases/NOPE")).status_code == 404
            assert (await client.post("/cases/NOPE/opt-out")).status_code == 404
            assert (await client.get("/cases/slots")).status_code == 200
            blocked = await client.post(
                "/cases/NDR1/resolution", json=ADDRESS_BODY | pick | {"pincode": "110001"}
            )
            assert (blocked.status_code, blocked.json()["detail"]) == (409, "pincode_not_serviceable")
            world.fake.faults["400021"] = ["500"] * 5
            down = await client.post("/cases/NDR1/resolution", json=ADDRESS_BODY | pick)
            assert down.status_code == 503

        audit = json.dumps([event.detail for event in await world.rows(AuditEvent)])
        seen = "".join(reply.text for reply in replies) + audit + caplog.text
        for private in (PHONE, "Asha", "Secret", "SBI ATM", "400021", "SECRET", "secret-key"):
            assert private not in seen, private

    rescue(body)


def test_deleting_an_ndr_cannot_orphan_a_case():
    async def body(world):
        await world.choose(RESCHEDULE)
        with pytest.raises(IntegrityError):
            async with world.sessions.begin() as session:
                await session.execute(text("DELETE FROM ndr_events"))
        assert len(await world.rows(NDREvent)) == 1

    rescue(body)
