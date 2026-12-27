"""What a message about the address or the pincode asks for. Fixed rules: the AI never sees an address."""

import re

from api.conversations.privacy import PINCODE, clean, gives_address, read_address

_PIN_WORD = r"(?:\bpin\s?codes?\b|\bpin\b|पिन\s?कोड|पिन|பின்\s?கோடு?\S*|பின்)"
_PIN = re.compile(_PIN_WORD, re.IGNORECASE)
_SERVED = re.compile(
    r"\bservi[cs]\w*able\b|\bservicib\w*\b|\b(?:in|under|within) (?:your )?(?:service|delivery) area\b"
    r"|\b(?:do|can|will|does|is) (?:you|u|dellivery|it|there)?\s*(?:guys )?(?:deliver\w*|delivery|come|service|serve)\b"
    r"|\b(?:deliver|delivery|service)\w*\b.{0,25}\b(?:available|possible|hoti|hota|hogi|hoga|milegi|karte|karoge|kar sakte|ho sakti|irukka|iruka|"
    r"pannuvi\w*|mudiyuma)\b"
    r"|(?:डिलीवरी|डिलिवरी|सर्विस|सेवा|सर्विसेबल).{0,25}(?:होती|होगी|है|करते|कर सकते|उपलब्ध|मिलेगी)|सर्विसेबल"
    r"|(?:டெலிவரி|சேவை|சர்வீஸ்).{0,25}(?:உண்டா|இருக்கா|இருக்கிறதா|செய்வீ|பண்ணுவீ|முடியுமா|கிடைக்குமா|உள்ளதா)",
    re.IGNORECASE,
)
_CHANGE = re.compile(
    r"\b(?:change|update|correct|wrong|incorrect|replace|edit|fix|use|add|set|put|new|should be|galat|badal\w*|"
    r"naya|sahi|theek|thik|kar do|kardo|kar dijiye|daal\w*|laga\w*|maat\w*|thappu|pudhu|puthu)\b"
    r"|बदल|गलत|ग़लत|नया|सही|ठीक|कर दो|कर दीजिए|डाल|लगा|மாற்ற|மாத்த|தவறு|தப்பு|புதிய|புது|சரியான|சேர்",
    re.IGNORECASE,
)
_ADDRESS = r"(?:add?r+e+s+\w*|pata|पता|पते|முகவரி\w*)"
_CURRENT = (
    r"(?:current|same|old|existing|saved|previous|registered|present|original|purana|purane|puraana|wahi|vahi|wohi|"
    r"pazhaya|athe|adhe|पुरान[ाे]|वही|मौजूदा|பழைய\S*|அதே|இப்போதைய|தற்போதைய)"
)
_SAME = re.compile(rf"(?<!\w){_CURRENT}(?!\w)", re.IGNORECASE)
_ONLY = re.compile(
    r"\b(?:only|just|sirf|bas|mattum|(?:change|update) (?:the |my )?pin\s?code)\b|सिर्फ|केवल|बस|மட்டும்",
    re.IGNORECASE,
)
_NEW_ADDRESS = re.compile(
    rf"(?:\b(?:new|different|another|other|wrong|galat|naya|doosra|dusra)\b|नया|दूसरा|गलत|புதிய|வேறு|தவறான)\s+{_ADDRESS}"
    rf"|{_ADDRESS}\W+(?:is |hi |bhi )?(?:wrong|incorrect|galat|गलत|ग़लत|தவறு|தப்பு)",
    re.IGNORECASE,
)
_KEEP = re.compile(
    # "use my current address", "wahi address rehne do", "keep the old one"
    rf"\b(?:use|keep|send|deliver|go with|leave|stick)\b.{{0,25}}\b{_CURRENT}\b"
    rf"|(?<!\w){_CURRENT}\s+(?:wala\s+)?(?:{_ADDRESS}|one|only|hi|wala|வே|ही|வீடு)?.{{0,12}}"
    r"(?:\b(?:is )?(?:fine|ok|okay|good|correct|rehne|rakho|rakhna|theek|thik|sahi|use|chalega|pothum|podhum|vachu\w*|pe|par)\b"
    r"|रहने|रख|ठीक|सही|चलेगा|போதும்|சரி|வைத்|வச்சு|பயன்படுத்|அனுப்பு)"
    rf"|^\W*(?:the |my )?{_CURRENT}\s+(?:{_ADDRESS}|one)\W*$"
    # "my address is correct", "don't change the address"
    rf"|{_ADDRESS}\W+(?:is |hai |to |toh )?(?:already )?(?:correct|right|fine|ok|okay|sahi|theek|thik|सही|ठीक|சரி)"
    rf"|\b(?:don t|dont|do not|don't|no need to|mat|not) (?:want to )?(?:change|update)\b.{{0,15}}{_ADDRESS}"
    rf"|{_ADDRESS}.{{0,10}}(?:\bmat (?:badl|change)|मत बदल|மாற்ற வேண்டாம்|மாத்த வேண்டாம்)",
    re.IGNORECASE,
)
_NOT_RIGHT = re.compile(
    r"\b(?:sahi|theek|thik) (?:nahi|nahin|nhi)\b|(?:सही|ठीक) नह[ीि]|சரியில்ல|சரி இல்ல|\b(?:not|isn t|isn't) (?:correct|right|fine|ok)\b",
    re.IGNORECASE,
)
_ASKS = re.compile(
    r"\?|^\W*(?:what|whats|which|where|is|kya|kaun)\b|\bkya hai\b|क्या है|என்ன",
    re.IGNORECASE,
)
_THAT_ONE = re.compile(
    r"\b(?:this|that|same|it|above|ye|yeh|yahi|is|wahi|woh|wo|intha|indha|antha|andha)\b|यह|यही|इस|वही|उस|இந்த|அந்த|இதை",
    re.IGNORECASE,
)
_NO_LANDMARK = re.compile(
    r"^\W*(?:(?:please|pls|ji|no|nope|nah|nahi|nahin|illa|illai|जी|नहीं|இல்லை)\W+)*"
    r"(?:skip|none|nothing|leave|no|nope|nahi|nahin|na|not needed|no need|don t have|dont have|don't have|chhod\w*|chod\w*|rehne do|"
    r"zaroorat nahi|illa|illai|vendam|venam|छोड़\w*|छोड\S*|रहने दो|नहीं|नही|ज़रूरत नहीं|जरूरत नहीं|வேண்டாம்|இல்லை|தேவையில்லை|தவிர்\S*)"
    r"(?:\W+(?:it|this|that|one|any|needed|landmark|please|pls|hai|h|ji|do|है|जी|दो|दीजिए|thanks|லேண்ட்மார்க்|அடையாளம்))*\W*$"
    r"|\b(?:no|without|skip)\b.{0,12}\blandmark\b|\blandmark\b.{0,12}\b(?:nahi|nahin|illa|illai|not)\b"
    r"|लैंडमार्क.{0,8}नहीं|(?:லேண்ட்மார்க்|அடையாளம்).{0,8}(?:இல்லை|வேண்டாம்)",
    re.IGNORECASE,
)


def last_pincode(text: str) -> str | None:
    """The last one, so "from 110053 to 560100" gives the second."""
    found = PINCODE.findall(clean(text))
    return re.sub(r"\D", "", found[-1]) if found else None


def refers_back(text: str) -> bool:
    """ "add this pincode", after they gave one earlier."""
    return bool(_THAT_ONE.search(clean(text)))


def asks_if_served(text: str) -> bool:
    """ "Is my pincode serviceable?" A question, so it changes nothing."""
    text = clean(text)
    about_pincode = _PIN.search(text) or PINCODE.search(text)
    return bool(about_pincode and _SERVED.search(text) and not _changes(text))


def changes_only_pincode(text: str) -> bool:
    """The house and the street stay as they are."""
    text = clean(text)
    if not (_PIN.search(text) or PINCODE.search(text)) or _NEW_ADDRESS.search(text):
        return False
    if gives_address({"line1": _without_pincodes(text)}) or "line1" in read_address(_without_pincodes(text)):
        return False
    gives_one = bool(PINCODE.search(text)) and not _ASKS.search(text)
    return gives_one or _changes(text)


def leaves_house_alone(text: str) -> bool:
    """Said inside the address form: "just change the pincode". A pincode alone is only a part of the form."""
    text = clean(text)
    return changes_only_pincode(text) and bool(_SAME.search(text) or _ONLY.search(text))


def keeps_address(text: str) -> bool:
    """They want the address that we already have."""
    text = clean(text)
    return not _wants_another(text) and bool(_KEEP.search(text))


def just_the_current_one(text: str) -> bool:
    """Enough while we are asking for an address: "sorry, the old one"."""
    text = clean(text)
    if keeps_address(text):
        return True
    return not (_wants_another(text) or _changes_other(text)) and bool(_SAME.search(text))


def has_no_landmark(text: str) -> bool:
    return bool(_NO_LANDMARK.search(clean(text)))


def _wants_another(text: str) -> bool:
    return any(rule.search(text) for rule in (_NEW_ADDRESS, PINCODE, _ASKS, _NOT_RIGHT))


def _changes_other(text: str) -> bool:
    """ "Change the old one", or a place such as "near the old temple"."""
    without_use = re.sub(r"\buse\b", " ", text, flags=re.IGNORECASE)
    return _changes(without_use) or bool(_PIN.search(text)) or bool(read_address(text))


def _changes(text: str) -> bool:
    return bool(_CHANGE.search(text))


def _without_pincodes(text: str) -> str:
    return PINCODE.sub(" ", text)
