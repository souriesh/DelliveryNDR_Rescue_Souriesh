import asyncio
import json

import httpx
import pytest

from integrations.tms import feed
from integrations.tms.client import TMSAuthError, TMSBadResponse, TMSUnavailable
from integrations.tms.feed import Outcome, fetch_open_ndrs, tail_pages
from scripts.fetch_ndrs import report
from tests.fakes import FakeFeed, FakeTime, make_client, reply

PHONE = "9999988888"


def ndr(number, awb=None):
    return {
        "ndr_id": f"N{number}",
        "awb": awb or f"A{number}",
        "reason_code": "ADDRESS_ISSUE",
        "brand": "Plum",
        "customer": {"phone": PHONE},
    }


def ndrs(start, stop):
    return [ndr(i) for i in range(start, stop)]


def ids(result):
    return list(result.records)


def fetch(handler, **options):
    async def main():
        async with make_client(handler, FakeTime()) as client:
            return await fetch_open_ndrs(client, **options)

    return asyncio.run(main())


# Complete scans


def test_single_page():
    tms = FakeFeed(ndrs(0, 3))
    result = fetch(tms)
    assert ids(result) == ["N0", "N1", "N2"]
    assert result.outcome is Outcome.SETTLED
    assert tms.pages == [1, 1]  # the second scan confirms the first


def test_three_pages():
    tms = FakeFeed(ndrs(0, 120))
    result = fetch(tms)
    assert ids(result) == [f"N{i}" for i in range(120)]
    assert result.outcome is Outcome.SETTLED
    assert tms.pages == [1, 2, 3, 1, 2, 3]


def test_empty_feed_needs_two_scans():
    tms = FakeFeed([])
    result = fetch(tms)
    assert ids(result) == []
    assert result.outcome is Outcome.SETTLED
    assert tms.pages == [1, 1]


def test_one_empty_scan_is_not_enough():
    assert fetch(FakeFeed([]), max_passes=1).outcome is Outcome.UNSETTLED


def test_empty_scan_followed_by_ndrs():
    tms = FakeFeed([], before={2: lambda records: records.extend(ndrs(0, 3))})
    result = fetch(tms)
    assert ids(result) == ["N0", "N1", "N2"]
    assert result.outcome is Outcome.SETTLED
    assert tms.pages == [1, 1, 1]


def test_empty_scan_followed_by_a_failure():
    calls = []

    def handler(request):
        calls.append(request)
        return reply([], page=1, total=0, next_page=None) if len(calls) == 1 else httpx.Response(500)

    result = fetch(handler)
    assert result.outcome is Outcome.FAILED
    assert isinstance(result.error, TMSUnavailable)
    assert ids(result) == []


def scans(*pages):
    """One single-page (data, total) reply per scan. The last repeats. Also returns the calls made."""
    calls = []

    def handler(request):
        data, total = pages[min(len(calls), len(pages) - 1)]
        calls.append(request)
        return reply(data, page=1, total=total, next_page=None)

    return handler, calls


def test_empty_scan_with_a_nonzero_total_never_settles():
    handler, calls = scans(([], 5))
    assert fetch(handler).outcome is Outcome.UNSETTLED
    assert len(calls) == feed.MAX_PASSES


def test_inconsistent_empty_scan_does_not_count_as_the_first():
    handler, calls = scans(([], 5), ([], 0))
    assert fetch(handler).outcome is Outcome.SETTLED
    assert len(calls) == 3


def test_one_empty_scan_does_not_confirm_earlier_ndrs():
    handler, calls = scans(([ndr(1)], 1), ([], 0), ([ndr(1), ndr(2)], 2))
    result = fetch(handler)
    assert ids(result) == ["N1", "N2"]
    assert result.outcome is Outcome.SETTLED
    assert len(calls) == 4


def test_empty_page_in_the_middle_does_not_end_the_scan():
    pages = {1: ([ndr(1)], 2), 2: ([], 3), 3: ([ndr(2)], None)}

    def handler(request):
        page = int(request.url.params["page"])
        data, next_page = pages[page]
        return reply(data, page=page, total=2, next_page=next_page)

    assert ids(fetch(handler)) == ["N1", "N2"]


# Identity


def test_duplicate_ids_across_pages_are_returned_once():
    result = fetch(FakeFeed([*ndrs(0, 50), ndr(49), ndr(50)]))
    assert ids(result) == [f"N{i}" for i in range(51)]
    assert result.outcome is Outcome.UNSETTLED  # the count never matches the TMS total


def test_different_ndrs_on_one_awb_are_both_kept():
    result = fetch(FakeFeed([ndr(1, "SAME"), ndr(2, "SAME")]))
    assert ids(result) == ["N1", "N2"]


# Bad records


@pytest.mark.parametrize(
    "bad, reason",
    [
        (None, "not_an_object"),
        ("text", "not_an_object"),
        ([1], "not_an_object"),
        ({"awb": "A1"}, "invalid_ndr_id"),
        ({"ndr_id": None, "awb": "A1"}, "invalid_ndr_id"),
        ({"ndr_id": "  ", "awb": "A1"}, "invalid_ndr_id"),
        ({"ndr_id": 7, "awb": "A1"}, "invalid_ndr_id"),
        ({"ndr_id": ["N1"], "awb": "A1"}, "invalid_ndr_id"),
        ({"ndr_id": "N9"}, "invalid_awb"),
    ],
)
def test_bad_record_is_rejected_and_the_rest_of_the_page_is_kept(bad, reason):
    result = fetch(FakeFeed([ndr(1), bad, ndr(2)]))
    assert ids(result) == ["N1", "N2"]
    assert result.outcome is Outcome.UNSETTLED
    # The same record is rejected in every scan, and never lets the feed settle.
    assert [(r.scan, r.page, r.position, r.reason) for r in result.rejected] == [
        (scan, 1, 2, reason) for scan in range(1, feed.MAX_PASSES + 1)
    ]


def test_feed_with_only_rejected_records_never_settles():
    result = fetch(FakeFeed([None]))
    assert ids(result) == []
    assert result.outcome is Outcome.UNSETTLED


def test_rejected_record_that_disappears_allows_settling():
    handler, calls = scans(([ndr(1), None], 2), ([ndr(1)], 1))
    result = fetch(handler)
    assert ids(result) == ["N1"]
    assert result.outcome is Outcome.SETTLED
    assert len(calls) == 2
    assert [r.scan for r in result.rejected] == [1]  # still reported


def test_rejected_record_that_becomes_valid_is_kept():
    handler, calls = scans(([ndr(1), {"ndr_id": "N2"}], 2), ([ndr(1), ndr(2)], 2))
    result = fetch(handler)
    assert ids(result) == ["N1", "N2"]
    assert result.outcome is Outcome.SETTLED
    assert len(calls) == 3


@pytest.mark.parametrize("max_passes, found", [(2, False), (feed.MAX_PASSES, True)])
def test_malformed_arrival_does_not_hide_a_skipped_ndr(max_passes, found):
    # Scan 1 reads N0-N49. N50 then arrives. After scan 2 reads page 1, N0 closes, so N50
    # moves to page 1 unread, while a malformed record keeps the total at 51.
    def close_one_and_add_malformed(records):
        del records[0]
        records.append({"awb": "BAD"})

    tms = FakeFeed(
        ndrs(0, 50), before={2: lambda records: records.append(ndr(50)), 3: close_one_and_add_malformed}
    )
    result = fetch(tms, max_passes=max_passes)
    assert tms.pages[:3] == [1, 1, 2]
    assert ("N50" in ids(result)) is found
    assert result.outcome is Outcome.UNSETTLED


def test_rejections_survive_a_failure_in_a_later_scan():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) > 1:
            return httpx.Response(500)
        return reply([ndr(1), None], page=1, total=2, next_page=None)

    result = fetch(handler)
    assert result.outcome is Outcome.FAILED
    assert ids(result) == ["N1"]
    assert [r.reason for r in result.rejected] == ["not_an_object"]


# Bad pagination


@pytest.mark.parametrize("next_page", ["missing", "2", "abc", 1.5, True, 0, -1, [2]])
def test_missing_or_invalid_next_page_fails_loudly(next_page):
    body = {"data": [ndr(1)], "page": 1, "total": 1, "next_page": next_page}
    if next_page == "missing":
        del body["next_page"]
    result = fetch(lambda request: httpx.Response(200, json=body))
    assert result.outcome is Outcome.FAILED
    assert isinstance(result.error, TMSBadResponse)
    assert "next_page" in str(result.error)


@pytest.mark.parametrize("repeated", [1, 2])
def test_repeated_next_page_stops_and_keeps_earlier_records(repeated):
    calls = []

    def handler(request):
        page = int(request.url.params["page"])
        calls.append(page)
        return reply([ndr(page)], page=page, total=99, next_page=2 if page == 1 else repeated)

    result = fetch(handler)
    assert calls == [1, 2]
    assert result.outcome is Outcome.FAILED
    assert "did not advance" in str(result.error)
    assert ids(result) == ["N1"]


def test_wrong_page_in_response_fails():
    result = fetch(lambda request: reply([ndr(1)], page=7, total=1, next_page=None))
    assert result.outcome is Outcome.FAILED
    assert "received page 7" in str(result.error)


def test_feed_that_never_ends_is_stopped(monkeypatch):
    monkeypatch.setattr(feed, "MAX_PAGES", 5)

    def handler(request):
        page = int(request.url.params["page"])
        return reply([ndr(page)], page=page, total=99, next_page=page + 1)

    result = fetch(handler)
    assert result.outcome is Outcome.FAILED
    assert "did not end" in str(result.error)
    assert len(ids(result)) == 5


# Failures


def test_failure_on_page_two_keeps_page_one():
    def handler(request):
        if request.url.params["page"] == "1":
            return reply(ndrs(0, 50), page=1, total=100, next_page=2)
        return httpx.Response(500)

    result = fetch(handler)
    assert result.outcome is Outcome.FAILED
    assert isinstance(result.error, TMSUnavailable)
    assert ids(result) == [f"N{i}" for i in range(50)]


def test_bad_key_is_reported():
    result = fetch(lambda request: httpx.Response(401, json={}))
    assert result.outcome is Outcome.FAILED
    assert isinstance(result.error, TMSAuthError)


# Pages that move during a scan


def close_first_50(records):
    del records[:50]


def test_records_skipped_by_shifting_pages_are_found_by_the_next_scan():
    # 50 NDRs close after page 1 is read, so N50-N99 move to page 1 and are skipped.
    result = fetch(FakeFeed(ndrs(0, 150), before={2: close_first_50}))
    assert set(ids(result)) == {f"N{i}" for i in range(150)}
    assert result.outcome is Outcome.SETTLED


def test_one_scan_alone_misses_records_and_says_so():
    result = fetch(FakeFeed(ndrs(0, 150), before={2: close_first_50}), max_passes=1)
    assert "N50" not in ids(result)
    assert result.outcome is Outcome.UNSETTLED


def test_close_and_new_ndr_together_do_not_look_stable():
    # The total stays at 100, but N50 is skipped while N100 arrives.
    def swap(records):
        del records[0]
        records.append(ndr(100))

    result = fetch(FakeFeed(ndrs(0, 100), before={2: swap}))
    assert {"N50", "N100"} <= set(ids(result))
    assert result.outcome is Outcome.SETTLED


def test_feed_that_never_settles_is_reported():
    def close_one(records):
        del records[0]

    tms = FakeFeed(ndrs(0, 100), before={call: close_one for call in range(2, 20, 2)})
    result = fetch(tms)
    assert result.outcome is Outcome.UNSETTLED
    assert len(tms.pages) == 2 * feed.MAX_PASSES


# Limit


@pytest.mark.parametrize("limit, pages", [(1, [1]), (50, [1]), (51, [1, 2]), (100, [1, 2])])
def test_limit_is_exact_and_stops_early(limit, pages):
    tms = FakeFeed(ndrs(0, 150))
    result = fetch(tms, limit=limit)
    assert ids(result) == [f"N{i}" for i in range(limit)]
    assert result.outcome is Outcome.LIMIT_REACHED
    assert tms.pages == pages


def test_limit_counts_usable_distinct_records():
    result = fetch(FakeFeed([ndr(1), ndr(1), None, ndr(2), ndr(3)]), limit=2)
    assert ids(result) == ["N1", "N2"]


def test_limit_above_the_feed_size_returns_everything():
    result = fetch(FakeFeed(ndrs(0, 3)), limit=100)
    assert len(ids(result)) == 3
    assert result.outcome is Outcome.SETTLED


@pytest.mark.parametrize("options", [{"limit": 0}, {"limit": -1}, {"max_passes": 0}])
def test_invalid_options(options):
    with pytest.raises(ValueError):
        fetch(FakeFeed([]), **options)


# Tail checks


def tail(tms, last_total):
    async def main():
        async with make_client(tms, FakeTime()) as client:
            return [r["ndr_id"] async for page in tail_pages(client, last_total) for r in page.data]

    return asyncio.run(main())


@pytest.mark.parametrize(
    "size, last_total, pages",
    [
        (0, 0, [1]),
        (120, 120, [3]),
        (150, 150, [3]),
        (151, 150, [3, 4]),  # a new NDR started a new page
        (60, 120, [3, 2]),  # NDRs closed and the feed got shorter
        (0, 120, [3, 1]),
    ],
)
def test_tail_check_reads_only_the_last_pages(size, last_total, pages):
    tms = FakeFeed(ndrs(0, size))
    found = tail(tms, last_total)
    assert tms.pages == pages
    if size:
        assert found[-1] == f"N{size - 1}"


def test_tail_check_is_bounded():
    tms = FakeFeed(ndrs(0, 5000))
    tail(tms, 0)
    assert len(tms.pages) == feed.MAX_TAIL_PAGES


# Script output


def test_report_shows_partial_results_without_customer_data(capsys):
    def handler(request):
        if request.url.params["page"] == "1":
            sparse = {"ndr_id": "N2", "awb": "A2", "customer": {"phone": PHONE}}
            return reply([ndr(1), sparse, {"customer": {"phone": PHONE}}], page=1, total=9, next_page=2)
        return httpx.Response(500)

    result = fetch(handler)
    assert report(result) == 1
    output = capsys.readouterr().out
    assert "N1" in output
    assert "N2" in output
    assert "Rejected: scan 1, page 1, record 3: invalid_ndr_id" in output
    assert "Stopped early" in output
    assert PHONE not in output + repr(result) + json.dumps([str(r) for r in result.rejected])


def test_report_exit_codes():
    assert report(fetch(FakeFeed(ndrs(0, 3)))) == 0
    assert report(fetch(FakeFeed(ndrs(0, 3)), limit=1)) == 0
    assert report(fetch(FakeFeed(ndrs(0, 3)), max_passes=1)) == 1
