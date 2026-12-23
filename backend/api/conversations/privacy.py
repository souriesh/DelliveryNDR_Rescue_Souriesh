"""Keeps phone numbers and addresses away from the AI, and reads addresses without it.

When in doubt a message is treated as an address and stays here. The customer then gets a
form, which costs them a moment. Sending an address out could not be undone.
"""

import re
import unicodedata

from integrations.ai.sarvam import SafeText

_LATIN = r"""\b(?:address|pata(?!\s+nah)|flat|house|h\.?\s?no|plot|apartments?|apt|building|bldg|tower|block|floor|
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
_PINCODE = re.compile(r"(?<!\d)(?:\d{5,7}|\d{3}[ -]\d{3})(?!\d)")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
_LONG_NUMBER = re.compile(r"\d[\d\s().-]*\d[\d\s().-]*\d")  # three or more digits, however spaced
_CONTACT = re.compile(r"\S+@\S+|https?://\S+|www\.\S+", re.IGNORECASE)


def clean(text: str) -> str:
    """One form for every script: composed characters and ASCII digits."""
    text = unicodedata.normalize("NFC", text)
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and not c.isascii() else c for c in text)


def may_hold_address(text: str, known_address: str = "") -> bool:
    text = _PHONE.sub(" ", clean(text))
    known = {word for word in _words(known_address) if len(word) >= 4}
    return bool(
        _ADDRESS_WORDS.search(text)
        or _INDIC_WORDS.search(text)
        or _HOUSE_NUMBER.search(text)
        or _PINCODE.search(text)
        or known & set(_words(text))
    )


def make_safe(text: str, *, known_address: str, customer_name: str) -> SafeText | None:
    """The text with private details removed, or None if it must not be sent at all."""
    if may_hold_address(text, known_address):
        return None
    text = _CONTACT.sub("[link]", clean(text))
    text = _LONG_NUMBER.sub("[number]", text)
    for word in _words(customer_name):
        if len(word) >= 3:
            text = re.sub(rf"\b{re.escape(word)}\b", "[name]", text, flags=re.IGNORECASE)
    return SafeText(text)


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+", clean(text).lower())


# Reading an address

_PIN_LABEL = r"(?:\b(?:pin\s?code|pin)\b|पिन\s?कोड|पिनकोड|பின்கோடு)?\s*(?:is|hai|है|:|-|no\.?)?\s*"
_PIN_PART = re.compile(_PIN_LABEL + _PINCODE.pattern, re.IGNORECASE)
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


def read_address(text: str) -> dict[str, str]:
    """The parts that can be recognised: line1, landmark, pincode. The customer confirms them after."""
    text = _PHONE.sub(" ", clean(text)).replace("\n", ", ")
    parts: dict[str, str] = {}
    if pin := _PINCODE.search(text):
        parts["pincode"] = re.sub(r"\D", "", pin[0])
        text = _PIN_PART.sub(" , ", text, count=1)

    lines: list[str] = []
    for piece in re.split(r"[,;:।]|\.\s|\.$", text):
        piece = piece.strip(" .-")
        found = _LANDMARK_FIRST.match(piece) or _LANDMARK_LAST.match(piece)
        if found and "landmark" not in parts:
            parts["landmark"] = found[1].strip()
        elif lines or re.search(r"\d", piece):  # an address starts at the first piece with a number
            lines.append(_INTRO.sub("", piece))
    if line1 := ", ".join(line for line in lines if re.search(r"\w", line)):
        parts["line1"] = line1
    return parts
