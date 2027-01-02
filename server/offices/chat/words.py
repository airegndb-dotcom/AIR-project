"""Every word of the panel, in English and Tamil. A test looks for missing ones.

{n} is a number. Names of buttons in a text are those of the same language.
"""

PANEL = {
    "title": ("Assistant", "உதவியாளர்"),
    "about": (
        "Ask how to use this application, or about its rules and building rates.",
        "இந்த மென்பொருளைப் பயன்படுத்தும் முறை, விதிகள், கட்டிட மதிப்பு விகிதங்கள் பற்றிக் கேளுங்கள்.",
    ),
    "privacy": (
        "Do not type names, addresses or numbers of people. Questions go to an AI service "
        "outside the office. Answers can be wrong, so check the source.",
        "பொதுமக்களின் பெயர், முகவரி, எண்களை எழுத வேண்டாம். கேள்விகள் அலுவலகத்துக்கு வெளியே "
        "உள்ள AI சேவைக்குச் செல்கின்றன. பதில் தவறாக இருக்கலாம்; ஆதாரத்தைப் பார்த்துச் சரிபார்க்கவும்.",
    ),
    "label": ("Your question", "உங்கள் கேள்வி"),
    "hint": (
        "Enter sends, Shift+Enter starts a new line",
        "Enter: அனுப்பும். Shift+Enter: அடுத்த வரி",
    ),
    "send": ("Send", "அனுப்பு"),
    "stop": ("Stop", "நிறுத்து"),
    "again": ("Try again", "மீண்டும் முயற்சி"),
    "copy": ("Copy", "நகலெடு"),
    "copied": ("Copied", "நகலெடுக்கப்பட்டது"),
    "not_copied": ("Could not copy", "நகலெடுக்க முடியவில்லை"),
    "new": ("New chat", "புதிய உரையாடல்"),
    "chats": ("Earlier chats", "முந்தைய உரையாடல்கள்"),
    "no_chats": ("No earlier chats.", "முந்தைய உரையாடல்கள் இல்லை."),
    "kept": (
        "Only you can see your chats. Each is deleted 30 days after it was started.",
        "உங்கள் உரையாடல்களை நீங்கள் மட்டுமே பார்க்க முடியும். தொடங்கிய 30 நாட்களில் அவை நீக்கப்படும்.",
    ),
    "back": ("Back", "திரும்பு"),
    "delete": ("Delete", "நீக்கு"),
    "sure": ("Delete this chat?", "இந்த உரையாடலை நீக்கவா?"),
    "keep": ("Keep", "வேண்டாம்"),
    "deleted": ("The chat was deleted.", "உரையாடல் நீக்கப்பட்டது."),
    "close": ("Close", "மூடு"),
    "you": ("You asked", "உங்கள் கேள்வி"),
    "answer": ("Answer", "பதில்"),
    "sources": ("Source", "ஆதாரம்"),
    "new_tab": ("opens in a new tab", "புதிய பக்கத்தில் திறக்கும்"),
    "no_source": (
        "This answer names no source. Check it before you rely on it.",
        "இந்தப் பதிலுக்கு ஆதாரம் குறிப்பிடப்படவில்லை. பயன்படுத்தும் முன் சரிபார்க்கவும்.",
    ),
    "thinking": ("Preparing the answer…", "பதில் தயாராகிறது…"),
    "searching": ("Searching the guides…", "வழிகாட்டியில் தேடுகிறது…"),
    "was_stopped": (
        "Stopped. The answer is not complete.",
        "நிறுத்தப்பட்டது. பதில் முழுமையாக இல்லை.",
    ),
    "was_cut_off": (
        "The answer became too long and was cut off. Ask for a smaller part.",
        "பதில் நீளமானதால் பாதியில் நின்றுவிட்டது. கேள்வியைச் சுருக்கிக் கேளுங்கள்.",
    ),
    "near_day": ("Questions left today: {n}", "இன்று மீதமுள்ள கேள்விகள்: {n}"),
    "near_month": (
        "Your office has used most of this month's limit.",
        "இந்த மாத வரம்பில் பெரும்பகுதியை உங்கள் அலுவலகம் பயன்படுத்திவிட்டது.",
    ),
    "not_saved": (
        "The sheet is not saved. Close this panel and read the red message.",
        "Sheet சேமிக்கப்படவில்லை. இதை மூடிவிட்டு, சிவப்பு நிறச் செய்தியைப் பாருங்கள்.",
    ),
    "example_1": (
        "How do I approve a lease calculation?",
        "Lease calculation-ஐ approve செய்வது எப்படி?",
    ),
    "example_2": (
        "What is the stamp duty for a lease of 30 years?",
        "30 வருட குத்தகைக்கு முத்திரைத்தீர்வை எவ்வளவு?",
    ),
    "example_3": ("What does NOT SAVED mean?", "NOT SAVED என்று வந்தால் என்ன செய்வது?"),
}

# Why there is no answer, and what to do. What was typed stays in the box.
FAILED = {
    "offline": (
        "The AI service cannot be reached. Try again in a few minutes. Your other work is not affected.",
        "AI சேவையை இப்போது தொடர்புகொள்ள முடியவில்லை. சில நிமிடங்களில் மீண்டும் முயற்சிக்கவும். மற்ற வேலைகளைத் தொடரலாம்.",
    ),
    "slow": (
        "The answer took too long. Try again, or ask a shorter question.",
        "பதில் வர அதிக நேரம் ஆகிறது. மீண்டும் முயற்சிக்கவும், அல்லது சுருக்கமாகக் கேளுங்கள்.",
    ),
    "busy": (
        "The AI service is busy. Try again in a minute.",
        "AI சேவையில் இப்போது நெரிசல் உள்ளது. ஒரு நிமிடம் கழித்து மீண்டும் முயற்சிக்கவும்.",
    ),
    "many": (
        "Others are being answered now. Try again in a minute.",
        "இப்போது மற்றவர்களுக்குப் பதில் செல்கிறது. ஒரு நிமிடம் கழித்து மீண்டும் முயற்சிக்கவும்.",
    ),
    "already": (
        "Your last question is still being answered, perhaps in another tab. Wait, or stop it there.",
        "உங்கள் முந்தைய கேள்விக்கு இன்னும் பதில் வருகிறது; வேறு tab-இல் இருக்கலாம். காத்திருங்கள், அல்லது அங்கே நிறுத்துங்கள்.",
    ),
    "setup": (
        "The assistant is not set up correctly. Tell your administrator.",
        "உதவியாளர் சரியாக அமைக்கப்படவில்லை. நிர்வாகியிடம் தெரிவிக்கவும்.",
    ),
    "spent": (
        "The assistant's limit at the AI service is used up. Tell your administrator.",
        "AI சேவையில் உதவியாளருக்கான வரம்பு முடிந்துவிட்டது. நிர்வாகியிடம் தெரிவிக்கவும்.",
    ),
    "unfit": (
        "The AI service did not accept this chat. Start a new chat and ask again. If this "
        "comes again, tell your administrator.",
        "இந்த உரையாடலை AI சேவை ஏற்கவில்லை. புதிய உரையாடலைத் தொடங்கிக் கேளுங்கள். மீண்டும் "
        "இப்படி வந்தால், நிர்வாகியிடம் தெரிவிக்கவும்.",
    ),
    "too_long": (
        "This chat has become too long. Start a new chat and ask again.",
        "இந்த உரையாடல் மிக நீளமாகிவிட்டது. புதிய உரையாடலைத் தொடங்கிக் கேளுங்கள்.",
    ),
    "broken": (
        "The answer did not arrive completely. Try again.",
        "பதில் முழுமையாக வரவில்லை. மீண்டும் முயற்சிக்கவும்.",
    ),
    "refused": (
        "The AI service did not answer this question. Ask it in other words, or ask your officer.",
        "இந்தக் கேள்விக்கு AI சேவை பதில் தரவில்லை. வேறு விதமாகக் கேளுங்கள், அல்லது அலுவலரிடம் கேளுங்கள்.",
    ),
    "cut_off": (
        "The answer became too long. Ask for a smaller part.",
        "பதில் மிக நீளமாகிவிட்டது. கேள்வியைச் சுருக்கிக் கேளுங்கள்.",
    ),
    "stopped": ("Stopped before an answer came.", "பதில் வரும் முன் நிறுத்தப்பட்டது."),
    "day": (
        "You have reached today's limit of questions. You can ask again tomorrow. Until then, use the guide.",
        "இன்றைய கேள்வி வரம்பு முடிந்தது. நாளை மீண்டும் கேட்கலாம். அதுவரை வழிகாட்டியைப் பாருங்கள்.",
    ),
    "month": (
        "Your office has reached this month's limit. Tell your administrator, or use the guide.",
        "உங்கள் அலுவலகத்தின் இந்த மாத வரம்பு முடிந்தது. நிர்வாகியிடம் தெரிவிக்கவும், அல்லது வழிகாட்டியைப் பாருங்கள்.",
    ),
    "off": (
        "The assistant was switched off for your office. Ask your administrator.",
        "உங்கள் அலுவலகத்துக்கு உதவியாளர் நிறுத்தப்பட்டுள்ளது. நிர்வாகியிடம் கேளுங்கள்.",
    ),
    "lost": (
        "This chat was changed or deleted in another tab. Start a new chat.",
        "இந்த உரையாடல் வேறு tab-இல் மாற்றப்பட்டது அல்லது நீக்கப்பட்டது. புதிய உரையாடலைத் தொடங்குங்கள்.",
    ),
    "wrong": (
        "Type a question of up to 2000 letters.",
        "2000 எழுத்துகளுக்குள் கேள்வியை எழுதுங்கள்.",
    ),
    # The page finds these out itself.
    "no_connection": (
        "There is no connection to the server. Check it, then try again.",
        "சர்வருடன் இணைப்பு இல்லை. இணைப்பைச் சரிபார்த்து, மீண்டும் முயற்சிக்கவும்.",
    ),
    "signed_out": (
        "You were signed out. Sign in again in another tab, then try again.",
        "நீங்கள் வெளியேற்றப்பட்டுள்ளீர்கள். வேறு tab-இல் மீண்டும் உள்நுழைந்து, பிறகு முயற்சிக்கவும்.",
    ),
    "other_person": (
        "Someone else has signed in on this browser. Sign in again with your own login.",
        "இந்த browser-இல் வேறொருவர் உள்நுழைந்துள்ளார். உங்கள் பெயரில் மீண்டும் உள்நுழையவும்.",
    ),
    "restored": (
        "The data was restored from a backup. Save your work, then open this page again.",
        "தரவு backup-இலிருந்து மீட்டெடுக்கப்பட்டது. உங்கள் வேலையைச் சேமித்து, பக்கத்தை மீண்டும் திறக்கவும்.",
    ),
}


def for_page():
    """{"en": {…}, "ta": {…}}, a failure under fail_ and its code."""
    every = PANEL | {f"fail_{code}": words for code, words in FAILED.items()}
    return {
        language: {name: words[at] for name, words in every.items()}
        for at, language in enumerate(("en", "ta"))
    }
