// Ready-made answers for staff, in the customer's language. They fill the text box, so staff can still
// change them before sending. None may promise a refund, a discount or free delivery.

export const REPLIES: { name: string; text: Record<string, string> }[] = [
  {
    name: "Greeting",
    text: {
      en: "Hello, this is the Dellivery team. We are here to help with your order.",
      hi: "नमस्ते, हम Dellivery टीम से हैं। हम आपके ऑर्डर में मदद के लिए यहाँ हैं।",
      hinglish: "Namaste, hum Dellivery team se hain. Hum aapke order mein madad ke liye yahan hain.",
      ta: "வணக்கம், நாங்கள் Dellivery குழு. உங்கள் ஆர்டருக்கு உதவ இங்கே இருக்கிறோம்.",
    },
  },
  {
    name: "Ask day and time",
    text: {
      en: "Which day suits you, and what time: morning, afternoon or evening? We can deliver within 3 days, but not on Sunday.",
      hi: "आपके लिए कौन सा दिन और समय ठीक रहेगा: सुबह, दोपहर या शाम? हम 3 दिन के अंदर डिलीवरी कर सकते हैं, रविवार को नहीं।",
      hinglish: "Aapke liye kaun sa din aur time theek rahega: subah, dopahar ya shaam? Hum 3 din ke andar delivery kar sakte hain, Sunday ko nahi.",
      ta: "எந்த நாள், எந்த நேரம் உங்களுக்கு வசதி: காலை, மதியம் அல்லது மாலை? 3 நாட்களுக்குள் டெலிவரி செய்யலாம், ஞாயிற்றுக்கிழமை இல்லை.",
    },
  },
  {
    name: "Ask address",
    text: {
      en: "Please send your house number and street, a landmark, and the 6-digit pincode.",
      hi: "कृपया अपना मकान नंबर और गली, पास की कोई पहचान (लैंडमार्क), और 6 अंकों का पिनकोड भेजें।",
      hinglish: "Please apna house number aur gali, ek landmark, aur 6 digit ka pincode bhejein.",
      ta: "உங்கள் வீட்டு எண் மற்றும் தெரு, அருகிலுள்ள அடையாளம், 6 இலக்க பின்கோடு ஆகியவற்றை அனுப்பவும்.",
    },
  },
  {
    name: "Checking",
    text: {
      en: "We are checking this and will reply here shortly.",
      hi: "हम इसे देख रहे हैं और थोड़ी देर में यहीं जवाब देंगे।",
      hinglish: "Hum ise check kar rahe hain aur thodi der mein yahin reply karenge.",
      ta: "இதைச் சரிபார்க்கிறோம், விரைவில் இங்கேயே பதிலளிப்போம்.",
    },
  },
  {
    name: "Cannot reduce price",
    text: {
      en: "We cannot change the price of the order. We can deliver it again or return it to the seller. Which would you like?",
      hi: "हम ऑर्डर की कीमत नहीं बदल सकते। हम इसे दोबारा पहुँचा सकते हैं या विक्रेता को लौटा सकते हैं। आप क्या चाहेंगे?",
      hinglish: "Hum order ki keemat nahi badal sakte. Hum ise dobara deliver kar sakte hain ya seller ko return kar sakte hain. Aap kya chahenge?",
      ta: "ஆர்டரின் விலையை மாற்ற முடியாது. மீண்டும் டெலிவரி செய்யலாம் அல்லது விற்பனையாளருக்குத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
  },
  {
    name: "Goodbye",
    text: {
      en: "Thank you for your time. Have a good day.",
      hi: "आपके समय के लिए धन्यवाद। आपका दिन शुभ हो।",
      hinglish: "Aapke time ke liye thank you. Aapka din achha rahe.",
      ta: "உங்கள் நேரத்திற்கு நன்றி. இனிய நாளாக அமையட்டும்.",
    },
  },
];
