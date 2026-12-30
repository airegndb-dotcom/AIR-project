"""The words and patterns that details.py looks for in the text of a deed, in English and Tamil."""

import re

# A slow pattern would keep everybody else waiting for their document. Two rules keep the
# time in step with the length of the text: long gaps are shortened first, and a number or
# a name starts at one place and has a longest length. HostileFileTests tries this.
GAP = re.compile(r"\s{9,}")

# Tamil: readers mix up the short and long "e" and "o" signs, so both are treated as the
# short one when looking for words. That keeps every position the same. Every pattern below
# with Tamil words in it is for such a text, so it has only the short signs.
SHORT = str.maketrans("ேோ", "ெொ")

# Scans can lose the spaces between words, so spaces are optional here.
NATURES = [
    (r"(?:memorandum\s*of\s*)?deposit\s*of\s*title\s*deeds?", "Deposit Of Title Deeds"),
    (r"(?:deed\s*of\s*(?:absolute\s*)?sale|(?:absolute\s*)?sale\s*deed)", "Sale"),
    (r"(?:gift\s*deed|deed\s*of\s*gift)", "Gift"),
    (r"(?:settlement\s*deed|deed\s*of\s*settlement)", "Settlement"),
    (r"(?:(?:simple\s*)?mortgage\s*deed|deed\s*of\s*(?:simple\s*)?mortgage)", "Mortgage"),
    (r"(?:release\s*deed|deed\s*of\s*release)", "Release"),
    (r"(?:partition\s*deed|deed\s*of\s*partition)", "Partition"),
    (r"(?:exchange\s*deed|deed\s*of\s*exchange)", "Exchange"),
    (r"power\s*of\s*attorney", "Power of Attorney"),
    (r"(?:lease\s*deed|deed\s*of\s*lease|lease\s*agreement)", "Lease"),
    (r"(?:mortgage\s*)?receipt", "Receipt"),
]
# A deed about another deed names that one too, so these are looked for first.
ABOUT_A_DEED = [
    (r"cancell?ation|revocation", "Cancellation"),
    (r"rectification|correction", "Rectification"),
    (r"agreement\s*(?:for|of|to)\s*(?:sale|sell)|sale\s*agreement", "Agreement for Sale"),
]
TA_ABOUT_A_DEED = [
    (r"ரத்து", "Cancellation"),
    (r"திருத்த", "Rectification"),
    (r"(?:கிரய|விற்பனை).{0,12}(?:ஒப்பந்த|உடன்படிக்கை)", "Agreement for Sale"),
    (r"செட்டில்மெ[ன்ண]+ட்", "Settlement"),  # its full name begins like a gift
]
TA_NATURES = [
    (r"கிரய|விற்பனை", "Sale"),
    (r"தான(?:ப்|ம்|\s)", "Gift"),
    (r"ஏற்பாட்டு", "Settlement"),
    (r"அடமான", "Mortgage"),
    (r"விடுதலை", "Release"),
    (r"பாகப்?\s*பிரிவினை", "Partition"),
    (r"பரிவர்த்தனை", "Exchange"),
    (r"அதிகார", "Power of Attorney"),
    (r"குத்தகை", "Lease"),
    (r"ரசீது", "Receipt"),
]

NO = r"(?:\s*(?:nos?|numbers?)\b\.?)"
TA_NO = r"\s*(?:எண்கள்|எண்|நெ|நம்பர்)\s*\.?"
SMALL_UNIT = (
    r"(?:sq\.?\s*(?:ft|feet|yards?|yds?|mts?|m|met(?:re|er)s?)\b\.?|sft\b"
    r"|square\s+(?:feet|yards?|met(?:re|er)s?)|cents?\b|grounds?\b|ares\b"
    r"|சதுர\s*(?:அடி|மீட்டர்)|செ?ன்ட்|செண்ட்|கிரவுண்டு?)"
)
HECTARE = r"(?:hectares?\b|hect?\b\.?|ha\b|ஹெக்டெர்)"
UNIT = rf"(?:{SMALL_UNIT}|acres?\b|{HECTARE}|ஏக்கர்)"
# Not from the middle of a longer number, which would be another figure.
FIGURE = (
    r"(?<![\d/])(?<!\d[,.\-])"
    r"(?:\d{1,3}\s\d/\d|\d/\d|\d[\d,]{0,15}(?:\.\d+)?(?:\s?[½¼¾])?)"
)
# "0-12-50" is hectares, ares and square metres.
HECTARES = r"\d{1,4}[-.:]\d{1,2}[-.:]\d{1,2}(?:\.\d{1,3})?"
AREA = (  # "2 grounds and 1200 sq.ft" is one extent
    rf"(?:(?<![\d/])(?<!\d[,.\-]){HECTARES}\s*{HECTARE}|\b{HECTARE}\s*{HECTARES}\b"
    rf"|{FIGURE}\s*{UNIT}(?:(?<!ft)(?<!ft\.)(?<!feet)(?<!அடி)"
    rf"\s*(?:,|&|\band\b|மற்றும்)?\s*{FIGURE}\s*{SMALL_UNIT}){{0,2}})"
)
NOT_AN_AREA = rf"(?!\.\d)(?!,\d{{3}}\s*{UNIT})(?!\s*{UNIT})"
PART = (  # one survey number with a subdivision, as in "45/2A" or "45/2 A1"
    r"\d+\s?/\s?[^\W_]+(?:-[A-Z]\w?\b)?(?:\s[A-Z]\d{1,2}\b)?(?![\d/])" + NOT_AN_AREA
)
ONE = rf"(?:{PART}|\d+\b(?!/)" + NOT_AN_AREA + ")"
# After a comma, a number alone can be a door number: "Survey No. 45, 12, Main Road".
SURVEYS = (
    rf"{ONE}(?:\s*(?:&|\band\b|\bto\b|மற்றும்|முதல்|[-–])\s*{ONE}|\s*,\s*{PART}"
    rf"|\s*,\s*{ONE}(?=(?:\s*,\s*\d{{1,5}}){{0,20}}\s*(?:&|and\b|மற்றும்)\s*\d))*"
)
ROAD = r"(?:Street|Road|Salai|Avenue|Lane|STREET|ROAD|SALAI|AVENUE|LANE)"
AREA_NAME = r"(?:Nagar|Colony|Layout|Enclave|NAGAR|COLONY|LAYOUT|ENCLAVE)"
# Words before a name that are not part of it, which matters in a text in capitals.
BEFORE_A_NAME = set(
    "a all and approved at bearing being building by called cmda common corner district door"
    " dtcp feet flat floor foot from ft house in known land layout named near of on plot"
    " portion private property public shop site situated taluk that the to village wide with"
    .split()
)
NOT_A_VILLAGE = {"this", "said", "same", "revenue", "registration", "guideline", "old"}
LABELS = (
    r"(?:(?:registration|revenue|guideline)\s+)?village(?:\s+name)?|street(?:\s+name)?"
    r"|nature(?:\s+of\s+(?:the\s+)?document)?|extent|built[- ]?up(?:\s+area)?|floor"
    r"|status|date|(?:apartment|building|project)(?:\s+name)?|taluk|district"
    r"|tp\s*no\.?|remarks?|door\s*no\.?|flat\s*no\.?"
)
TA_NAME = r"[^\s,.:;\d][^,.:;\n\d]{0,40}?"

# ---- Where the property starts and ends ----

HEADING = re.compile(
    r"(?:the|first|second|third|property|correct(?:ed)?|item)*schedule(?:of|the|property"
    r"|properties|premises|land|details|description|described|mentioned|referred|to|above"
    r"|hereunder|hereby|sold|mortgaged|leased|settled|correct(?:ed)?|no|item|first|second|third)*"
    r"|(?:the|short)*(?:description|details|particulars)of(?:the)?(?:scheduled?)?"
    r"(?:property|properties|premises|land)|property(?:details|description|particulars)"
    r"|(?=.*(?:விவர|விபர|ஷெட்யூல்|அட்டவணை|தபசில்))"
    r"(?:சொத்து|சொத்தின்|சொத்துக்களின்|மனையின்|மனை|இடத்தின்|நிலத்தின்|விவரம்|விவரங்கள்"
    r"|விபரம்|விபரங்கள்|ஷெட்யூல்|அட்டவணை|தபசில்)+"
)
END = re.compile(
    r"(?i)\W*(?:in\s*witness|witness(?:es)?\b|executants?\b|signature|signed\b|annexure"
    r"|schedule\s*of\s*(?:pay|rent|fix|inst)|சாட்சி|இப்படிக்கு)"
)
SIDE = r"(?:north|south|east|west)(?:ern)?"
TA_SIDE = r"(?:வடக்|தெற்|கிழக்|மெற்)"
# Where something else begins than this property: a neighbour or somebody's home.
NOT_THIS = re.compile(
    rf"(?im)\bbounded\b|\bfour\s+boundaries\b|^[^\w\n]{{0,9}}(?:boundaries\b|{SIDE}[ ]{{2}})"
    rf"|\b(?:on|by)\s+the\s+{SIDE}\b(?!\s+(?:\d|to\b))"
    rf"|\b{SIDE}\s*(?:side|boundary)?\s*(?:by\b|of\b|:|\t|[-–](?!\s*(?:\d{{3}}|{SIDE})))"
    r"|\bresid(?:ing|ent|es)\b|எல்லை(?!யம்)|கெல்லை|நாற்புற"
    rf"|{TA_SIDE}(?:கு[ ]*[:\-–\t]|கில்|கெ\s)|(?:வட|தென்|கீழ்|மெல்)\s?புற"
    rf"|[^,.;:\n]{{0,60}}க்கு(?:ம்)?\s+{TA_SIDE}கு"
)
# And where it can go on with this property.
AGAIN = re.compile(
    r"(?im)\n[ \t]*\n|(?:(?<=[^\W\d]{4})|(?<=\d))\.[ \t]*\n|(?:[,.;]\s*|\n[ \t]*)(?:and\s+)?(?:(?:ad)?-?\s?measuring|situate|in\s+all"
    r"|total|extent|with\s|together|containing|having|lying|within|comprise|bearing"
    r"|the\s+(?:property|land|above)|all\s+that|விஸ்தீ|பரப்ப|மொத்த|ஆக\s|இதில்)"
    rf"|\n[ \t]*(?:(?:{LABELS})[ ]*[:\t]|(?:t\.?\s?s\.?|survey|s\.?)\s*no\.?[ ]*[:\t])"
)
PERSON = re.compile(
    r"(?im)\b(?:Mr|Mrs|Ms|Miss|Thiru|Tmt|Selvi)\b|\bM/s|\bresid(?:ing|ent|es)|\baged\b"
    r"|\b(?:son|wife|daughter|husband)\s+of\b|\b[SWDCH]/o\b|\boffice\s+at\b"
    r"|^[^\w\n]{0,9}(?:\d{1,2}[^\w\n]{1,9})?(?:seller|buyer|vendor|purchaser|lessor|lessee|owner|tenant"
    r"|settlor|settlee|donor|donee|mortgagor|mortgagee|borrower|principal|agent)s?\s*[:\-–]"
    r"|வசிக்கு|மகன்|மகள்|மனைவி|[தக]/பெ"
)
PROPERTY = re.compile(
    rf"(?i)\bsurvey|\bS\.?\s*F?\.?{NO}|\bpatta\b|\bextent\b|சர்வெ|அளவை|\bபுல\b|{AREA}"
)
