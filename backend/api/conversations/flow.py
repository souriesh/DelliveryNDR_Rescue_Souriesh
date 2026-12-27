"""Decides what happens after each customer message. No database, network or AI here.

The AI only says what a message means. This module decides what to do about it, and nothing
is written to the TMS until the customer has said yes to a summary of it.
"""

import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from api.cases.rules import IST, available_slots, slot_problem
from api.conversations import wording
from api.conversations.privacy import clean
from core.brands import DEFAULT, Brand
from integrations.ai.sarvam import Intent, Reading
from integrations.tms.models import Slot

MAX_MISSES = 3
MAX_FIELD = 200
ADDRESS_PARTS = ("line1", "landmark", "pincode")
WAITING = ("asking", "address", "pincode", "slot", "confirm")  # stages where the customer has to answer

RETURN_REASONS = {Intent.DID_NOT_ORDER: "did_not_order", Intent.NO_LONGER_WANTS: "no_longer_wants"}
TALK = (Intent.QUESTION, Intent.SMALL_TALK, Intent.OFF_TOPIC, Intent.UNCLEAR)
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
    certain: bool = True  # False when only the AI read it
    language: str | None = None  # the one they asked for. None when we do not have it
    asks: tuple[str, ...] = ()  # what they want to know, see Topic
    same_address: bool = False  # only the pincode changes, so `address` holds the house and street we have
    keeps_address: bool = False  # they want the address we already have
    skips: bool = False  # no landmark to give
    pincode: str | None = None  # for the topic "served". None is the one we have
    # "link" when they write about it, "problem" when they paid, cannot pay or want cash
    payment: str | None = None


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


def respond(state: State, said: Said, now: datetime, rules: Brand = DEFAULT) -> Turn:
    if turn := _after_payment_choice(state, said):
        return turn
    turn = _within_brand(_decide(state, said, now), rules)
    if turn.effect in (None, "submit") and turn.state.stage != "confirm_stop":
        turn.replies = [*_facts(said), *turn.replies]
    return turn


def _within_brand(turn: Turn, rules: Brand) -> Turn:
    """Stop before collecting anything for an action that the brand does not allow."""
    wanted = turn.state.draft.get("type")
    if turn.state.stage not in WAITING or wanted is None or wanted in rules.actions:
        return turn
    if wanted == "pay_online":
        return Turn(State("asking", {}), [("no_online_payment", {})])
    return _hand_over(turn.state, "not_allowed_for_brand", "handed_over")  # a person decides


def _after_payment_choice(state: State, said: Said) -> Turn | None:
    """They chose to pay online and write about that again, so they need the link or a person."""
    if state.stage not in ("writing", "done") or state.draft.get("type") != "pay_online":
        return None
    if said.intent not in (*TALK, Intent.PAY_ONLINE, Intent.CHOOSE_SLOT, Intent.YES, Intent.NO):
        return None
    if said.payment == "problem":  # the TMS does not tell us who has paid
        return _hand_over(state, "payment_problem", "handed_over")
    about_payment = said.intent is Intent.PAY_ONLINE or said.payment == "link" or "how_to_pay" in said.asks
    if not about_payment or said.day or said.slot:
        return None
    if state.stage == "writing":
        return Turn(state, [("sending", {})])  # the link follows by itself
    others = tuple(topic for topic in said.asks if topic not in ("how_to_pay", "other"))
    return Turn(state, [*_facts(replace(said, asks=others)), ("pay_here", {})])


def _facts(said: Said) -> list[tuple[str, dict[str, Any]]]:
    """Answers that come from our own data, in fixed sentences."""
    known = [topic for topic in dict.fromkeys(said.asks) if topic != "other"]
    if said.intent in RETURN_REASONS or said.intent is Intent.DISCOUNT:
        known = [topic for topic in known if topic != "how_to_return"]  # the reply itself explains it
    return [(f"fact_{topic}", {"pincode": said.pincode} if topic == "served" else {}) for topic in known[:3]]


def _talk(state: State, said: Said) -> Turn:
    """Nothing was requested, so answer and keep the open question open."""
    state = State(state.stage, state.draft)
    finished = state.stage in ("writing", "done")
    replies: list[tuple[str, dict[str, Any]]] = []
    if said.intent is not Intent.QUESTION or "other" in said.asks or not _facts(said):
        instead = {Intent.QUESTION: "dont_know", Intent.OFF_TOPIC: "off_topic"}.get(said.intent, "what_to_do")
        if finished and said.intent is not Intent.QUESTION:
            instead = "already_done"
        replies = [("free", {"instead": instead, "clear": True})]  # it leads back to the parcel by itself
        if state.stage == "confirm":
            replies.append(_question(state))
    elif not finished:
        replies = _ask_again(state)
    return Turn(state, replies)


def _decide(state: State, said: Said, now: datetime) -> Turn:
    new_slot = said.day is not None or said.slot is not None
    if said.intent is Intent.STOP and not said.certain and new_slot:
        # "Stop calling, just bring it tomorrow". Nothing is booked without a yes anyway.
        said = Said(Intent.CHOOSE_SLOT, said.day, said.slot, certain=False)
    if said.intent is Intent.STOP and not said.certain and state.stage != "confirm_stop":
        # The AI sometimes reads anger as STOP, and an opt-out is for good, so ask first.
        return Turn(
            State("confirm_stop", {"stage": state.stage, "draft": state.draft}), [("confirm_stop", {})]
        )
    if said.intent is Intent.STOP:
        return _stop()
    if said.intent is Intent.LANGUAGE:
        if said.language is None:
            return Turn(state, [("languages", {})])
        return Turn(state, [("language_changed", {}), *_ask_again(state)])
    if state.stage == "confirm_stop":
        state = State(state.draft["stage"], dict(state.draft["draft"]))  # as it was before the question
        if said.intent is Intent.YES and not new_slot and said.certain:
            return _stop()
        if said.intent is Intent.NO and not new_slot:
            return _carry_on(state)
        if said.intent in (Intent.YES, Intent.UNCLEAR, Intent.OFF_TOPIC, Intent.SMALL_TALK) and not new_slot:
            return _hand_over(state, "unclear_stop", "handed_over")
    if said.intent is Intent.HUMAN:
        return _hand_over(state, "asked_for_person", "handed_over")
    if said.intent is Intent.ABUSIVE:
        return _hand_over(state, "abusive", "abusive")

    if said.intent in (Intent.QUESTION, Intent.SMALL_TALK) and new_slot:
        said = replace(said, intent=Intent.CHOOSE_SLOT)  # "is Friday possible?"

    if state.stage in ("writing", "done"):
        if said.keeps_address and not new_slot and state.draft.get("type") != "correct_address":
            return Turn(state, [("already_done", {})])
        wants_change = said.intent in CHOICES or said.intent in RETURN_REASONS or said.intent is Intent.NO
        if wants_change:
            return _hand_over(state, "change_requested", "handed_over")
        if said.intent in TALK and said.intent is not Intent.UNCLEAR:
            return _talk(state, said)
        return Turn(state, [("no_promise" if said.intent is Intent.DISCOUNT else "already_done", {})])

    if state.stage == "asking" and said.payment == "link" and said.intent in (Intent.YES, Intent.UNCLEAR):
        said = replace(said, intent=Intent.PAY_ONLINE)  # "yes, send me the link". They still confirm it

    if said.intent is Intent.DISCOUNT:
        return Turn(State("asking", {}), [("no_promise", {})])
    if said.intent is Intent.UNCLEAR:
        return _missed(state, "ask_again", free=True)
    if said.intent in TALK:
        return _talk(state, said)

    draft = dict(state.draft)
    if said.intent in RETURN_REASONS:
        if state.stage == "confirm" and draft.get("type") == "return_to_origin":
            return _submit(state)  # asked once, and they insist
        reason = RETURN_REASONS[said.intent]
        draft = {"type": "return_to_origin", "reason": reason}
        return Turn(State("confirm", draft), [(f"confirm_{reason}", {})])

    if state.stage == "pincode" and "pincode" in draft and not new_slot:  # we asked for a landmark
        if said.skips or said.intent is Intent.NO:
            return advance(draft, now)
        if said.intent is Intent.YES:
            return _missed(state, "ask_landmark")
    if said.intent is Intent.YES and not new_slot:
        # The AI can read "No, make it morning" as yes, so its yes alone never books or returns.
        if state.stage == "confirm" and said.certain:
            return _submit(state)
        return _missed(state, "ask_again")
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
    if said.keeps_address and current == "correct_address":
        kept: dict[str, Any] = {key: draft[key] for key in ("date", "slot") if key in draft}
        turn = advance(kept | {"type": "reschedule"}, now)
        turn.replies.insert(0, ("keeping_address", {}))
        return turn
    if wanted == "correct_address":
        if said.same_address:
            for key in (*ADDRESS_PARTS, "landmark_asked"):
                draft.pop(key, None)
            draft["same_address"] = True
        elif (
            draft.get("same_address")
            and said.intent is Intent.FIX_ADDRESS
            and ("line1" in said.address or not said.address)
        ):  # a new address after all, so we need all of it
            for key in ("line1", "landmark", "landmark_asked", "same_address"):
                draft.pop(key, None)
    draft["type"] = wanted
    draft |= said.address
    if said.day:
        draft["date"] = said.day.isoformat()
        draft.pop("choose_day", None)
    if said.slot:
        draft["slot"] = said.slot.value
    return advance(draft, now, new_day=said.day is not None)


def advance(draft: dict[str, Any], now: datetime, *, new_day: bool = False) -> Turn:
    """Ask for the next missing thing, or for a yes when nothing is missing."""
    if draft["type"] == "correct_address":
        replies: list[tuple[str, dict[str, Any]]] = []
        if "pincode" in draft and not re.fullmatch(r"[1-9][0-9]{5}", draft["pincode"]):
            del draft["pincode"]
            replies.append(("bad_pincode", {}))
        if not re.search(r"\d", draft.get("line1", "")) or len(draft["line1"]) > MAX_FIELD:
            draft.pop("line1", None)
        if not re.search(r"\w", draft.get("landmark", "")) or len(draft["landmark"]) > MAX_FIELD:
            draft.pop("landmark", None)
        if draft.get("same_address"):
            if "pincode" not in draft:
                return Turn(State("pincode", draft), replies or [("ask_pincode", {})])
            if "landmark" not in draft and not draft.get("landmark_asked"):
                draft["landmark_asked"] = True  # once, because they may not have one
                return Turn(State("pincode", draft), [("ask_landmark", {})])
        missing = [part for part in ADDRESS_PARTS if part not in draft]
        if missing and not draft.get("same_address"):
            if new_day:  # answer that part too, before asking for the address
                chosen = date.fromisoformat(draft["date"])
                if slot_problem(chosen, Slot(draft.get("slot", Slot.EVENING)), now):
                    draft = {key: value for key, value in draft.items() if key not in ("date", "slot")}
                    draft["choose_day"] = True
                    replies.insert(0, ("day_not_possible", {}))
                else:
                    replies.insert(0, ("day_possible", {"day": chosen}))
            if ("bad_pincode", {}) not in replies or missing != ["pincode"]:
                replies.append(("ask_address", {"missing": missing}))
            return Turn(State("address", draft), replies)

    if draft["type"] != "reschedule" and "date" not in draft and "choose_day" not in draft:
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


def _stop() -> Turn:
    return Turn(State("stopped", {}), [("stopped", {})], "opt_out")


def _carry_on(state: State) -> Turn:
    """They do not want to stop, so go back to where the chat was."""
    if state.stage in ("writing", "done"):
        return Turn(state, [("already_done", {})])
    if state.stage == "confirm":
        return Turn(state, [_question(state)])
    return Turn(State("asking", {}), [("what_instead", {})])


def _question(state: State) -> tuple[str, dict[str, Any]]:
    return f"confirm_{state.draft.get('reason') or state.draft['type']}", {}


def _ask_again(state: State) -> list[tuple[str, dict[str, Any]]]:
    """The question that is still open, for a customer who could not read it."""
    match state.stage:
        case "asking":
            return [("what_to_do", {})]
        case "slot" if "date" in state.draft:
            return [("ask_time", {"day": date.fromisoformat(state.draft["date"])})]
        case "slot":
            return [("ask_slot", {})]
        case "address":
            return [("ask_address", {"missing": [part for part in ADDRESS_PARTS if part not in state.draft]})]
        case "pincode":
            return [("ask_landmark" if "pincode" in state.draft else "ask_pincode", {})]
        case "confirm":
            return [_question(state)]
        case "confirm_stop":
            return [("confirm_stop", {})]
    return []


def _missed(state: State, reply: str, *, free: bool = False) -> Turn:
    misses = state.misses + 1
    if misses >= MAX_MISSES:
        return _hand_over(state, "not_understood", "handed_over")
    replies: list[tuple[str, dict[str, Any]]] = [
        ("free", {"instead": reply, "clear": False}) if free else (reply, {})
    ]
    if state.stage == "confirm":
        replies.append(_question(state))
    return Turn(State(state.stage, state.draft, misses), replies)


def _hand_over(state: State, reason: str, reply: str) -> Turn:
    return Turn(State("team", state.draft), [(reply, {})], "hand_over", reason)


# Understanding without the AI

_STOP = re.compile(
    r"^(?:please |pls |plz )*(?:stop|unsubscribe|opt out)(?: please| pls| now| it| this| all)*$"
    r"|^(?:please |pls )*stop (?:sending|messaging|messages?|msgs?|texting|contacting|bhej|karo|kar do|these|the messages)"
    r"|\bunsubscribe\b"
    r"|^(?:please |ye |yeh |sab )*band (?:karo|kar do|kardo|kar dijiye)(?: please| ye| yeh| sab)*$"
    r"|\b(?:do not|don t|dont|never) (?:message|msg|text|contact|disturb) (?:me|us|again)"
    r"|\b(?:do not|don t|dont|never) send (?:me |us )?(?:any |any more |more |these |such )*(?:messages?|msgs?|texts?)\b"
    r"|\b(?:do not|don t|dont) (?:want|wish)(?: to)? (?:receive |get )?(?:any |more |these |your )*(?:messages|msgs|texts)\b"
    r"|\b(?:message|messages|msg|msgs)(?: bhejna| karna)? (?:band|mat)\b"
    r"|(?:संदेश|मैसेज|मेसेज)(?: भेजना| करना)? (?:बंद|मत|नहीं चाहिए)"
    r"|(?:செய்தி|மெசேஜ்)\S* (?:வேண்டாம்|அனுப்ப வேண்டாம்|அனுப்பாதீர்கள்|நிறுத்த)"
)
_YES = frozenset(
    re.findall(
        r"\S+",
        "yes y yeah yep yup yess ok okay okey correct right confirm confirmed sure fine perfect absolutely "
        "haan han ha haa haanji hanji ji sahi theek thik bilkul kardo "
        "aam aama aamaa aamam seri sari "
        "हाँ हां हा जी सही ठीक बिल्कुल बिलकुल ओके करदो "
        "ஆம் ஆமாம் ஆமா சரி சரிதான் ஓகே",
    )
)
# These may stand next to a yes, but do not mean yes by themselves.
_WITH_YES = frozenset(
    re.findall(r"\S+", "please pls thanks thank you that this it is s hai bhai bhaiya sir madam है भाई நன்றி")
)
_NO = {
    "no",
    "n",
    "nope",
    "nahi",
    "nahin",
    "nai",
    "नहीं",
    "नही",
    "जी",
    "இல்லை",
    "வேண்டாம்",
    "ji",
    "illa",
    "illai",
    "vendam",
}


_GO_AHEAD = re.compile(
    r"\b(?:go ahead|(?:make|do) (?:the|that|this) changes?|please do|do it|book it|sounds good|(?:that )?works(?: for me)?)\b"
)


def _plain(text: str) -> str:
    text = clean(text).lower()
    kept = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text)
    return " ".join(kept.split())


def is_stop(text: str) -> bool:
    """A clear STOP. Checked before anything else, and obeyed at once, without the AI."""
    return bool(_STOP.search(_plain(text)))


def yes_or_no(text: str) -> Intent | None:
    """Only an answer that leaves no doubt. Everything else is for the AI."""
    plain = _plain(text.replace("👍", " yes ")).replace("kar do", "kardo").replace("कर दो", "करदो")
    plain = _GO_AHEAD.sub(" yes ", plain)
    words = set(plain.split())
    if words & _YES and words <= _YES | _WITH_YES and "?" not in text:
        return Intent.YES
    if words and words <= _NO:
        return Intent.NO
    return None


# After a yes, any of these means that they want something else than what we asked.
_YES_BUT = re.compile(
    r"\?|\d|\b(?:but|except|unless|instead|change|different|another|other|wait|later|only|if|first|before|after|not|no|"
    r"don t|dont|never|cannot|cant|morning|afternoon|evening|night|today|tomorrow|(?:sun|mon|tues|wednes|thurs|fri|satur)day|"
    r"cash|online|upi|address|discount|free|refund|"
    r"lekin|magar|par|agar|pehle|baad|badal\w*|nahi|nahin|nhi|mat|subah|dopahar|shaam|sham|raat|aaj|kal|parso|pata|"
    r"aana+l|illa|illai|vendam|kaalai|kalai|maalai|malai|madhiyam|inru|naalai|nalai)\b"
    r"|लेकिन|मगर|पर |अगर|पहले|बाद|बदल|नहीं|नही|मत|सुबह|दोपहर|शाम|रात|आज|कल|परसों|पता"
    r"|ஆனால்|ஆனா|இல்லை|வேண்டாம்|மாற்ற|காலை|மதிய|மாலை|இரவு|இன்று|நாளை|முகவரி|முன்|பிறகு"
)
_SEND_BACK = re.compile(r"\b(?:return|back|cancel|wapas|vapas|rto|thiruppi)\b|वापस|रद्द|திருப்பி|ரத்து")


_ABOUT = {  # words that only repeat what we proposed
    "pay_online": re.compile(r"\b(?:online|upi)\b"),
    "correct_address": re.compile(r"\b(?:address|pata)\b|पता|முகவரி"),
    "return_to_origin": _SEND_BACK,
}


def agrees(text: str, intent: Intent, proposed: str) -> bool:
    """A message that starts with a yes and takes nothing back: "yes go ahead", "haan bhej do".

    Only when the AI also read a yes, or a wish for exactly what we proposed. "Yes, return it" does
    not agree to a delivery, and "ok, deliver it" does not agree to a return.
    """
    returning = proposed == "return_to_origin"
    same = CHOICES.get(intent) in (proposed, "reschedule") and not returning
    if intent is not Intent.YES and not same or "?" in text:
        return False
    plain = _GO_AHEAD.sub(" ", _plain(text))
    if proposed in _ABOUT:
        plain = _ABOUT[proposed].sub(" ", plain)
    leads = any(word in _YES for word in plain.split()[:2])
    return leads and not _YES_BUT.search(plain) and not _SEND_BACK.search(plain)


_LANGUAGES = {
    "en": "english inglish angrezi अंग्रेजी अंग्रेज़ी इंग्लिश ஆங்கிலம் ஆங்கிலத்தில் இங்கிலீஷ் இங்கிலீஷ்ல",
    "hi": "hindi हिंदी हिन्दी இந்தி இந்தியில் ஹிந்தி ஹிந்தியில்",
    "hinglish": "hinglish हिंग्लिश",
    "ta": "tamil tamizh thamizh tamizhil thamizhil tamilil tamizhla tamilla तमिल தமிழ் தமிழில் தமிழ்ல தமிழ்லே",
    "other": "telugu kannada malayalam marathi bengali bangla gujarati punjabi urdu odia oriya assamese bhojpuri "
    "तेलुगु तेलुगू मराठी बंगाली गुजराती पंजाबी उर्दू कन्नड़ मलयालम తెలుగు తెలుగులో ಕನ್ನಡ മലയാളം বাংলা ਪੰਜਾਬੀ ગુજરાતી "
    "தெலுங்கு தெலுங்கில் கன்னடம் மலையாளம்",
}
_LANGUAGE_NAMES = {name: code for code, names in _LANGUAGES.items() for name in names.split()}
# Words that may stand around the name when a message only asks for a language.
_ASKS_LANGUAGE = frozenset(
    re.findall(
        r"\S+",
        "talk speak write reply chat type respond message to me us in with please pls plz can could will you i want need "
        "prefer only use switch change language the now ok okey okay and sir madam "
        "mein me mai main ma bhasha baat bat bolo boliye bol likho likhiye karo kare karein kijiye karna kar sakte ho hai "
        "hain aap mujhe mujhse hum se bhi kya "
        "la le pesunga pesu pesungal pesalama pesalam sollunga sollu anuppunga venum mattum ungalukku theriyuma "
        "में बात करो करें कीजिए करिए बोलो बोलिए लिखो लिखिए लिखें मुझसे मुझे आप कृपया भाषा केवल "
        "பேசுங்கள் பேசுங்க பேசு பேசவும் சொல்லுங்கள் சொல்லுங்க எழுதுங்கள் அனுப்புங்கள் வேண்டும் மட்டும் தயவுசெய்து",
    )
)
_IN = {"mein", "me", "main", "mai", "la", "le", "में"}
_ALREADY_IN = {
    "தமிழில்",
    "தமிழ்ல",
    "தமிழ்லே",
    "ஆங்கிலத்தில்",
    "இந்தியில்",
    "ஹிந்தியில்",
    "tamizhil",
    "thamizhil",
    "tamilil",
}
_DENIES = frozenset(
    re.findall(
        r"\S+",
        "not no don t dont cannot cant nahi nahin nhi illa illai theriyadhu theriyathu puriyala puriyalai "
        "नहीं नही இல்லை தெரியாது புரியவில்லை புரியல",
    )
)


def named_language(text: str) -> str | None:
    """The one language of ours that a request names. None for another one, or when it is not clear which."""
    wanted: set[str] = set()  # "in Tamil", "Tamil la", "Hindi mein"
    mentioned: set[str] = set()
    for part in re.split(r"[,.;!?।\n]|\bbut\b|\blekin\b|\baana\b", text):
        words = _plain(part).split()
        if _DENIES & set(words):
            continue  # "I do not know English"
        if re.search(r"\bhindi (?:in|with) (?:english|roman)\b", " ".join(words)):
            return "hinglish"
        for before, word, after in zip(["", *words], words, [*words[1:], ""], strict=False):
            if code := _LANGUAGE_NAMES.get(word):
                mentioned.add(code)
                if before == "in" or after in _IN or word in _ALREADY_IN:
                    wanted.add(code)
    named = wanted or mentioned
    return next(iter(named)) if len(named) == 1 and named != {"other"} else None


def asks_language(text: str) -> bool:
    """A message that does nothing else than ask for a language. Longer ones are for the AI."""
    words = set(_plain(text).split())
    named = words & _LANGUAGE_NAMES.keys()
    return bool(named) and words - named <= _ASKS_LANGUAGE | _DENIES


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


_NOT_TODAY = re.compile(
    r"\b(?:not today|aaj (?:nahi|nahin|nhi|mat)|today (?:not|no))\b|आज (?:नहीं|नही|मत)|இன்று (?:வேண்டாம்|இல்லை)"
)
_DAY_AFTER = re.compile(r"\b(?:day after|parso|parson|marunaal|marunal)\b|परसों|மறுநாள்|நாளை மறு")
_TOMORROW = re.compile(r"\b(?:tomorrow|tmrw|kal|na+lai\w*|na+lai?ku\w*)\b|कल|நாளை")
_SOME_TIME = re.compile(
    r"\d|\b(?:next|after|later|week|weeks|month|months|days|few|some|agle|agla|baad|hafte|hafta|mahine|mahina|kuch din|"
    r"adutha|varam|vaaram|maasam|madham|piragu|apparam|kazhichu)\b"
    r"|अगले|अगला|बाद|हफ़?्ते|हफ़?्ता|महीने|दिन|அடுத்த|வார|மாத|பிறகு|அப்புறம்|கழித்து|நாட்க"
)
# "What days can you come?" asks for our days. It names none, so it is not a late one.
_WHICH_DAYS = re.compile(
    r"\b(?:what|which) (?:all )?days?\b|\b(?:kis|kaun ?s[aei]|kon ?s[aei]) din\b|(?:किस|कौन ?-?स[ेा]) दिन|எந்தெந்த நாட்\S*|எந்த நாட்\S*"
)


def _day_word(day: str, text: str) -> str:
    """The AI sometimes answers "later" or "today" although the words say something else."""
    plain = _plain(text)
    if day == "today" and _NOT_TODAY.search(plain):
        return "none"
    if day == "later":
        if _DAY_AFTER.search(plain):
            return "day_after_tomorrow"
        if not _SOME_TIME.search(_WHICH_DAYS.sub(" ", plain)):  # then only another day, not a late one
            return "tomorrow" if _TOMORROW.search(plain) else "none"
    return day


_MONTHS = {
    name.lower(): number
    for names in wording.MONTHS.values()
    for number, full in enumerate(names, 1)
    for name in (full, full[:3] if full.isascii() else full)
} | {"sept": 9}
_MONTH_NAMES = "|".join(sorted(map(re.escape, _MONTHS), key=len, reverse=True))
# Only next to a number, because "may" is also an ordinary word.
_NAMED_MONTH = re.compile(
    rf"\d\s?(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH_NAMES})(?!\w)|(?<!\w)({_MONTH_NAMES})\s+\d", re.IGNORECASE
)
_NEXT_MONTH = re.compile(r"\b(?:next month|ag[ae]?le mahine|adutha maa?sam)\b|अगले महीने|அடுத்த மாத")


_ORDINAL = re.compile(
    r"(?<!\w)(\d{1,2})(?:st|nd|rd|th)\b(?!\s+(?:cross|main|street|road|lane|avenue|floor|block|sector|phase|stage))",
    re.IGNORECASE,
)
_ADDRESS = r"(?:add?r+e+s+\w*|location|pata|पता|पते|முகவரி\w*)"
_ANY_ADDRESS = re.compile(_ADDRESS, re.IGNORECASE)
_OTHER = (
    r"(?:new|another|different|other|change|changed|update|correct|wrong|naya|naye|nayi|doosr[aei]|dusr[aei]|alag|badal\w*|"
    r"galat|नया|नए|नये|दूसरे|दूसरा|बदल\S*|गलत|ग़लत|புதிய|புது|வேறு|வேற|மாற்ற\S*|தவறு)"
)
_OTHER_ADDRESS = re.compile(
    rf"{_OTHER}\s+(?:\S+\s+){{0,2}}?{_ADDRESS}|{_ADDRESS}\s+(?:\S+\s+){{0,2}}?{_OTHER}", re.IGNORECASE
)


_PAYS_ONLINE = re.compile(r"\b(?:g ?pay|google pay|phone ?pe|paytm|upi|pay online|online pay\w*)\b")
_NOT_ONLINE = re.compile(r"\b(?:not|no|don t|dont|cant|nahi|nahin|nhi|cash|illa|illai|vendam)\b")
_WANTS_IT = re.compile(
    r"\b(?:want|need) (?:it|this|that|the (?:parcel|order|package))\b|\bchahiye\b|चाहिए|வேணும்|வேண்டும்|\bvenum\b"
)
_WANTS_NOT = re.compile(
    r"\b(?:not|no|don t|dont|never|nahi|nahin|nhi|illa|illai|vendam)\b|नहीं|नही|வேண்டாம்|இல்லை"
)
_LEADING_NO = re.compile(r"^(?:no|nope|nahi|nahin|nhi|illa|illai|नहीं|नही|இல்லை)(?: |$)")
_ONLY_CHEAPER = re.compile(
    r"\b(?:only if|if you (?:give|make|reduce)|agar|provided)\b.*\b(?:off|less|discount|cheaper|cashback|refund|kam(?! se)|sasta)\b"
)


def _other_address(text: str) -> bool:
    return bool(_OTHER_ADDRESS.search(clean(text)))


def _on_date(number: int, text: str, today: date) -> date | None:
    """The next day with this number, in the month they named if they named one."""
    found = _NAMED_MONTH.search(clean(text))
    month = _MONTHS[(found[1] or found[2]).lower()] if found else None
    later = bool(_NEXT_MONTH.search(_plain(text)))
    for ahead in range(400):
        day = today + timedelta(days=ahead)
        if day.day == number and month in (None, day.month) and not (later and day.month == today.month):
            return day
    return None


_PAYMENT_PROBLEM = re.compile(
    # They say that they have paid
    r"\b(?:(?:i|we|have|ve|already|just) paid|paid (?:it|already|now|online)|"
    r"payment (?:is |has been |was )?(?:done|complete|completed|made|successful)|"
    r"(?:pay|payment|paise|paisa) (?:bhi )?(?:kar di\w*|kar diy\w*|ho gay\w*|ho chuk\w*|bhej di\w*|panniten|pannitten|pannittaen))\b"
    r"|(?:भुगतान|पेमेंट|पैसे|पैसा) (?:कर दि|कर चुक|हो गय|हो चुक|भेज दि)"
    r"|(?:செலுத்தி|கட்டி|அனுப்பி|பண்ணி)(?:விட்டேன்|ட்டேன்|யாச்சு| விட்டேன்)|பேமெண்ட் முடிந்த"
    # or that paying does not work
    r"|\b(?:link|payment|upi|page|pay)\b.{0,20}\b(?:not (?:work|open|load|go)\w*|(?:isn|doesn|won|can|didn) t (?:work|open|load|go)\w*|"
    r"fail\w*|expired?|error|stuck|declined|broken|(?:nahi|nahin|nhi) (?:chal|khul|ho)\w*|(?:work|kaam) (?:nahi|nahin|nhi|aagala|agala)|(?:nahi|nahin|nhi) kar pa)\b"
    r"|(?:लिंक|पेमेंट|भुगतान).{0,20}(?:नहीं (?:चल|खुल|हो)|काम नहीं|फेल)"
    r"|(?:லிங்க்|இணைப்பு|பேமெண்ட்|பணம்).{0,25}(?:வேலை செய்ய|திறக்க|ஓபன் ஆக|தோல்வி)"
)
_LINK = re.compile(r"\blinks?\b|लिंक|லிங்க்|இணைப்ப")

_CASH = re.compile(r"\b(?:cash|cod|nakad)\b|नकद|कैश|ரொக்க|கேஷ்")
_NO_CASH = re.compile(r"\b(?:no|not|without|dont|don t|nahi|nahin|nhi|illa\w*)\b|नहीं|नही|இல்ல")


def _about_payment(text: str) -> str | None:
    plain = _plain(text)
    if _PAYMENT_PROBLEM.search(plain):
        return "problem"
    if _LINK.search(plain):
        return "link"
    # "I will pay cash instead", but not "I have no cash"
    return "problem" if _CASH.search(plain) and not _NO_CASH.search(plain) else None


def from_reading(reading: Reading, now: datetime, text: str) -> Said:
    """Turn the AI's words for a day into a date, using India time."""
    today = now.astimezone(IST).date()
    offsets = {"today": 0, "tomorrow": 1, "day_after_tomorrow": 2, "in_3_days": 3, "later": 30}
    weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    word = _day_word(reading.day, text)
    slot = None if reading.slot == "none" else Slot(reading.slot)
    day: date | None = None
    ordinal = _ORDINAL.search(clean(text))
    number = reading.day_of_month or (int(ordinal[1]) if ordinal and word == "none" else 0)
    if number:
        day = _on_date(number, text, today)
    elif word == "none" and slot and _TOMORROW.search(_plain(text)) and not _DAY_AFTER.search(_plain(text)):
        day = today + timedelta(days=1)  # "kal 7 baje": with a time, it cannot mean yesterday
    elif word in offsets:
        day = today + timedelta(days=offsets[word])
    elif word in weekdays:
        day = today + timedelta(days=(weekdays.index(word) - today.weekday()) % 7)
    intent, asks = reading.intent, tuple(reading.asks)
    if intent in (Intent.CHOOSE_SLOT, Intent.QUESTION, Intent.UNCLEAR) and _other_address(text):
        intent = Intent.FIX_ADDRESS
    if intent is Intent.UNCLEAR and _WANTS_IT.search(_plain(text)) and not _WANTS_NOT.search(_plain(text)):
        intent = Intent.CHOOSE_SLOT
    if intent is Intent.NO_LONGER_WANTS and (day or slot):  # "No, make it morning" refuses the time only
        plain = _LEADING_NO.sub("", _plain(text))
        refuses = _WANTS_NOT.search(plain) or _SEND_BACK.search(plain)
        intent = intent if refuses else Intent.CHOOSE_SLOT
    if intent is Intent.CHOOSE_SLOT:  # the AI tends to see only the day
        plain = _plain(text)
        if _ONLY_CHEAPER.search(plain):
            intent = Intent.DISCOUNT
        elif _PAYS_ONLINE.search(plain) and not _NOT_ONLINE.search(plain):
            intent = Intent.PAY_ONLINE
    if not _ANY_ADDRESS.search(clean(text)):  # "where is my parcel" does not ask for their address
        asks = tuple(topic for topic in asks if topic != "current_address")
    return Said(intent, day, slot, certain=False, asks=asks, payment=_about_payment(text))
