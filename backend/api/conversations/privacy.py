"""Keeps phone numbers and addresses away from the AI, and reads addresses without it.

When a message may hold an address, the AI gets only its everyday words, from a fixed list. Every
other word and number is hidden, so "what is my address" is understood and an address never leaves.
"""

import re
import unicodedata

from api.conversations.common_words import ADDRESS_TALK, COMMON, FILLER
from integrations.ai.sarvam import SafeText

_LATIN = r"""\b(?:add?r+e+s+\w*|pata(?!\s+nah)|flat|house|h\.?\s?no|plot|apartments?|apt|building|bldg|tower|block|floor|
sector|street|road|rd|lane|gali|nagar|colony|society|enclave|vihar|marg|chowk|layout|extension|cross|phase|
near|opposite|opp|behind|beside|landmark|pin\s?code|pin|makaa?n|ghar\s+(?:no|number)|village|gaon|mohalla|
ke\s+pass?|ke\s+paas|ke\s+saa?mne|ke\s+peeche|temple|mandir|masjid|church|school|hospital|station|
(?:live|living|stay|staying|moved|shifted|located)\s+(?:at|in|to|near)|rehta|rehti|rehte)\b"""
_INDIC = (
    r"पता(?!\s*नहीं)|पिन|मकान|फ्लैट|फ़्लैट|प्लॉट|गली|सड़क|रोड|नगर|कॉलोनी|सेक्टर|के पास|के सामने|के पीछे|मंदिर|"
    r"मोहल्ल|गाँव|गांव|लैंडमार्क|रहता|रहती|रहते|"
    r"முகவரி|பின்கோடு|தெரு|நகர்|சாலை|அருகில்|எதிரில்|வீட்டு எண்|மாடி|கோவில்|கோயில்|கிராம|வசிக்கி"
)
_ADDRESS_WORDS = re.compile(_LATIN, re.IGNORECASE | re.VERBOSE)
_INDIC_WORDS = re.compile(_INDIC)
_HOUSE_NUMBER = re.compile(
    r"\b[A-Za-z]{1,2}\s?[-/]\s?\d|\b[A-Za-z]\d+\b|\b\d+\s?/\s?\d+|\b\d+[A-Fa-f]\b|#\s?\d"
)
PINCODE = re.compile(r"(?<!\d)(?:\d{5,7}|\d{3}[ -]\d{3})(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
# "I stay at home" says when someone is in, not where they live.
_AT_HOME = re.compile(
    r"\bghar\s+(?:pe|par|mein|me)\s+(?:(?:hi|bhi|toh?|nahi|nahin|koi|hamesha)\s+){0,2}reh(?:ta|ti|te)\b"
    r"|\b(?:stay|staying|live)\s+at\s+home\b"
    r"|घर\s+(?:पर|पे|में)\s+(?:(?:ही|भी|तो|नहीं|कोई|हमेशा)\s+){0,2}रहत[ाीे]",
    re.IGNORECASE,
)
# A place can still be named next to it: "Andheri mein", "in Andheri".
_IN_PLACE = re.compile(
    r"(\w+)\s+(?:mein|me|main|pe|par|se)\b|([^\W\d_][\w\u0900-\u097f]*)\s+(?:में|पर|पे|से)(?!\w)|\b(?:in|at|from)\s+(\w+)",
    re.IGNORECASE,
)
_NOT_A_PLACE = frozenset(
    re.findall(
        r"\S+",
        "the morning afternoon evening night office work home ghar kaam din subah dopahar shaam sham raat "
        "ko hi aaj kal parso to toh aur haan nahi baje der hum "
        "घर दिन सुबह दोपहर शाम रात कल आज परसों काम दफ़्तर ऑफिस",
    )
)
_LONG_NUMBER = re.compile(r"\d[\d\s().-]*\d[\d\s().-]*\d")  # three or more digits, however spaced
_CONTACT = re.compile(r"\S+@\S+|https?://\S+|www\.\S+", re.IGNORECASE)


def clean(text: str) -> str:
    """One form for every script: composed characters and ASCII digits."""
    text = unicodedata.normalize("NFC", text)
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text)


def may_hold_address(text: str, known_address: str = "") -> bool:
    text = _PHONE.sub(" ", clean(text))
    if (without := _AT_HOME.sub(" , ", text)) != text and not _names_a_place(without):
        text = without
    known = {word for word in _words(known_address) if len(word) >= 4}
    return bool(
        _ADDRESS_WORDS.search(text)
        or _INDIC_WORDS.search(text)
        or _HOUSE_NUMBER.search(text)
        or PINCODE.search(text)
        or known & set(_words(text))
    )


def _names_a_place(text: str) -> bool:
    found = (next(filter(None, match.groups())) for match in _IN_PLACE.finditer(text))
    return any(word.lower() not in _NOT_A_PLACE for word in found)


def make_safe(text: str, *, known_address: str, customer_name: str) -> SafeText:
    """The text with private details removed."""
    if may_hold_address(text, known_address):
        return hide(text, known_address=known_address, customer_name=customer_name)
    text = _CONTACT.sub("[link]", clean(text))
    text = _LONG_NUMBER.sub("[number]", text)
    for word in _words(customer_name):
        if len(word) >= 3:
            text = re.sub(rf"\b{re.escape(word)}\b", "[name]", text, flags=re.IGNORECASE)
    return SafeText(text)


_BETWEEN = re.compile(r"([\s,.;:!?/()\-–।'\"’]+)")
_WHEN_WORD = re.compile(r"\d{1,2}(?:st|nd|rd|th|am|pm)", re.IGNORECASE)
_AFTER_NUMBER = frozenset(
    re.findall(
        r"\S+",
        "am pm baje day days din hour hours week weeks hafte tareekh tarikh january february march april june july august "
        "september october november december jan feb mar apr jun jul aug sep sept oct nov dec बजे दिन तारीख हफ्ते हफ़्ते",
    )
)


def hide(text: str, *, known_address: str, customer_name: str, also_fine: str = "") -> SafeText:
    """Only everyday words, days and times. Everything else could be part of an address or a name."""
    text = _PHONE.sub(" [number] ", _CONTACT.sub(" [link] ", clean(text)))
    private = {word for word in _words(f"{known_address} {customer_name}") if len(word) >= 3} - ADDRESS_TALK
    fine = (COMMON | set(also_fine.lower().split())) - private
    pieces = _BETWEEN.split(text)
    words, shown = pieces[::2], []
    for index, word in enumerate(words):
        after = words[index + 1].lower() if index + 1 < len(words) else ""
        is_time = word.isdigit() and len(word) <= 2 and after in _AFTER_NUMBER
        if (
            word.lower() in fine
            or word in ("[link]", "[number]")
            # "30th next month", but not "2nd Cross"
            or (_WHEN_WORD.fullmatch(word) and after in ("", *fine) and after not in ("main", "street"))
            or is_time
            or not any(c.isalnum() for c in word)
        ):
            shown.append(word)
        else:
            shown.append("[number]" if any(c.isdigit() for c in word) else "[private]")
    joined = "".join(word + between for word, between in zip(shown, [*pieces[1::2], ""], strict=True))
    return SafeText(re.sub(r"\[private\](?:[\s,.\-]*\[private\])+", "[private]", joined).strip())


def says_something(safe: SafeText) -> bool:
    """False when hardly more than the address itself was written, so there is nothing to ask the AI."""
    words = {word.lower() for word in _BETWEEN.split(safe)[::2]}
    return bool(words & (COMMON - ADDRESS_TALK - FILLER))


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", clean(text).lower())


# Reading an address

_PIN_LABEL = r"(?:\b(?:pin\s?code|pin)\b|पिन\s?कोड|पिनकोड|பின்கோடு)?\s*(?:is|hai|है|:|-|no\.?)?\s*"
_PIN_PART = re.compile(_PIN_LABEL + PINCODE.pattern, re.IGNORECASE)
_LANDMARK_FIRST = re.compile(
    r"^(?:landmark(?:\s+is)?|near(?:\s+by)?|opposite(?:\s+to)?|opp\.?|behind|beside|लैंडमार्क)\W+(.+)$",
    re.IGNORECASE,
)
_LANDMARK_LAST = re.compile(
    r"^(.+?)\s*(?:\bke\s+paa?ss?|\bke\s+saa?mne|\bke\s+peeche|के पास|के सामने|के पीछे|அருகில்|எதிரில்)(?:\s+(?:hai|है))?$",
    re.IGNORECASE,
)
_INTRO = re.compile(
    r"^(?:(?:sorry|actually|the|my|new|full|correct|sahi|naya|address|pata|पता|முகவரி|it|is|it's|its|hai|है)\s+)+",
    re.IGNORECASE,
)


_HOUSE = r"flat|house|h\.?\s?no|plot|door|room|shop|building|bldg|tower|block|floor|sector|street|road|lane|gali|makaa?n"
# A day or a time is not a house number, unless a street is named like that: "30th Cross".
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|"
    r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_WHEN = re.compile(
    r"\b\d{1,2}\s?(?:(?:st|nd|rd|th)\b(?!\s+(?:cross|main|street|road|lane|avenue|floor|block|sector|phase|stage))"
    rf"(?:\s+(?:of\s+)?(?:next\s+month|{_MONTH})\b)?"
    r"|(?:am|pm|baje|days?|din|hours?|weeks?|hafte|tareekh|tarikh)\b"
    rf"|{_MONTH}\b)",
    re.IGNORECASE,
)
_SURE = re.compile(rf"\b(?:{_HOUSE})\b\W*(?:(?:no|number)\W*)?\w*\d", re.IGNORECASE)


def gives_address(parts: dict[str, str]) -> bool:
    """These parts can only be an address, whatever else the message says."""
    line1 = parts.get("line1", "")
    return "pincode" in parts or bool(_HOUSE_NUMBER.search(line1) or _SURE.search(line1))


def _without_request(line: str) -> str:
    """ "please deliver on friday to flat 302" is "flat 302"."""
    words = line.split()
    start = next(
        (
            index
            for index, word in enumerate(words)
            if re.search(r"\d", word)
            or re.fullmatch(_HOUSE, word, re.IGNORECASE)
            or word.lower().strip("'") not in COMMON
        ),
        0,
    )
    return " ".join(words[start:]) if start >= 3 else line


def read_address(text: str) -> dict[str, str]:
    """The parts that can be recognised: line1, landmark, pincode. The customer confirms them after."""
    text = _WHEN.sub(" ", _PHONE.sub(" ", clean(text))).replace("\n", ", ")
    parts: dict[str, str] = {}
    if pin := PINCODE.search(text):
        parts["pincode"] = re.sub(r"\D", "", pin[0])
        text = _PIN_PART.sub(" , ", text, count=1)

    lines: list[str] = []
    for piece in re.split(r"[,;:।]|\.\s|\.$", text):
        piece = piece.strip(" .-")
        found = _LANDMARK_FIRST.match(piece) or _LANDMARK_LAST.match(piece)
        if found and "landmark" not in parts:
            parts["landmark"] = found[1].strip()
        elif lines or re.search(r"\d", piece):  # an address starts at the first piece with a number
            lines.append(_without_request(_INTRO.sub("", piece)))
    if line1 := ", ".join(line for line in lines if re.search(r"\w", line)):
        parts["line1"] = line1
    return parts
