"""Everyday words that say nothing about where someone lives.

When a message may hold an address, only these words reach the AI. Never add a name, or a word that
is often part of one, such as "park", "green" or "temple".
"""

import re

# Talk about an address without giving one.
ADDRESS_TALK = frozenset(
    re.findall(
        r"\S+",
        "address addresses adress addres location place landmark pincode pin code house home flat street near number no "
        "pata makan ghar jagah पता घर मकान जगह पिनकोड लैंडमार्क முகவரி முகவரிக்கு முகவரியை வீடு வீட்டு இடம் பின்கோடு",
    )
)

# Alone, these say too little to be worth asking the AI.
FILLER = frozenset(
    re.findall(
        r"\S+",
        "a an the my our your is it its this that s of to at in on and or for from with hi hello hey sir madam please "
        "hai hain ka ki ke ko se mein me mera meri mere yeh ye woh wo aur "
        "है हैं का की के को से में मेरा मेरी मेरे यह वह और என் என்னுடைய இது அது",
    )
)

COMMON = (
    ADDRESS_TALK
    | FILLER
    | frozenset(
        re.findall(
            r"\S+",
            # English
            "i you we they he she him her me us them am are was were be been do does did done don doesn didn have has had "
            "haven hasn can could cannot cant will would wont won shall should may might must not nor never yes yeah yep "
            "ok okay sure t m ll re ve d u ur r n y plz pls thx thanks thank sorry please kindly "
            "what whats which who whom whose where when why how if but so because then than there here these those all any "
            "some many much more most less few other another different new old same current currently registered saved "
            "existing previous correct wrong incorrect right real actual actually full complete own also too only just "
            "even still again back already now later soon before after until till during while once twice first second "
            "last next one two three four five six seven eight nine ten hundred both each every either instead without "
            "about by as into out over up down off between "
            "today tomorrow tmrw tonight yesterday day days date dates week weeks weekend month months year time times "
            "morning afternoon evening night noon hour hours minute minutes am pm "
            "monday tuesday wednesday thursday friday saturday sunday mon tue wed thu fri sat sun "
            "january february march april june july august september october november december jan feb mar apr jun jul aug "
            "sep sept oct nov dec "
            "deliver delivered delivery deliveries redeliver redelivery dlvr reschedule schedule scheduled plan planned "
            "book booked booking slot parcel package packet order orders ordered item items product products shipment "
            "courier agent boy driver delivery attempt attempted failed fail missed miss "
            "change changed changing update updated edit modify correction fix set put make give given gave get got "
            "getting send sent sending bring come came coming go going gone reach reached take took keep hold wait waiting "
            "want wants wanted need needs needed like prefer possible available free busy ready able "
            "tell show know knew think see check find ask asked asking say said talk speak call called calling message "
            "messages write reply help understand mean means use have having let let's look try tried stay staying live "
            "living moved move shifted shift leave left travel travelling away outside office work working "
            "pay paid paying payment money cash amount cost price rupees rs upi card online link prepaid cod qr gpay "
            "phonepe paytm refund discount cashback offer cheaper lower "
            "return returned returning cancel cancelled cancellation refuse reject exchange replace replacement "
            "status track tracking details detail information info question problem issue reason "
            "person human someone somebody anyone anybody nobody people family mother father brother sister wife husband "
            "son daughter neighbour neighbor friend guard manager team support customer "
            "good bad fine nice great best better sad happy angry annoying annoyed stupid idiot idiots useless pathetic "
            "worst nonsense fool stop spam unsubscribe wrong yes no nope maybe really very "
            "english hindi hinglish tamil language gmorning bro bhai dear mr mrs hii hiii heyy lol hmm "
            # Hindi in Roman script
            "kya kyu kyun kyon kaun kaunsa kaunsi kab kahan kidhar kaise kitna kitne kitni nahi nahin nhi nai na mat haan "
            "haa ha ji nah hum hume hamein hamara tum tumhara aap aapka aapki aapke aapko mujhe mujhko mujhse main mai "
            "hoon hun hu ho tha thi the raha rahe rahi karo karna karke kar karein kijiye kiya kare karu karunga diya dena "
            "dedo do de dijiye dunga lena lo le lunga lungi liya le jao jana jaye gaya gayi aana aao aaya aaye aa bhejo "
            "bhej bhejna bhejiye bheja bhejein batao bata bataiye batana bolo bol baat karni chahiye chahta chahti chahte "
            "chahunga sakta sakte sakti pata nahin galat sahi theek thik thk badal badalna badlo badaldo badlein naya nayi "
            "naye purana purani doosra dusra dusre dusri alag wahi isi usi abhi aaj kal parso parson subah dopahar shaam "
            "sham raat din dino hafte hafta mahine mahina agle agla agli pichle baad pehle tak se baje tareekh tarikh "
            "somvar mangalvar budhvar guruvar shukravar shanivar ravivar "
            "saman samaan cheez maal paisa paise rupaye rupye nagad mehnga sasta kam zyada bahut bohot thoda "
            "wapas wapis vapas lauta radd mana koi kisi kuch sab bas toh to bhi hi phir fir agar lekin par pe wala wali "
            "vale wale liye saath sath yahan yaha wahan waha bahar andar kaam karta karte rehta rehti rehte aadmi insaan "
            "log bhaiya didi beta mummy papa pati patni padosi bekar bekaar bakwas pagal pareshan gussa samajh samjha "
            "mila milega milegi mil hoga hogi hua hui dobara firse pahunch pahuncha order kiya kitna dena band shukriya "
            "dhanyavad namaste maaf "
            # Hindi
            "क्या क्यों कौन कौनसा कब कहाँ कहां कैसे कितना कितने नहीं नही मत हाँ हां जी हम हमें आप आपका आपकी आपके आपको "
            "मुझे मुझसे मैं हूँ हूं हो था थी थे रहा रहे रही करो करना करके कर करें कीजिए कीजिये किया करूँ दिया देना दो दे "
            "दीजिए लेना लो ले लूँगा लिया जाओ जाना जाए गया गई आना आओ आए आइए भेजो भेजना भेजिए भेजें भेज बताओ बताइए बता "
            "बोलो बात चाहिए चाहता चाहती चाहते सकता सकते सकती गलत ग़लत सही ठीक बदल बदलना बदलें बदलो नया नई नए पुराना दूसरा "
            "दूसरे दूसरी अलग वही अभी आज कल परसों सुबह दोपहर शाम रात दिन हफ्ते हफ़्ते महीने अगले अगला बाद पहले तक बजे तारीख "
            "तारीख़ सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार सामान पार्सल ऑर्डर डिलीवरी पैसे पैसा रुपये भुगतान नकद "
            "ऑनलाइन वापस लौटा रद्द मना कोई किसी कुछ सब बस तो भी ही फिर अगर लेकिन पर पे वाला वाली लिए यहाँ यहां वहाँ बाहर काम "
            "ऑफिस रहता रहती रहते व्यक्ति आदमी मिला मिलेगा होगा हुआ दोबारा कृपया धन्यवाद नमस्ते माफ मेरे जगह लिंक "
            # Tamil
            "என்ன ஏன் யார் எப்போ எப்போது எங்கே எங்க எப்படி எவ்வளவு எந்த இல்லை இல்ல ஆமா ஆம் சரி வேண்டாம் வேண்டும் வேணும் "
            "நான் நாங்கள் நீங்கள் உங்கள் எனக்கு எங்களுக்கு உங்களுக்கு என்னோட மாற்ற மாத்த மாற்றவும் மாற்றுங்கள் மாற்றி புதிய புது "
            "பழைய வேறு வேற தவறு தவறான தப்பு சரியான இப்போது இப்போ இன்று இன்னைக்கு நாளை நாளைக்கு நாளைக்கே மறுநாள் நேற்று காலை "
            "காலையில் மதியம் மாலை மாலையில் இரவு நாள் தேதி நேரம் வாரம் மாதம் அடுத்த பிறகு அப்புறம் முன் திங்கள் செவ்வாய் புதன் வியாழன் "
            "வெள்ளி சனி ஞாயிறு டெலிவரி ஆர்டர் பார்சல் பொருள் அனுப்பு அனுப்புங்கள் அனுப்புங்க கொண்டு வாருங்கள் வாங்க வரவும் வர "
            "கொடுங்கள் கொடுங்க சொல்லுங்கள் சொல்லுங்க பணம் பணத்தை ரூபாய் கட்ட செலுத்த ஆன்லைன் ஆன்லைனில் லிங்க் திருப்பி ரத்து "
            "செய்ய செய்யுங்கள் செய்யவும் முடியுமா முடியும் முடியாது இருக்கிறேன் இருக்கேன் இருக்கு இருந்தேன் இல்லாமல் ஒரு யாரும் "
            "யாரிடமாவது பேச உதவி நன்றி வணக்கம் மன்னிக்கவும் தான் தானே தெரியும் தெரியாது "
            # Tamil in Roman script
            "enna yen yaaru eppo enga eppadi evlo endha illa illai aama aamaa sari vendam venum venam naan neenga unga "
            "enakku ungalukku maathanum maathunga mathanum puthu pudhu pazhaya vera thappu ippo innaiku innikku naalai "
            "naalaiku naalaikku kaalai kaalaila madhyanam maalai sayangalam neram thethi vaaram maasam adutha apram "
            "anuppunga anuppu kondu vaanga varanum kudunga sollunga panam rubai thiruppi mudiyuma mudiyum mudiyathu "
            "irukken iruku pesanum udhavi nandri vanakkam mannikkavum mugavari veetu enoda ennoda",
        )
    )
)
