"""Fetch open NDRs from the TMS and print a summary.

Run from backend/:
    uv run python -m scripts.fetch_ndrs         first 100
    uv run python -m scripts.fetch_ndrs 250     first 250
    uv run python -m scripts.fetch_ndrs --all   repeated scans, takes several minutes

Read-only. Nothing is saved, and customer details are not printed.
Exits with 1 if the result is incomplete. See integrations/tms/feed.py for what is guaranteed.
"""

import argparse
import asyncio
import logging
import sys
from collections import Counter

from core.config import ConfigError, Settings
from integrations.tms.client import TMSClient
from integrations.tms.feed import FeedResult, Outcome, fetch_open_ndrs


def positive_int(text: str) -> int:
    value = int(text)
    if value < 1:
        raise ValueError
    return value


def report(result: FeedResult) -> int:
    """Print the result and return the process exit code."""
    records = result.records.values()
    # Fields other than the IDs are not validated yet, so they may be missing.
    for r in records:
        print(f"{r['ndr_id']}  {r['awb']}  {r.get('reason_code')!s:<26} {r.get('brand')}")

    print(f"\nFetched {len(records)} NDRs. Outcome: {result.outcome}")
    for reason, total in Counter(str(r.get("reason_code")) for r in records).most_common():
        print(f"  {reason:<26} {total}")
    for bad in result.rejected:
        print(f"Rejected: scan {bad.scan}, page {bad.page}, record {bad.position}: {bad.reason}")

    if result.error:
        print(f"Stopped early: {result.error}. The NDRs above were fetched before the failure.")
    elif result.outcome is Outcome.UNSETTLED:
        print("The feed kept changing or had unusable records, so some NDRs may be missing.")
    return 0 if result.outcome in (Outcome.LIMIT_REACHED, Outcome.SETTLED) else 1


async def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch open NDRs from the TMS (read-only).")
    parser.add_argument("count", nargs="?", type=positive_int, default=100, help="maximum NDRs (default 100)")
    parser.add_argument("--all", action="store_true", help="ignore count and scan the whole feed")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        settings = Settings.load()
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    async with TMSClient(settings.tms_base_url, settings.tms_api_key) as tms:
        return report(await fetch_open_ndrs(tms, limit=None if args.all else args.count))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
