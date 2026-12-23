"""Decides what happens after each customer message. No database, network or AI here.

The AI only says what a message means. This module decides what to do about it, and nothing
is written to the TMS until the customer has said yes to a summary of it.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from api.cases.rules import IST, available_slots, slot_problem
from api.conversations.privacy import clean
from integrations.ai.sarvam import Intent, Reading
from integrations.tms.models import Slot

MAX_MISSES = 3
MAX_FIELD = 200
ADDRESS_PARTS = ("line1", "landmark", "pincode")
WAITING = ("asking", "address", "slot", "confirm")  # stages where the customer has to answer

RETURN_REASONS = {Intent.DID_NOT_ORDER: "did_not_order", Intent.NO_LONGER_WANTS: "no_longer_wants"}
CHOICES = {
    Intent.CHOOSE_SLOT: "reschedule",
    Intent.FIX_ADDRESS: "correct_address",
    Intent.PAY_ONLINE: "pay_online",
}


@dataclass(frozen=True)
class Said:
    """One customer message, understood. From the AI, a button, or the rules below."""

    intent: Intent
    day: date | None = None
    slot: Slot | None = None
    address: dict[str, str] = field(default_factory=dict)


@dataclass
class State:
    stage: str
    draft: dict[str, Any]
    misses: int = 0


@dataclass
class Turn:
    """What to do next. `effect` runs before the replies are sent."""

    state: State
    replies: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    effect: str | None = None  # submit, opt_out or hand_over
    reason: str = ""  # why it goes to operations


def respond(state: State, said: Said, now: datetime) -> Turn:
    if said.intent is Intent.STOP:
        return Turn(State("stopped", {}), [("stopped", {})], "opt_out")
    if said.intent is Intent.HUMAN:
        return _hand_over(state, "asked_for_person", "handed_over")
    if said.intent is Intent.ABUSIVE:
        return _hand_over(state, "abusive", "abusive")

    if state.stage in ("writing", "done"):
        wants_change = said.intent in CHOICES or said.intent in RETURN_REASONS or said.intent is Intent.NO
        if wants_change:
            return _hand_over(state, "change_requested", "handed_over")
        return Turn(state, [("no_promise" if said.intent is Intent.DISCOUNT else "already_done", {})])

    if said.intent is Intent.DISCOUNT:
        return Turn(State("asking", {}), [("no_promise", {})])
    if said.intent in (Intent.OFF_TOPIC, Intent.UNCLEAR):
        return _missed(state, "off_topic" if said.intent is Intent.OFF_TOPIC else "ask_again")

    draft = dict(state.draft)
    new_slot = said.day is not None or said.slot is not None

    if said.intent in RETURN_REASONS:
        if state.stage == "confirm" and draft.get("type") == "return_to_origin":
            return _submit(state)  # asked once, and they insist
        reason = RETURN_REASONS[said.intent]
        draft = {"type": "return_to_origin", "reason": reason}
        return Turn(State("confirm", draft), [(f"confirm_{reason}", {})])

    if said.intent is Intent.YES and not new_slot:
        return _submit(state) if state.stage == "confirm" else _missed(state, "ask_again")
    if said.intent is Intent.NO and not new_slot:
        return Turn(State("asking", {}), [("what_instead", {})])

    # From here on the customer wants a delivery.
    current = draft.get("type")
    wanted = CHOICES.get(said.intent, "reschedule")
    if {current, wanted} == {"correct_address", "pay_online"}:
        return _hand_over(state, "address_and_payment", "handed_over")  # one case holds one choice
    if current in ("correct_address", "pay_online") and wanted == "reschedule":
        wanted = current  # only the slot is changing
    if current == "return_to_origin":
        draft = {}
    draft["type"] = wanted
    draft |= said.address
    if said.day:
        draft["date"] = said.day.isoformat()
    if said.slot:
        draft["slot"] = said.slot.value
    return advance(draft, now)


def advance(draft: dict[str, Any], now: datetime) -> Turn:
    """Ask for the next missing thing, or for a yes when nothing is missing."""
    if draft["type"] == "correct_address":
        replies: list[tuple[str, dict[str, Any]]] = []
        if "pincode" in draft and not re.fullmatch(r"[1-9][0-9]{5}", draft["pincode"]):
            del draft["pincode"]
            replies = [("bad_pincode", {})]
        if not re.search(r"\d", draft.get("line1", "")) or len(draft["line1"]) > MAX_FIELD:
            draft.pop("line1", None)
        if not re.search(r"\w", draft.get("landmark", "")) or len(draft["landmark"]) > MAX_FIELD:
            draft.pop("landmark", None)
        missing = [part for part in ADDRESS_PARTS if part not in draft]
        if missing:
            if not replies or missing != ["pincode"]:
                replies.append(("ask_address", {"missing": missing}))
            return Turn(State("address", draft), replies)

    if draft["type"] != "reschedule" and "date" not in draft:
        # They did not ask about time, so propose the first slot from tomorrow.
        tomorrow = now.astimezone(IST).date() + timedelta(days=1)
        wanted = Slot(draft["slot"]) if "slot" in draft else None
        day, slots = next(option for option in available_slots(now) if option[0] >= tomorrow)
        draft |= {"date": day.isoformat(), "slot": (wanted or slots[0]).value}

    if "date" not in draft:
        return Turn(State("slot", draft), [("ask_slot", {})])
    chosen = date.fromisoformat(draft["date"])
    # Without a time yet, check the day using its last slot.
    problem = slot_problem(chosen, Slot(draft.get("slot", Slot.EVENING)), now)
    if problem:
        reply = "slot_passed" if problem == "date_in_past" else problem
        kept = {key: value for key, value in draft.items() if key not in ("date", "slot")}
        return Turn(State("slot", kept), [(reply, {})])
    if "slot" not in draft:
        return Turn(State("slot", draft), [("ask_time", {"day": chosen})])
    return Turn(State("confirm", draft), [(f"confirm_{draft['type']}", {})])


def _submit(state: State) -> Turn:
    return Turn(State("writing", state.draft), [("sending", {})], "submit")


def _missed(state: State, reply: str) -> Turn:
    misses = state.misses + 1
    if misses >= MAX_MISSES:
        return _hand_over(state, "not_understood", "handed_over")
    replies: list[tuple[str, dict[str, Any]]] = [(reply, {})]
    if state.stage == "confirm":
        question = state.draft.get("reason") or state.draft["type"]
        replies.append((f"confirm_{question}", {}))
    return Turn(State(state.stage, state.draft, misses), replies)


def _hand_over(state: State, reason: str, reply: str) -> Turn:
    return Turn(State("team", state.draft), [(reply, {})], "hand_over", reason)


# Understanding without the AI

_STOP = re.compile(
    r"^(?:please |pls |plz )*(?:stop|unsubscribe|opt out)(?: please| pls| now| it| this| all)*$"
    r"|^(?:please |pls )*stop (?:sending|messaging|messages?|msgs?|texting|contacting|bhej|karo|kar do|these|the messages)"
    r"|\bunsubscribe\b"
    r"|\b(?:do not|don t|dont|never) (?:message|msg|text|contact|disturb) (?:me|us|again)"
    r"|\b(?:message|messages|msg|msgs)(?: bhejna| karna)? (?:band|mat)\b"
    r"|(?:संदेश|मैसेज|मेसेज)(?: भेजना| करना)? (?:बंद|मत)"
    r"|(?:செய்தி|மெசேஜ்)\S* (?:அனுப்ப வேண்டாம்|அனுப்பாதீர்கள்|நிறுத்த)"
)
_YES = {
    "yes",
    "y",
    "yeah",
    "yep",
    "ok",
    "okay",
    "correct",
    "right",
    "confirm",
    "confirmed",
    "sure",
    "please",
    "haan",
    "han",
    "ha",
    "ji",
    "sahi",
    "hai",
    "theek",
    "thik",
}
_YES |= {"हाँ", "हां", "जी", "सही", "है", "ठीक", "ஆம்", "ஆமாம்", "சரி", "சரிதான்"}
_NO = {"no", "n", "nope", "nahi", "nahin", "nai", "नहीं", "नही", "जी", "இல்லை", "வேண்டாம்", "ji"}


def _plain(text: str) -> str:
    text = clean(text).lower()
    kept = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text)
    return " ".join(kept.split())


def is_stop(text: str) -> bool:
    """Checked before anything else, and never left to the AI alone."""
    return bool(_STOP.search(_plain(text)))


def yes_or_no(text: str) -> Intent | None:
    words = set(_plain(text).split())
    if words and words <= _YES:
        return Intent.YES
    if words and words <= _NO:
        return Intent.NO
    return None


def language_of(text: str, current: str) -> str:
    """By script. Roman text is English or Hinglish, which only the AI or common words can tell."""
    if re.search(r"[\u0b80-\u0bff]", text):
        return "ta"
    if re.search(r"[\u0900-\u097f]", text):
        return "hi"
    words = set(_plain(text).split())
    if words & {
        "hai",
        "nahi",
        "haan",
        "ke",
        "ka",
        "ki",
        "mein",
        "aur",
        "karo",
        "kar",
        "chahiye",
        "bhej",
        "galat",
        "kal",
        "parso",
        "mera",
    }:
        return "hinglish"
    if current in ("hi", "ta") and len(words) >= 3:
        return "en"
    return current


def language_from_ai(text: str, by_script: str, by_ai: str) -> str:
    """The script decides first. For Roman text the AI often answers Hindi when it means Hinglish."""
    if re.search(r"[\u0900-\u097f\u0b80-\u0bff]", text):
        return by_script
    return "hinglish" if by_ai == "hi" else by_ai


def from_reading(reading: Reading, now: datetime) -> Said:
    """Turn the AI's words for a day into a date, using India time."""
    today = now.astimezone(IST).date()
    offsets = {"today": 0, "tomorrow": 1, "day_after_tomorrow": 2, "in_3_days": 3, "later": 30}
    weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    day: date | None = None
    if reading.day_of_month:
        ahead = (today + timedelta(days=n) for n in range(62))
        day = next((d for d in ahead if d.day == reading.day_of_month), None)
    elif reading.day in offsets:
        day = today + timedelta(days=offsets[reading.day])
    elif reading.day in weekdays:
        day = today + timedelta(days=(weekdays.index(reading.day) - today.weekday()) % 7)
    slot = None if reading.slot == "none" else Slot(reading.slot)
    return Said(reading.intent, day, slot)
