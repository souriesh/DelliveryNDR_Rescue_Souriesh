"""Delivery date rules. The TMS accepts some dates these forbid, so check here first."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from integrations.tms.models import Slot

IST = ZoneInfo("Asia/Kolkata")
MAX_DAYS_AHEAD = 3
SUNDAY = 6

# ASSUMPTION: the client never gave slot hours. A slot counts as passed once it ends.
SLOT_ENDS = {Slot.MORNING: time(12), Slot.AFTERNOON: time(16), Slot.EVENING: time(20)}


def slot_problem(day: date, slot: Slot, now: datetime) -> str | None:
    """Why this slot cannot be booked, or None if it can. `now` must have a timezone."""
    local = now.astimezone(IST)
    today = local.date()
    if day < today:
        return "date_in_past"
    if day > today + timedelta(days=MAX_DAYS_AHEAD):
        return "date_too_far"
    if day.weekday() == SUNDAY:
        return "no_sunday_delivery"
    if day == today and local.time() >= SLOT_ENDS[slot]:
        return "slot_passed"
    return None


def available_slots(now: datetime) -> list[tuple[date, list[Slot]]]:
    today = now.astimezone(IST).date()
    days = [today + timedelta(days=n) for n in range(MAX_DAYS_AHEAD + 1)]
    options = [(day, [slot for slot in Slot if slot_problem(day, slot, now) is None]) for day in days]
    return [(day, slots) for day, slots in options if slots]
