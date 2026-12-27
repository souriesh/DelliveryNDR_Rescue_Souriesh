"""Every fixed sentence. Whatever is about a booking, a return, money or an address is said with these.

Only small talk and general questions get a reply that the AI wrote, after guard.py has checked it.

"We" is used throughout: Hindi and Tamil verbs then need no gender.
"""

from datetime import date

from core.brands import Brand

LANGUAGES = ("en", "hi", "hinglish", "ta")

TEXT: dict[str, dict[str, str]] = {
    "opening": {
        "en": "{hello} We tried to deliver your {brand} order but could not. What would you like to do? Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, पर नहीं पहुँचा सके। आप क्या चाहेंगे? संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, par nahi ho paya. Aap kya chahenge? Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், முடியவில்லை. என்ன செய்ய விரும்புகிறீர்கள்? செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "opening_no_cash": {
        "en": "{hello} We tried to deliver your {brand} order, but the cash was not ready. You can pay online with a link that we send you, or we can come on another day. What would you like to do? Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, पर नकद तैयार नहीं था। आप हमारे भेजे लिंक से ऑनलाइन भुगतान कर सकते हैं, या हम किसी और दिन आ सकते हैं। आप क्या चाहेंगे? संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, par cash ready nahi tha. Aap hamare bheje link se online payment kar sakte hain, ya hum kisi aur din aa sakte hain. Aap kya chahenge? Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், ஆனால் பணம் தயாராக இல்லை. நாங்கள் அனுப்பும் இணைப்பில் ஆன்லைனில் பணம் செலுத்தலாம், அல்லது வேறொரு நாள் வரலாம். என்ன செய்ய விரும்புகிறீர்கள்? செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "opening_address": {
        "en": "{hello} We tried to deliver your {brand} order, but there was a problem with the address. You can correct the address, or choose a new day if it is already right. What would you like to do? Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, पर पते में कोई समस्या थी। आप पता ठीक कर सकते हैं, या पता सही हो तो नया दिन चुन सकते हैं। आप क्या चाहेंगे? संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, par address mein koi problem thi. Aap address theek kar sakte hain, ya address sahi ho to naya din chun sakte hain. Aap kya chahenge? Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், ஆனால் முகவரியில் ஒரு சிக்கல் இருந்தது. முகவரியைத் திருத்தலாம், அல்லது முகவரி சரியாக இருந்தால் புதிய நாளைத் தேர்வு செய்யலாம். என்ன செய்ய விரும்புகிறீர்கள்? செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "opening_refused": {
        "en": "{hello} We tried to deliver your {brand} order, and the courier noted that the parcel was not accepted. If you still want it, we can come on another day. If not, we can send it back. What would you like to do? Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, और कूरियर ने लिखा कि पार्सल नहीं लिया गया। अगर आपको यह अब भी चाहिए, तो हम किसी और दिन आ सकते हैं। नहीं चाहिए, तो हम इसे वापस भेज सकते हैं। आप क्या चाहेंगे? संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, aur courier ne likha ki parcel nahi liya gaya. Agar aapko yeh ab bhi chahiye, to hum kisi aur din aa sakte hain. Nahi chahiye, to hum ise wapas bhej sakte hain. Aap kya chahenge? Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், பார்சல் பெறப்படவில்லை என்று கூரியர் குறிப்பிட்டுள்ளார். இன்னும் வேண்டுமென்றால், வேறொரு நாள் வரலாம். வேண்டாமென்றால், திருப்பி அனுப்பலாம். என்ன செய்ய விரும்புகிறீர்கள்? செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "opening_later_day": {
        "en": "{hello} We tried to deliver your {brand} order, and the courier noted that you asked for a later day. Which day and time suit you? We can come in the morning, afternoon or evening, up to 3 days ahead, but not on Sundays. Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, और कूरियर ने लिखा कि आपने बाद का दिन माँगा था। कौन सा दिन और समय ठीक रहेगा? हम अगले 3 दिनों तक सुबह, दोपहर या शाम को आ सकते हैं, पर रविवार को नहीं। संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, aur courier ne likha ki aapne baad ka din maanga tha. Kaun sa din aur time theek rahega? Hum agle 3 din tak subah, dopahar ya shaam ko aa sakte hain, par Sunday ko nahi. Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், நீங்கள் வேறு நாள் கேட்டதாகக் கூரியர் குறிப்பிட்டுள்ளார். எந்த நாள், எந்த நேரம் வசதியாக இருக்கும்? அடுத்த 3 நாட்களுக்குள் காலை, மதியம் அல்லது மாலையில் வரலாம், ஆனால் ஞாயிற்றுக்கிழமை இல்லை. செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "opening_not_reached": {
        "en": "{hello} We tried to deliver your {brand} order, but the courier could not reach you. When should we come again? We can come in the morning, afternoon or evening, up to 3 days ahead, but not on Sundays. Reply STOP for no more messages.",
        "hi": "{hello} हमने आपका {brand} ऑर्डर पहुँचाने की कोशिश की, पर कूरियर का आपसे संपर्क नहीं हो पाया। हम दोबारा कब आएँ? हम अगले 3 दिनों तक सुबह, दोपहर या शाम को आ सकते हैं, पर रविवार को नहीं। संदेश बंद करने के लिए STOP लिखें।",
        "hinglish": "{hello} Humne aapka {brand} order deliver karne ki koshish ki, par courier ka aapse contact nahi ho paya. Hum dobara kab aayein? Hum agle 3 din tak subah, dopahar ya shaam ko aa sakte hain, par Sunday ko nahi. Messages band karne ke liye STOP likhein.",
        "ta": "{hello} உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முயன்றோம், ஆனால் கூரியரால் உங்களைத் தொடர்புகொள்ள முடியவில்லை. மீண்டும் எப்போது வரலாம்? அடுத்த 3 நாட்களுக்குள் காலை, மதியம் அல்லது மாலையில் வரலாம், ஆனால் ஞாயிற்றுக்கிழமை இல்லை. செய்திகளை நிறுத்த STOP என்று அனுப்பவும்.",
    },
    "reminder": {
        "en": "A quick reminder: your {brand} order is still waiting. Please tell us what you would like to do.",
        "hi": "याद दिला दें: आपका {brand} ऑर्डर अभी रुका हुआ है। कृपया बताएँ कि आप क्या चाहेंगे।",
        "hinglish": "Yaad dila dein: aapka {brand} order abhi ruka hua hai. Please batayein aap kya chahenge.",
        "ta": "ஒரு நினைவூட்டல்: உங்கள் {brand} ஆர்டர் இன்னும் காத்திருக்கிறது. என்ன செய்ய விரும்புகிறீர்கள் என்று சொல்லுங்கள்.",
    },
    "reminder_friendly": {
        "en": "Just checking in! Your {brand} order is still waiting for you. What would you like to do?",
        "hi": "बस याद दिला रहे हैं! आपका {brand} ऑर्डर अभी भी आपका इंतज़ार कर रहा है। आप क्या चाहेंगे?",
        "hinglish": "Bas yaad dila rahe hain! Aapka {brand} order abhi bhi aapka intezaar kar raha hai. Aap kya chahenge?",
        "ta": "ஒரு சின்ன நினைவூட்டல்! உங்கள் {brand} ஆர்டர் உங்களுக்காகக் காத்திருக்கிறது. என்ன செய்யலாம்?",
    },
    "reminder_formal": {
        "en": "This is a reminder that your {brand} order is awaiting your reply. Kindly tell us what you would like to do.",
        "hi": "आपको याद दिलाना चाहते हैं कि आपके {brand} ऑर्डर के लिए आपके उत्तर की प्रतीक्षा है। कृपया बताएँ कि आप क्या चाहेंगे।",
        "hinglish": "Aapko yaad dilana chahte hain ki aapke {brand} order ke liye aapke jawab ka intezaar hai. Kripya batayein ki aap kya chahenge.",
        "ta": "உங்கள் {brand} ஆர்டர் தொடர்பாக உங்கள் பதிலுக்குக் காத்திருக்கிறோம் என்பதை நினைவூட்டுகிறோம். என்ன செய்ய விரும்புகிறீர்கள் என்று தயவுசெய்து தெரிவிக்கவும்.",
    },
    "ask_again_short": {
        "en": "Sorry, we did not understand that. What would you like to do about your {brand} order?",
        "hi": "माफ़ कीजिए, हम समझ नहीं पाए। आप अपने {brand} ऑर्डर के बारे में क्या चाहेंगे?",
        "hinglish": "Sorry, hum samajh nahi paaye. Aap apne {brand} order ke baare mein kya chahenge?",
        "ta": "மன்னிக்கவும், எங்களுக்குப் புரியவில்லை. உங்கள் {brand} ஆர்டரை என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "no_online_payment": {
        "en": "Online payment is not available for this order. What would you like to do instead?",
        "hi": "इस ऑर्डर के लिए ऑनलाइन भुगतान उपलब्ध नहीं है। आप इसके बजाय क्या चाहेंगे?",
        "hinglish": "Is order ke liye online payment available nahi hai. Aap iske badle kya chahenge?",
        "ta": "இந்த ஆர்டருக்கு ஆன்லைனில் பணம் செலுத்த முடியாது. அதற்குப் பதிலாக என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "no_promise_short": {
        "en": "We cannot offer refunds, discounts or free delivery. What would you like to do about your {brand} order?",
        "hi": "हम रिफंड, छूट या मुफ़्त डिलीवरी नहीं दे सकते। आप अपने {brand} ऑर्डर के बारे में क्या चाहेंगे?",
        "hinglish": "Hum refund, discount ya free delivery nahi de sakte. Aap apne {brand} order ke baare mein kya chahenge?",
        "ta": "பணத்தைத் திரும்பத் தரவோ, தள்ளுபடியோ, இலவச டெலிவரியோ தர முடியாது. உங்கள் {brand} ஆர்டரை என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "fact_pay_cash": {
        "en": "You can pay in cash when the parcel comes.",
        "hi": "पार्सल आने पर आप नकद भुगतान कर सकते हैं।",
        "hinglish": "Parcel aane par aap cash de sakte hain.",
        "ta": "பார்சல் வரும்போது பணமாகச் செலுத்தலாம்.",
    },
    "languages_some": {
        "en": "For this order we can write in: {languages}.",
        "hi": "इस ऑर्डर के लिए हम इन भाषाओं में लिख सकते हैं: {languages}।",
        "hinglish": "Is order ke liye hum in languages mein likh sakte hain: {languages}.",
        "ta": "இந்த ஆர்டருக்கு நாங்கள் எழுதக்கூடிய மொழிகள்: {languages}.",
    },
    "ask_again": {
        "en": "Sorry, we did not understand that. We can deliver at a new time, correct the address, let you pay online, or return the parcel.",
        "hi": "माफ़ कीजिए, हम समझ नहीं पाए। हम नए समय पर डिलीवरी कर सकते हैं, पता ठीक कर सकते हैं, ऑनलाइन भुगतान का लिंक दे सकते हैं, या पार्सल वापस भेज सकते हैं।",
        "hinglish": "Sorry, hum samajh nahi paaye. Hum naye time par deliver kar sakte hain, address theek kar sakte hain, online payment ka link de sakte hain, ya parcel wapas bhej sakte hain.",
        "ta": "மன்னிக்கவும், எங்களுக்குப் புரியவில்லை. புதிய நேரத்தில் டெலிவரி செய்யலாம், முகவரியைத் திருத்தலாம், ஆன்லைனில் பணம் செலுத்த இணைப்பு அனுப்பலாம், அல்லது பார்சலைத் திருப்பி அனுப்பலாம்.",
    },
    "what_instead": {
        "en": "No problem. What would you like to do instead?",
        "hi": "कोई बात नहीं। आप इसके बजाय क्या चाहेंगे?",
        "hinglish": "Koi baat nahi. Aap iske badle kya chahenge?",
        "ta": "பரவாயில்லை. அதற்குப் பதிலாக என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    "language_changed": {
        "en": "Sure, we will write in English.",
        "hi": "ठीक है, हम हिंदी में लिखेंगे।",
        "hinglish": "Theek hai, hum Hinglish mein likhenge.",
        "ta": "சரி, இனி தமிழில் எழுதுகிறோம்.",
    },
    "languages": {
        "en": "We can write in English, Hindi, Hinglish or Tamil. Which one would you like?",
        "hi": "हम हिंदी, अंग्रेज़ी, हिंग्लिश या तमिल में लिख सकते हैं। आप कौन सी भाषा चाहेंगे?",
        "hinglish": "Hum English, Hindi, Hinglish ya Tamil mein likh sakte hain. Aap kaunsi language chahenge?",
        "ta": "எங்களால் தமிழ், ஆங்கிலம், இந்தி அல்லது ஹிங்கிலிஷில் எழுத முடியும். எந்த மொழி வேண்டும்?",
    },
    "what_to_do": {
        "en": "What would you like to do about your {brand} order?",
        "hi": "आप अपने {brand} ऑर्डर के बारे में क्या चाहेंगे?",
        "hinglish": "Aap apne {brand} order ke baare mein kya chahenge?",
        "ta": "உங்கள் {brand} ஆர்டரை என்ன செய்ய விரும்புகிறீர்கள்?",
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
        "en": "We can only book up to 3 days ahead. Please choose an earlier day.",
        "hi": "हम केवल अगले 3 दिनों तक की बुकिंग कर सकते हैं। कृपया इससे पहले का कोई दिन चुनें।",
        "hinglish": "Hum sirf agle 3 din tak ki booking kar sakte hain. Please usse pehle ka koi din chunein.",
        "ta": "அடுத்த 3 நாட்களுக்குள் மட்டுமே பதிவு செய்ய முடியும். அதற்குள் ஒரு நாளைத் தேர்ந்தெடுக்கவும்.",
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
    "ask_pincode": {
        "en": "Sure, the house and street stay the same. What is the correct 6-digit pincode?",
        "hi": "ठीक है, मकान और गली वही रहेंगे। सही 6 अंकों का पिनकोड क्या है?",
        "hinglish": "Theek hai, ghar aur gali wahi rahenge. Sahi 6 digit ka pincode kya hai?",
        "ta": "சரி, வீடும் தெருவும் அப்படியே இருக்கும். சரியான 6 இலக்க பின்கோடு என்ன?",
    },
    "ask_landmark": {
        "en": "We deliver to that pincode, and we keep your house and street. Is there a landmark nearby? You can skip this.",
        "hi": "हम उस पिनकोड पर डिलीवरी करते हैं, और आपका मकान और गली वही रहेंगे। क्या पास में कोई लैंडमार्क है? आप इसे छोड़ सकते हैं।",
        "hinglish": "Hum us pincode par deliver karte hain, aur aapka ghar aur gali wahi rahenge. Kya paas mein koi landmark hai? Aap ise skip kar sakte hain.",
        "ta": "அந்தப் பின்கோடுக்கு டெலிவரி செய்கிறோம், உங்கள் வீடும் தெருவும் அப்படியே இருக்கும். அருகில் ஏதாவது அடையாளம் உள்ளதா? இதைத் தவிர்க்கலாம்.",
    },
    "keeping_address": {
        "en": "OK, we keep your current address.",
        "hi": "ठीक है, आपका मौजूदा पता ही रहेगा।",
        "hinglish": "Theek hai, aapka current address hi rahega.",
        "ta": "சரி, உங்கள் தற்போதைய முகவரியே இருக்கும்.",
    },
    "fact_served": {
        "en": "Yes, we deliver to pincode {pincode}.",
        "hi": "हाँ, हम पिनकोड {pincode} पर डिलीवरी करते हैं।",
        "hinglish": "Haan, hum pincode {pincode} par deliver karte hain.",
        "ta": "ஆம், பின்கோடு {pincode} க்கு டெலிவரி செய்கிறோம்.",
    },
    "fact_not_served": {
        "en": "Sorry, we do not deliver to pincode {pincode}.",
        "hi": "माफ़ कीजिए, हम पिनकोड {pincode} पर डिलीवरी नहीं करते।",
        "hinglish": "Sorry, hum pincode {pincode} par deliver nahi karte.",
        "ta": "மன்னிக்கவும், பின்கோடு {pincode} க்கு டெலிவரி செய்வதில்லை.",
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
    "confirm_stop": {
        "en": "Shall we stop sending you messages?",
        "hi": "क्या हम आपको संदेश भेजना बंद कर दें?",
        "hinglish": "Kya hum aapko messages bhejna band kar dein?",
        "ta": "உங்களுக்குச் செய்தி அனுப்புவதை நிறுத்தலாமா?",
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
    "dont_know": {
        "en": "We do not have that information here. If you like, our team can help: just ask for a person.",
        "hi": "यह जानकारी हमारे पास यहाँ नहीं है। चाहें तो हमारी टीम मदद कर सकती है: बस किसी व्यक्ति से बात करने को कहें।",
        "hinglish": "Yeh jaankari hamare paas yahan nahi hai. Aap chahein toh hamari team madad kar sakti hai: bas kisi insaan se baat karne ko kahein.",
        "ta": "அந்தத் தகவல் எங்களிடம் இங்கே இல்லை. எங்கள் குழு உதவ முடியும்: ஒருவரிடம் பேச வேண்டும் என்று சொல்லுங்கள்.",
    },
    "day_possible": {
        "en": "Sure, {day} is possible.",
        "hi": "ज़रूर, {day} को हो सकता है।",
        "hinglish": "Zaroor, {day} ko ho sakta hai.",
        "ta": "சரி, {day} அன்று முடியும்.",
    },
    "day_not_possible": {
        "en": "That day is not possible: we can only deliver within the next 3 days, and not on Sundays. You can pick a day right after the address.",
        "hi": "उस दिन नहीं हो पाएगा: हम केवल अगले 3 दिनों में डिलीवरी कर सकते हैं, और रविवार को नहीं। पते के ठीक बाद आप दिन चुन सकते हैं।",
        "hinglish": "Us din nahi ho payega: hum sirf agle 3 din mein delivery kar sakte hain, aur Sunday ko nahi. Address ke theek baad aap din chun sakte hain.",
        "ta": "அந்த நாளில் முடியாது: அடுத்த 3 நாட்களுக்குள் மட்டுமே டெலிவரி செய்ய முடியும், ஞாயிற்றுக்கிழமை இல்லை. முகவரி கொடுத்த பிறகு நாளைத் தேர்ந்தெடுக்கலாம்.",
    },
    "fact_current_address": {
        "en": "The address we have is: {current}.",
        "hi": "हमारे पास यह पता है: {current}।",
        "hinglish": "Hamare paas yeh address hai: {current}.",
        "ta": "எங்களிடம் உள்ள முகவரி: {current}.",
    },
    "fact_order_details": {
        "en": "Your {brand} order: {items}.",
        "hi": "आपका {brand} ऑर्डर: {items}।",
        "hinglish": "Aapka {brand} order: {items}.",
        "ta": "உங்கள் {brand} ஆர்டர்: {items}.",
    },
    "fact_amount_to_pay": {
        "en": "The amount to pay for this order is ₹{amount}.",
        "hi": "इस ऑर्डर के लिए ₹{amount} देने हैं।",
        "hinglish": "Is order ke liye ₹{amount} dene hain.",
        "ta": "இந்த ஆர்டருக்குச் செலுத்த வேண்டிய தொகை ₹{amount}.",
    },
    "fact_delivery_status": {
        "en": "We tried to deliver on {tried}, but could not: {reason}. No new delivery is booked yet.",
        "hi": "हमने {tried} को डिलीवरी की कोशिश की, पर नहीं हो पाई: {reason}। नई डिलीवरी अभी बुक नहीं है।",
        "hinglish": "Humne {tried} ko delivery ki koshish ki, par nahi ho payi: {reason}. Nayi delivery abhi book nahi hai.",
        "ta": "{tried} அன்று டெலிவரி செய்ய முயன்றோம், முடியவில்லை: {reason}. புதிய டெலிவரி இன்னும் பதிவாகவில்லை.",
    },
    "fact_possible_days": {
        "en": "We can deliver on: {days}. Morning, afternoon or evening.",
        "hi": "हम इन दिनों डिलीवरी कर सकते हैं: {days}। सुबह, दोपहर या शाम।",
        "hinglish": "Hum in dino delivery kar sakte hain: {days}. Subah, dopahar ya shaam.",
        "ta": "இந்த நாட்களில் டெலிவரி செய்ய முடியும்: {days}. காலை, மதியம் அல்லது மாலை.",
    },
    "fact_how_to_pay": {
        "en": "You can pay in cash when the parcel comes, or online with a link that we send you here.",
        "hi": "आप पार्सल आने पर नकद दे सकते हैं, या हमारे यहाँ भेजे लिंक से ऑनलाइन भुगतान कर सकते हैं।",
        "hinglish": "Aap parcel aane par cash de sakte hain, ya hamare yahan bheje link se online payment kar sakte hain.",
        "ta": "பார்சல் வரும்போது பணமாகக் கொடுக்கலாம், அல்லது இங்கே நாங்கள் அனுப்பும் இணைப்பில் ஆன்லைனில் செலுத்தலாம்.",
    },
    "fact_how_to_return": {
        "en": "If you do not want the parcel, tell us and we will ask you once to confirm. It then goes back to the seller, and this cannot be undone.",
        "hi": "अगर आपको पार्सल नहीं चाहिए, तो बताएँ, हम एक बार पुष्टि माँगेंगे। फिर वह विक्रेता को लौट जाता है, और यह बदला नहीं जा सकता।",
        "hinglish": "Agar aapko parcel nahi chahiye, toh batayein, hum ek baar confirm karenge. Phir woh seller ko wapas jata hai, aur yeh badla nahi ja sakta.",
        "ta": "பார்சல் வேண்டாம் என்றால் சொல்லுங்கள், ஒருமுறை உறுதி கேட்போம். பிறகு அது விற்பனையாளருக்குத் திரும்பும், அதை மாற்ற முடியாது.",
    },
    "fact_who_are_you": {
        "en": "This is Dellivery's automatic assistant, writing about your {brand} order. You can also ask for a person.",
        "hi": "यह Dellivery का ऑटोमैटिक असिस्टेंट है, आपके {brand} ऑर्डर के बारे में। आप किसी व्यक्ति से भी बात कर सकते हैं।",
        "hinglish": "Yeh Dellivery ka automatic assistant hai, aapke {brand} order ke baare mein. Aap kisi insaan se bhi baat kar sakte hain.",
        "ta": "இது Dellivery இன் தானியங்கி உதவியாளர், உங்கள் {brand} ஆர்டர் பற்றி. நீங்கள் ஒருவரிடமும் பேசலாம்.",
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

# How a chat starts, by the tone of the brand.
HELLO: dict[str, dict[str, str]] = {
    "standard": {
        "en": "Hello from Dellivery.",
        "hi": "नमस्ते, Dellivery से।",
        "hinglish": "Namaste, Dellivery se.",
        "ta": "வணக்கம், Dellivery இலிருந்து.",
    },
    "friendly": {
        "en": "Hi there, it's Dellivery!",
        "hi": "नमस्ते! हम Dellivery से हैं।",
        "hinglish": "Hi! Hum Dellivery se hain.",
        "ta": "ஹாய்! நாங்கள் Dellivery.",
    },
    "formal": {
        "en": "Dear customer, this is Dellivery.",
        "hi": "आदरणीय ग्राहक, यह संदेश Dellivery की ओर से है।",
        "hinglish": "Dear customer, yeh message Dellivery ki taraf se hai.",
        "ta": "மதிப்பிற்குரிய வாடிக்கையாளரே, இது Dellivery இலிருந்து வரும் செய்தி.",
    },
}

LANGUAGE_NAMES: dict[str, dict[str, str]] = {
    "en": {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "ta": "Tamil"},
    "hi": {"en": "अंग्रेज़ी", "hi": "हिंदी", "hinglish": "हिंग्लिश", "ta": "तमिल"},
    "hinglish": {"en": "English", "hi": "Hindi", "hinglish": "Hinglish", "ta": "Tamil"},
    "ta": {"en": "ஆங்கிலம்", "hi": "இந்தி", "hinglish": "ஹிங்கிலிஷ்", "ta": "தமிழ்"},
}

# Sentences that mention an action, and what we say when the brand does not allow it.
WITHOUT = {
    "opening_no_cash": ("pay_online", "opening"),
    "opening_address": ("correct_address", "opening"),
    "opening_refused": ("return_to_origin", "opening"),
    "fact_how_to_pay": ("pay_online", "fact_pay_cash"),
    "fact_how_to_return": ("return_to_origin", "dont_know"),
    "no_promise": ("return_to_origin", "no_promise_short"),
}

# Why the last attempt failed, as the courier reported it.
REASONS: dict[str, dict[str, str]] = {
    "CUSTOMER_NOT_REACHABLE": {
        "en": "the courier could not reach you",
        "hi": "कूरियर का आपसे संपर्क नहीं हो पाया",
        "hinglish": "courier ka aapse contact nahi ho paya",
        "ta": "கூரியரால் உங்களைத் தொடர்புகொள்ள முடியவில்லை",
    },
    "ADDRESS_ISSUE": {
        "en": "there was a problem with the address",
        "hi": "पते में कोई समस्या थी",
        "hinglish": "address mein koi problem thi",
        "ta": "முகவரியில் ஒரு சிக்கல் இருந்தது",
    },
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "the courier noted that you asked for a later day",
        "hi": "कूरियर ने लिखा कि आपने बाद का दिन माँगा था",
        "hinglish": "courier ne likha ki aapne baad ka din maanga tha",
        "ta": "நீங்கள் வேறு நாள் கேட்டதாகக் கூரியர் குறிப்பிட்டுள்ளார்",
    },
    "CUSTOMER_REFUSED": {
        "en": "the courier noted that the parcel was not accepted",
        "hi": "कूरियर ने लिखा कि पार्सल नहीं लिया गया",
        "hinglish": "courier ne likha ki parcel nahi liya gaya",
        "ta": "பார்சல் பெறப்படவில்லை என்று கூரியர் குறிப்பிட்டுள்ளார்",
    },
    "COD_NOT_READY": {
        "en": "the courier noted that the cash was not ready",
        "hi": "कूरियर ने लिखा कि नकद तैयार नहीं था",
        "hinglish": "courier ne likha ki cash ready nahi tha",
        "ta": "பணம் தயாராக இல்லை என்று கூரியர் குறிப்பிட்டுள்ளார்",
    },
    "other": {
        "en": "the courier gave no clear reason",
        "hi": "कूरियर ने साफ़ कारण नहीं बताया",
        "hinglish": "courier ne saaf reason nahi bataya",
        "ta": "கூரியர் தெளிவான காரணம் சொல்லவில்லை",
    },
}

LABELS: dict[str, dict[str, str]] = {
    "reschedule": {"en": "New delivery time", "hi": "नया डिलीवरी समय", "hinglish": "Naya delivery time", "ta": "புதிய டெலிவரி நேரம்"},
    "correct_address": {"en": "Correct my address", "hi": "पता ठीक करें", "hinglish": "Address theek karein", "ta": "முகவரியைத் திருத்து"},
    "pay_online": {"en": "Pay online", "hi": "ऑनलाइन भुगतान", "hinglish": "Online payment", "ta": "ஆன்லைனில் செலுத்து"},
    "no_longer_wants": {"en": "I don't want it", "hi": "मुझे नहीं चाहिए", "hinglish": "Mujhe nahi chahiye", "ta": "எனக்கு வேண்டாம்"},
    "did_not_order": {"en": "I didn't order this", "hi": "मैंने ऑर्डर नहीं किया", "hinglish": "Maine order nahi kiya", "ta": "நான் ஆர்டர் செய்யவில்லை"},
    "human": {"en": "Talk to a person", "hi": "किसी व्यक्ति से बात करें", "hinglish": "Kisi insaan se baat karein", "ta": "ஒருவரிடம் பேச வேண்டும்"},
    "something_else": {"en": "Something else", "hi": "कुछ और", "hinglish": "Kuch aur", "ta": "வேறு ஏதாவது"},
    "skip": {"en": "Skip", "hi": "छोड़ें", "hinglish": "Skip karein", "ta": "தவிர்"},
    "keep_address": {"en": "Keep my current address", "hi": "मौजूदा पता ही रखें", "hinglish": "Current address hi rakhein", "ta": "தற்போதைய முகவரியே போதும்"},
    "yes": {"en": "Yes", "hi": "हाँ", "hinglish": "Haan", "ta": "ஆம்"},
    "no": {"en": "No", "hi": "नहीं", "hinglish": "Nahi", "ta": "இல்லை"},
    "send": {"en": "Send", "hi": "भेजें", "hinglish": "Bhejein", "ta": "அனுப்பு"},
    "speak": {"en": "Speak", "hi": "बोलें", "hinglish": "Bolein", "ta": "பேசுங்கள்"},
    "stop": {"en": "Stop recording", "hi": "रिकॉर्डिंग रोकें", "hinglish": "Recording rokein", "ta": "பதிவை நிறுத்து"},
    "listen": {"en": "Listen", "hi": "सुनें", "hinglish": "Sunein", "ta": "கேளுங்கள்"},
    "cancel": {"en": "Cancel", "hi": "रद्द करें", "hinglish": "Cancel", "ta": "ரத்து செய்"},
    "start": {"en": "Start recording", "hi": "रिकॉर्डिंग शुरू करें", "hinglish": "Recording shuru karein", "ta": "பதிவைத் தொடங்கு"},
    "voice_note": {
        "en": "Your recording is sent to Sarvam AI to turn it into text. Please do not say your address or phone number.",
        "hi": "आपकी रिकॉर्डिंग को लिखित संदेश में बदलने के लिए Sarvam AI को भेजा जाता है। कृपया अपना पता या फ़ोन नंबर न बोलें।",
        "hinglish": "Aapki recording ko text mein badalne ke liye Sarvam AI ko bheja jata hai. Please apna address ya phone number na bolein.",
        "ta": "உங்கள் பதிவை எழுத்தாக மாற்ற Sarvam AI க்கு அனுப்புகிறோம். உங்கள் முகவரி அல்லது தொலைபேசி எண்ணைச் சொல்ல வேண்டாம்.",
    },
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


# Each opening starts with why the attempt failed. None asks for the address itself: the form does that,
# where the microphone is off. None can be answered with yes or no, because a bare yes means nothing yet.
OPENINGS = {
    "ADDRESS_ISSUE": "opening_address",
    "COD_NOT_READY": "opening_no_cash",
    "CUSTOMER_NOT_REACHABLE": "opening_not_reached",
    "CUSTOMER_REFUSED": "opening_refused",
    "FUTURE_DELIVERY_REQUESTED": "opening_later_day",
}


def for_brand(key: str, rules: Brand) -> str:
    """The sentence to use instead, when this one does not fit the settings of the brand."""
    if key == "ask_again" and rules.restricted:
        return "ask_again_short"  # the usual one lists every action
    if key == "languages" and len(rules.languages) < len(LANGUAGES):
        return "languages_some"
    if key == "reminder" and rules.tone != "standard":
        return f"reminder_{rules.tone}"
    action, instead = WITHOUT.get(key, (None, key))
    return key if action is None or action in rules.actions else instead


def brand_words(rules: Brand, language: str) -> dict[str, str]:
    """What the sentences above need to know about the brand."""
    names = LANGUAGE_NAMES[language]
    return {
        "hello": HELLO[rules.tone][language],
        "languages": ", ".join(names[code] for code in rules.languages),
    }


def opening(code: str, payment_mode: str) -> str:
    """The name of the first message. An unknown reason gets the general one."""
    if code == "COD_NOT_READY" and payment_mode != "COD":
        return "opening"
    return OPENINGS.get(code, "opening")


def reason(code: str, language: str) -> str:
    return REASONS.get(code, REASONS["other"])[language]


def label(key: str, language: str) -> str:
    return LABELS[key][language]


def day_name(day: date, language: str) -> str:
    return f"{DAYS[language][day.weekday()]}, {day.day} {MONTHS[language][day.month - 1]}"


def when(day: date, slot: str, language: str) -> str:
    return f"{day_name(day, language)}, {label(slot, language)}"
