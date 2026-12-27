"""The last look at a reply that the AI wrote. Whatever fails here is replaced by a fixed sentence.

Fixed rules come first, then the AI looks at the meaning (SarvamClient.breaks_rules). Bookings, returns,
dates, addresses and payment links never come from the AI: those are always fixed sentences.
"""

import re
import unicodedata

MAX_LENGTH = 320

_FORBIDDEN = re.compile(
    # money, or anything given away
    r"refund|discount|cash\s?back|\bfree\b|muft|compensat|voucher|coupon|\boffer\b|waive|money back|paise (?:wapas|vapas)|"
    r"rupee|\brs\b|₹|रिफंड|रिफ़ंड|छूट|मुफ़्त|मुफ्त|कैशबैक|मुआवज|पैसे वापस|தள்ளுபடி|இலவச|பணத்தை திரும்ப|பணம் திரும்ப|ரீஃபண்ட்|"
    # done, or certain
    r"guarant|promise|assure|definitely|\bbooked\b|\bconfirmed\b|\bcancell?ed\b|\bscheduled\b|has been|have been|look into|arrange|"
    r"on (?:its|the) way|gara?nti|pakka|vaada|गारंटी|वादा|पक्का|உத்தரவாதம்|உறுதியளி|"
    # days and times
    r"\b(?:today|tomorrow|tonight|monday|tuesday|wednesday|thursday|friday|saturday|sunday|aaj|kal|parso)\b|"
    r"आज|कल|परसों|இன்று|நாளை|"
    # what only a person may say, and leftovers
    r"\bi am (?:a )?(?:human|person)\b|\bstop\b|https?:|www\.|@|[\[\]{}<>]",
    re.IGNORECASE,
)


def problem(reply: str, language: str) -> str | None:
    """Why this reply must not be sent, or None."""
    if not reply.strip() or len(reply) > MAX_LENGTH:
        return "length"
    if any(c.isdigit() for c in reply):
        return "number"
    if _FORBIDDEN.search(unicodedata.normalize("NFC", reply)):
        return "forbidden words"
    if _script(reply) != {"hi": "DEVANAGARI", "ta": "TAMIL"}.get(language, "LATIN"):
        return "language"
    return None


def _script(text: str) -> str:
    """The script most letters are in. "Dellivery" and brand names stay in Roman letters."""
    names = [unicodedata.name(c, "").split(" ")[0] for c in text if c.isalpha()]
    return max(("LATIN", "DEVANAGARI", "TAMIL"), key=names.count) if names else ""
