"""Every sentence the bot can say. Fixed text, so it can never promise a refund or discount.

"We" is used throughout: Hindi and Tamil verbs then need no gender.
"""

from datetime import date

LANGUAGES = ("en", "hi", "hinglish", "ta")

TEXT: dict[str, dict[str, str]] = {
    "opening": {
        "en": "Hello from Dellivery. We tried to deliver your {brand} order but could not. What would you like to do? Reply STOP for no more messages.",
        "hi": "नमस्ते, Dellivery से। हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, पर नहीं पहुँचा सके। आप क्या चाहेंगे? संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "Namaste, Dellivery se. Humne aapka {brand} order deliver karne ki koshish ki, par nahi ho paya. Aap kya chahenge? Messages band karne ke liye STOP likhein.",
        "ta": "வணக்கம், Dellivery இலிருந்து. உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், முடியவில்லை. என்ன செய்ய விரும்புகிறீர்கள்? செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "reminder": {
        "en": "A quick reminder: your {brand} order is still waiting. Please tell us what you would like to do.",
        "hi": "याद दिला दें: आपका {brand} ऑर्डर अभी रुका हुआ है। कृपया बताएँ कि आप क्या चाहेंगे।",
        "hinglish": "Yaad dila dein: aapka {brand} order abhi ruka hua hai. Please batayein aap kya chahenge.",
        "ta": "ஒரு நினைவூட்டல்: உங்கள் {brand} ஆர்டர் இன்னும் காத்திருக்கிறது. என்ன செய்ய விரும்புகிறீர்கள் என்று சொல்லுங்கள்.",
    },
    "ask_again": {
        "en": "Sorry, we did not understand that. Please choose one of the options below.",
        "hi": "माफ़ कीजिए, हम समझ नहीं पाए। कृपया नीचे से एक विकल्प चुनें।",
        "hinglish": "Sorry, hum samajh nahi paaye. Please neeche se ek option chunein.",
        "ta": "மன்னிக்கவும், எங்களுக்குப் புரியவில்லை. கீழே உள்ள ஒன்றைத் தேர்ந்தெடுக்கவும்.",
    },
    "what_instead": {
        "en": "No problem. What would you like to do instead?",
        "hi": "कोई बात नहीं। आप इसके बजाय क्या चाहेंगे?",
        "hinglish": "Koi baat nahi. Aap iske badle kya chahenge?",
        "ta": "பரவாயில்லை. அதற்குப் பதிலாக என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "ask_slot": {
        "en": "Which day and time should we deliver?",
        "hi": "हम किस दिन और किस समय डिलीवरी करें?",
        "hinglish": "Hum kis din aur kis time delivery karein?",
        "ta": "எந்த நாள், எந்த நேரத்தில் டெலிவரி செய்யலாம்?",
    },
    "ask_time": {
        "en": "What time on {day}?",
        "hi": "{day} को किस समय?",
        "hinglish": "{day} ko kis time?",
        "ta": "{day} அன்று எந்த நேரத்தில்?",
    },
    "no_sunday_delivery": {
        "en": "We do not deliver on Sundays. Please choose another day.",
        "hi": "रविवार को डिलीवरी नहीं होती। कृपया दूसरा दिन चुनें।",
        "hinglish": "Sunday ko delivery nahi hoti. Please doosra din chunein.",
        "ta": "ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. வேறு நாளைத் தேர்ந்தெடுக்கவும்.",
    },
    "date_too_far": {
        "en": "We can only book up to 3 days ahead. Please choose one of these days.",
        "hi": "हम केवल अगले 3 दिनों तक की बुकिंग कर सकते हैं। कृपया इनमें से एक दिन चुनें।",
        "hinglish": "Hum sirf agle 3 din tak ki booking kar sakte hain. Please inmein se ek din chunein.",
        "ta": "அடுத்த 3 நாட்களுக்குள் மட்டுமே பதிவு செய்ய முடியும். இவற்றில் ஒரு நாளைத் தேர்ந்தெடுக்கவும்.",
    },
    "slot_passed": {
        "en": "That time has already passed. Please choose another slot.",
        "hi": "वह समय निकल चुका है। कृपया दूसरा समय चुनें।",
        "hinglish": "Woh time nikal chuka hai. Please doosra time chunein.",
        "ta": "அந்த நேரம் கடந்துவிட்டது. வேறு நேரத்தைத் தேர்ந்தெடுக்கவும்.",
    },
    "ask_address": {
        "en": "Please send your correct address. We still need: {missing}.",
        "hi": "कृपया अपना सही पता भेजें। हमें अभी चाहिए: {missing}।",
        "hinglish": "Please apna sahi address bhejein. Humein abhi chahiye: {missing}.",
        "ta": "உங்கள் சரியான முகவரியை அனுப்பவும். இன்னும் தேவை: {missing}.",
    },
    "bad_pincode": {
        "en": "We cannot deliver to that pincode. Please check it and send the correct 6-digit pincode.",
        "hi": "हम उस पिनकोड पर डिलीवरी नहीं कर सकते। कृपया जाँचकर सही 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Hum us pincode par delivery nahi kar sakte. Please check karke sahi 6 digit ka pincode bhejein.",
        "ta": "அந்த பின்கோடுக்கு டெலிவரி செய்ய முடியாது. சரிபார்த்து சரியான 6 இலக்க பின்கோடை அனுப்பவும்.",
    },
    "confirm_reschedule": {
        "en": "Deliver on {when}. Is that correct?",
        "hi": "डिलीवरी: {when}। क्या यह सही है?",
        "hinglish": "Delivery: {when}. Kya yeh sahi hai?",
        "ta": "டெலிவரி: {when}. இது சரியா?",
    },
    "confirm_correct_address": {
        "en": "New address: {address}. Delivery: {when}. Is that correct?",
        "hi": "नया पता: {address}। डिलीवरी: {when}। क्या यह सही है?",
        "hinglish": "Naya address: {address}. Delivery: {when}. Kya yeh sahi hai?",
        "ta": "புதிய முகவரி: {address}. டெலிவரி: {when}. இது சரியா?",
    },
    "confirm_pay_online": {
        "en": "You pay online with a link that we send you, and we deliver on {when}. Is that correct?",
        "hi": "आप हमारे भेजे लिंक से ऑनलाइन भुगतान करेंगे, और डिलीवरी होगी: {when}। क्या यह सही है?",
        "hinglish": "Aap hamare bheje link se online payment karenge, aur delivery hogi: {when}. Kya yeh sahi hai?",
        "ta": "நாங்கள் அனுப்பும் இணைப்பில் ஆன்லைனில் பணம் செலுத்துவீர்கள், டெலிவரி: {when}. இது சரியா?",
    },
    "confirm_did_not_order": {
        "en": "Sometimes a family member places the order. If nobody at home ordered it, we will return it to the seller. This cannot be undone. Shall we return it?",
        "hi": "कभी-कभी घर का कोई सदस्य ऑर्डर कर देता है। अगर घर में किसी ने ऑर्डर नहीं किया, तो हम इसे विक्रेता को लौटा देंगे। यह बाद में बदला नहीं जा सकता। क्या हम इसे लौटा दें?",
        "hinglish": "Kabhi kabhi ghar ka koi member order kar deta hai. Agar ghar mein kisi ne order nahi kiya, toh hum ise seller ko return kar denge. Yeh baad mein badla nahi ja sakta. Kya hum return kar dein?",
        "ta": "சில நேரம் வீட்டில் உள்ள ஒருவர் ஆர்டர் செய்திருக்கலாம். வீட்டில் யாரும் ஆர்டர் செய்யவில்லை என்றால், விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். பிறகு மாற்ற முடியாது. திருப்பி அனுப்பலாமா?",
    },
    "confirm_no_longer_wants": {
        "en": "We will return the parcel to the seller. This cannot be undone. Shall we return it?",
        "hi": "हम पार्सल विक्रेता को लौटा देंगे। यह बाद में बदला नहीं जा सकता। क्या हम इसे लौटा दें?",
        "hinglish": "Hum parcel seller ko return kar denge. Yeh baad mein badla nahi ja sakta. Kya hum return kar dein?",
        "ta": "பார்சலை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். பிறகு மாற்ற முடியாது. திருப்பி அனுப்பலாமா?",
    },
    "sending": {
        "en": "Thank you. We are sending this to the courier now and will confirm here.",
        "hi": "धन्यवाद। हम इसे अभी कूरियर को भेज रहे हैं और यहीं पुष्टि करेंगे।",
        "hinglish": "Thank you. Hum ise abhi courier ko bhej rahe hain aur yahin confirm karenge.",
        "ta": "நன்றி. இதை இப்போது கூரியருக்கு அனுப்புகிறோம், இங்கேயே உறுதி செய்வோம்.",
    },
    "one_moment": {
        "en": "Our delivery system is slow right now. Please wait, we will continue here by ourselves.",
        "hi": "हमारा डिलीवरी सिस्टम अभी धीमा है। कृपया रुकें, हम यहीं अपने आप आगे बढ़ेंगे।",
        "hinglish": "Hamara delivery system abhi slow hai. Please rukiye, hum yahin apne aap aage badhenge.",
        "ta": "எங்கள் டெலிவரி அமைப்பு இப்போது மெதுவாக உள்ளது. காத்திருக்கவும், நாங்களே இங்கே தொடர்வோம்.",
    },
    "booked": {
        "en": "Confirmed. We will try to deliver on {when}.",
        "hi": "पुष्टि हो गई। हम डिलीवरी की कोशिश करेंगे: {when}।",
        "hinglish": "Confirm ho gaya. Hum delivery ki koshish karenge: {when}.",
        "ta": "உறுதி செய்யப்பட்டது. டெலிவரி செய்ய முயல்வோம்: {when}.",
    },
    "pay_here": {
        "en": "Please pay here before the delivery: {link}",
        "hi": "कृपया डिलीवरी से पहले यहाँ भुगतान करें: {link}",
        "hinglish": "Please delivery se pehle yahan payment karein: {link}",
        "ta": "டெலிவரிக்கு முன் இங்கே பணம் செலுத்தவும்: {link}",
    },
    "returned": {
        "en": "Confirmed. The parcel is going back to the seller. You do not need to do anything.",
        "hi": "पुष्टि हो गई। पार्सल विक्रेता के पास वापस जा रहा है। आपको कुछ नहीं करना है।",
        "hinglish": "Confirm ho gaya. Parcel seller ke paas wapas ja raha hai. Aapko kuch nahi karna hai.",
        "ta": "உறுதி செய்யப்பட்டது. பார்சல் விற்பனையாளருக்குத் திரும்புகிறது. நீங்கள் எதுவும் செய்ய வேண்டாம்.",
    },
    "already_done": {
        "en": "Your request is already recorded. If you want to change it, tell us and our team will help.",
        "hi": "आपका अनुरोध पहले ही दर्ज है। बदलना हो तो बताएँ, हमारी टीम मदद करेगी।",
        "hinglish": "Aapki request pehle se note hai. Badalna ho toh batayein, hamari team madad karegi.",
        "ta": "உங்கள் கோரிக்கை ஏற்கனவே பதிவாகியுள்ளது. மாற்ற வேண்டுமென்றால் சொல்லுங்கள், எங்கள் குழு உதவும்.",
    },
    "no_promise": {
        "en": "We cannot offer refunds, discounts or free delivery. We can deliver the order again or return it to the seller. Which would you like?",
        "hi": "हम रिफंड, छूट या मुफ़्त डिलीवरी नहीं दे सकते। हम ऑर्डर दोबारा पहुँचा सकते हैं या विक्रेता को लौटा सकते हैं। आप क्या चाहेंगे?",
        "hinglish": "Hum refund, discount ya free delivery nahi de sakte. Hum order dobara deliver kar sakte hain ya seller ko return kar sakte hain. Aap kya chahenge?",
        "ta": "பணத்தைத் திரும்பத் தரவோ, தள்ளுபடியோ, இலவச டெலிவரியோ தர முடியாது. ஆர்டரை மீண்டும் டெலிவரி செய்யலாம் அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "off_topic": {
        "en": "We can only help with your {brand} delivery here. What would you like to do with it?",
        "hi": "हम यहाँ केवल आपकी {brand} डिलीवरी में मदद कर सकते हैं। आप उसके बारे में क्या चाहेंगे?",
        "hinglish": "Hum yahan sirf aapki {brand} delivery mein madad kar sakte hain. Aap uske baare mein kya chahenge?",
        "ta": "இங்கே உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். அதை என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "handed_over": {
        "en": "We have passed this to our team. They will reply to you here.",
        "hi": "हमने इसे अपनी टीम को दे दिया है। वे आपको यहीं जवाब देंगे।",
        "hinglish": "Humne ise apni team ko de diya hai. Woh aapko yahin reply karenge.",
        "ta": "இதை எங்கள் குழுவிடம் கொடுத்துள்ளோம். அவர்கள் இங்கேயே பதிலளிப்பார்கள்.",
    },
    "abusive": {
        "en": "We are sorry for the trouble. We will end this chat here. Our team can see it and will help you if you need anything.",
        "hi": "आपको हुई परेशानी के लिए हमें खेद है। हम यह चैट यहीं समाप्त करते हैं। हमारी टीम इसे देख सकती है और ज़रूरत हो तो मदद करेगी।",
        "hinglish": "Aapko hui pareshani ke liye humein khed hai. Hum yeh chat yahin khatam karte hain. Hamari team ise dekh sakti hai aur zaroorat ho toh madad karegi.",
        "ta": "உங்களுக்கு ஏற்பட்ட சிரமத்திற்கு வருந்துகிறோம். இந்த உரையாடலை இத்துடன் முடிக்கிறோம். எங்கள் குழு இதைப் பார்க்க முடியும், தேவைப்பட்டால் உதவும்.",
    },
    "stopped": {
        "en": "Done. We will not message you again.",
        "hi": "हो गया। हम आपको फिर संदेश नहीं भेजेंगे।",
        "hinglish": "Ho gaya. Hum aapko phir message nahi bhejenge.",
        "ta": "முடிந்தது. இனி உங்களுக்குச் செய்தி அனுப்ப மாட்டோம்.",
    },
}

LABELS: dict[str, dict[str, str]] = {
    "reschedule": {"en": "New delivery time", "hi": "नया डिलीवरी समय", "hinglish": "Naya delivery time", "ta": "புதிய டெலிவரி நேரம்"},
    "correct_address": {"en": "Correct my address", "hi": "पता ठीक करें", "hinglish": "Address theek karein", "ta": "முகவரியைத் திருத்து"},
    "pay_online": {"en": "Pay online", "hi": "ऑनलाइन भुगतान", "hinglish": "Online payment", "ta": "ஆன்லைனில் செலுத்து"},
    "no_longer_wants": {"en": "I don't want it", "hi": "मुझे नहीं चाहिए", "hinglish": "Mujhe nahi chahiye", "ta": "எனக்கு வேண்டாம்"},
    "did_not_order": {"en": "I didn't order this", "hi": "मैंने ऑर्डर नहीं किया", "hinglish": "Maine order nahi kiya", "ta": "நான் ஆர்டர் செய்யவில்லை"},
    "human": {"en": "Talk to a person", "hi": "किसी व्यक्ति से बात करें", "hinglish": "Kisi insaan se baat karein", "ta": "ஒருவரிடம் பேச வேண்டும்"},
    "yes": {"en": "Yes", "hi": "हाँ", "hinglish": "Haan", "ta": "ஆம்"},
    "no": {"en": "No", "hi": "नहीं", "hinglish": "Nahi", "ta": "இல்லை"},
    "send": {"en": "Send", "hi": "भेजें", "hinglish": "Bhejein", "ta": "அனுப்பு"},
    "write": {"en": "Write a message", "hi": "संदेश लिखें", "hinglish": "Message likhein", "ta": "செய்தி எழுதவும்"},
    "line1": {"en": "house number and street", "hi": "मकान नंबर और गली", "hinglish": "house number aur gali", "ta": "வீட்டு எண் மற்றும் தெரு"},
    "landmark": {"en": "landmark", "hi": "पास की पहचान (लैंडमार्क)", "hinglish": "landmark", "ta": "அருகிலுள்ள அடையாளம்"},
    "pincode": {"en": "pincode", "hi": "पिनकोड", "hinglish": "pincode", "ta": "பின்கோடு"},
    "morning": {"en": "morning", "hi": "सुबह", "hinglish": "subah", "ta": "காலை"},
    "afternoon": {"en": "afternoon", "hi": "दोपहर", "hinglish": "dopahar", "ta": "மதியம்"},
    "evening": {"en": "evening", "hi": "शाम", "hinglish": "shaam", "ta": "மாலை"},
}  # fmt: skip

_ENGLISH_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_ENGLISH_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
DAYS = {
    "en": _ENGLISH_DAYS,
    "hinglish": _ENGLISH_DAYS,
    "hi": ("सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"),
    "ta": ("திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"),
}
MONTHS = {
    "en": _ENGLISH_MONTHS,
    "hinglish": _ENGLISH_MONTHS,
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": [
        "ஜனவரி",
        "பிப்ரவரி",
        "மார்ச்",
        "ஏப்ரல்",
        "மே",
        "ஜூன்",
        "ஜூலை",
        "ஆகஸ்ட்",
        "செப்டம்பர்",
        "அக்டோபர்",
        "நவம்பர்",
        "டிசம்பர்",
    ],
}


def say(key: str, language: str, **values: str) -> str:
    return TEXT[key][language].format(**values)


def label(key: str, language: str) -> str:
    return LABELS[key][language]


def day_name(day: date, language: str) -> str:
    return f"{DAYS[language][day.weekday()]}, {day.day} {MONTHS[language][day.month - 1]}"


def when(day: date, slot: str, language: str) -> str:
    return f"{day_name(day, language)}, {label(slot, language)}"
