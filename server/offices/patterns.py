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
    (r"(?:memorandum\s*(?:of|recording)\s*)?deposit\s*of\s*title\s*deeds?", "Deposit Of Title Deeds"),
    (r"(?:deed\s*of\s*(?:absolute\s*)?sale|(?:absolute\s*)?sale\s*deed)"
    r"(?:\s*of\s*(?:(?:an?|vacant)\s*)?(?:land|site|house|flat|plot|apartment))?", "Sale"),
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
    (r"(?:கிரை?ய|விற்பனை).{0,12}(?:ஒப்பந்த|உடன்படிக்கை)", "Agreement for Sale"),
    (r"செட்டில்மெ[ன்ண]+ட்", "Settlement"),  # its full name begins like a gift
]
TA_NATURES = [
    (r"கிரை?ய|விற்பனை", "Sale"),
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

NO = r"(?:\s*(?:n[o0]s?|numbers?)\b\.?)"  # a scan can have a zero in it
TA_NO = r"\s*(?:எண்கள்|எண்|நெ|நம்பர்)\s*\.?"
# A Tamil unit can end in "-um" (and) or "-il" (in): "2 ஏக்கரும் 5 சென்டும்", "50 சென்டில்".
TA_END = r"(?:்|ு?ம்|ு|ில்)"
ACRE = rf"(?:acres?\b|ac\b\.?|ஏக்கர{TA_END})"
CENT = rf"(?:cents?\b|cts?\b\.?|[சஸ]ெ?[னண]்(?:ட்)?ட{TA_END})"
ARE = r"(?:ares\b|ஏர்(?:ஸ்|கள்)?)"
SMALL_UNIT = (
    r"(?:sq\.?\s*(?:ft|feet|yards?|yds?|mts?|mtrs?|m|met(?:re|er)s?)\b\.?|sft\b|s\.\s?ft\b\.?"
    r"|square\s+(?:feet|yards?|met(?:re|er)s?)|grounds?\b(?!\s*floor)"
    # The old measures: 100 kuzhi are a maa, 20 maa a veli. "Ma" and "மா" have other meanings.
    r"|ku(?:zh|l)is?\b|maa\b|ma(?=\s*(?:,|&|and\b)?\s*\d[\d.,]*\s*ku(?:zh|l)i)|velis?\b"
    r"|(?:குழி|வெலி)(?:யும்|யில்)?|மா(?:வும்)?(?![\u0b80-\u0bff])(?!\s*மர)"
    r"|(?:சதுர\s*|சது\.\s*|ச\.\s?)(?:அடி(?:யும்|யில்)?|மீட்டர(?:்|ும்|ில்)|மீ(?!ட்)\.?)\.?"
    rf"|சதுரடி(?:யும்|யில்)?|க[ி்]ர(?:வு|ௌ)[ணன]்ட{TA_END}?|{CENT}|{ARE})"
)
HECTARE = r"(?:hectares?\b|hect?\b\.?|ha\b|h\.\s?a\b\.?|ஹெக்டெ?ர(?:்|ும்|ில்))"
UNIT = rf"(?:{SMALL_UNIT}|{ACRE}|{HECTARE})"
NOT_INSIDE = r"(?<![\d/])(?<!\d[,.\-])"  # a longer number, which would be another figure
FIGURE = (
    NOT_INSIDE + r"(?:\d{1,3}\s\d/\d|\d/\d|\d[\d,]{0,15}(?:\.\d+)?(?:\s?[½¼¾])?)"
)
# "0-12-50" is hectares, ares and square metres.
HECTARES = r"\d{1,4}[-.:]\d{1,2}[-.:]\d{1,2}(?:\.\d{1,3})?"
# Farm land has the unit first: "Acre 1.52 cents" is 1 acre and 52 cents.
END_OF_FIGURE = r"(?!\d|[,./]\d)"
UNIT_FIRST = (
    rf"(?<![^\W\d])(?:{ACRE}\s*[.:\-]?\s*(?:\d{{1,5}}\s*(?:and|&|,)?\s*\d{{1,2}}\s*{CENT}"
    rf"|\d{{1,5}}\s*{CENT}\s*\d{{1,2}}{END_OF_FIGURE}(?!\s*{SMALL_UNIT})"
    rf"|\d{{1,5}}(?:[.\-]\d{{1,3}})?{END_OF_FIGURE}(?:\s*{CENT})?)"
    rf"|(?:{HECTARE}\s*[.:\-]?\s*(?:{HECTARES}|\d{{1,4}}(?:\.\d{{1,3}})?)|h\.\s?{HECTARES})"
    rf"{END_OF_FIGURE}(?:\s*{ARE})?)"
)
AREA = (  # "2 grounds and 1200 sq.ft" is one extent
    rf"(?:{NOT_INSIDE}{HECTARES}\s*(?:{HECTARE}|{ARE})|{UNIT_FIRST}"
    rf"|{FIGURE}\s*{UNIT}(?:(?<!ft)(?<!ft\.)(?<!feet)(?<!அடி)(?<!ில்)"
    rf"\s*(?:,|&|and|மற்றும்)?\s*{FIGURE}\s*{SMALL_UNIT}){{0,2}})"
)
# Between an extent and the same one in another unit: "1500 sq.ft or 139.35 sq.m".
SAME = re.compile(
    r"(?i)\s*(?:[,(\[]?\s*(?:or|i\.?\s?e\.?|equal\s+to|equivalent\s+to|அதாவது|இதற்கு)[\s,=/(]"
    r"|[=/(\[])[\s(]*"
)
# "2.52 acres, in this on the south 1.26 acres": then the second is what the deed is about.
PART_SOLD = re.compile(r"(?i)\b(?:in\s+this|of\s+this|(?:out\s+)?of\s+which)\b|இதில்")
# Beside an extent, these show that only a part of it was understood.
NUMBER_WORD = (
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|half|quarter|hundred|thousand"
    r"|point|அரை|கால்|ஒரு|இரண்டு|மூன்று)"
)
MORE_BEFORE = re.compile(
    rf"(?i)(?:(?<![^\W\d]){UNIT}|\b{NUMBER_WORD})[ ]*[.:\-]?[ ]*(?:and|&|மற்றும்)?[ ]*$"
    r"|(?<![\w/])(?<!no )(?<!no\.)(?<!no\. )(?<!nos )(?<!எண் )[\dlio|][\d,lio|]{0,7}[ ]*[.\-]?[ ]*$"
)
# "1 , 350" from a scan is 1,350 and not 350.
BROKEN_NUMBER = re.compile(
    r"(?i)(?<![\w/])(?<!no )(?<!no\.)(?<!no\. )(?<!எண் )[\dlio|][\d,lio|]{0,7}[ ]*,[ ]*$"
)
MORE_AFTER = re.compile(rf"(?i)[ ]*-?[ ]*(?:{UNIT}|\d)")
NOT_AN_AREA = rf"(?!\.\d)(?!,\d{{3}}\s*{UNIT})(?!\s*{UNIT}(?!\s*[.:]?\s*\d))"
# "1/3rd undivided share" is not a survey number.
SHARE = (
    r"(?:(?:undivided|common|equal|பிரி\S*|பொது\S*)\s+){0,3}"
    r"(?:shares?\b|part\s+(?:in|of)\b|பாக|பங்[கு])"
)
FRACTION = r"\d{1,2}\s?/\s?\d{1,3}(?:st|nd|rd|th)?"
NOT_A_SHARE = rf"(?!{FRACTION}\s*(?:{SHARE}|(?:portion|right)s?\b|(?:out\s+)?of\b|in\b))"
PARTLY = r"(?:\s*(?:\(\s*(?:part|pt\.?|p|பகுதி)\s*\)|(?:part|pt)\b(?!\s+of\b)|பகுதி(?![\u0b80-\u0bff])))?"
# Tamil letters after a number are mostly an ending ("45/2ல்"). A vowel alone is a name, and
# so are the English letters B, C, D, G, F and H written in Tamil: "25/1பி", "25/1சி1".
TA_LETTER = r"(?:[அ-ஔ]|[பசடஜ]ி|எஃப்|எச்)(?![\u0b80-\u0bff])"
_NAME = rf"(?:[0-9A-Za-z]|{TA_LETTER})+"
PART = (  # one survey number with a subdivision, as in "45/2A" or "45/2 A1"
    rf"\d+(?:\s?/\s?{_NAME}){{1,3}}(?:-[A-Z]\w?\b)?(?:\s[A-Z]\d{{1,2}}\b)?(?![\d/])"
    + NOT_AN_AREA + PARTLY
)
JOIN = r"\s*(?:,\s*)?(?:&|\band\b|\bto\b|மற்றும்|முதல்|[-–])\s*"
ROAD = r"(?:Street|Road|Salai|Avenue|Lane|STREET|ROAD|SALAI|AVENUE|LANE)"
# The "2B" of "45/2A, 2B". Before the name of a road it is a door number.
SUBDIVISION = (
    rf"\d{{1,3}}(?:[A-Z]|{TA_LETTER})(?:\d{{1,2}}[A-Z]?)?(?![^\W_]|/)"
    rf"(?!\s*,?\s*(?:[^\s,]{{1,20}}\s+){{0,3}}{ROAD}\b)" + NOT_AN_AREA + PARTLY
)
# "Survey No. 45, Sub-division No. 2B" is 45/2B, also with the second on its own line.
SUB_DIVISION = rf"(?:\bsub[\s-]?div(?:ision|n)?\b\.?{NO}?|உட்பிரிவு(?:{TA_NO})?)"
APART = re.compile(
    rf"(?i)((?:survey|\bs\.?\s?f\.?|\br\.?\s?s\.?|\bs\.?|சர்வெ|புல|அளவை)(?:{NO}|{TA_NO})\s*[:\-]?\s*\d{{1,5}})"
    rf"\s*[,(]?\s*(?:and\s+)?(?:its\s+)?{SUB_DIVISION}\s*[:\-]?\s*(?=\d{{1,3}}(?:[A-Z]|{TA_LETTER})?\d{{0,2}}[A-Z]?(?![^\W_]|\s?/))"
)
SLASHED = rf"{PART}(?:(?:{JOIN}|\s*,\s*){SUBDIVISION})*"
ONE = rf"(?:{SLASHED}|\d+\b(?!/)" + NOT_AN_AREA + PARTLY + ")"
# After a comma, a number alone can be a door number: "Survey No. 45, 12, Main Road".
SURVEYS = (
    rf"{ONE}(?:{JOIN}{NOT_A_SHARE}{ONE}|\s*,\s*{NOT_A_SHARE}{SLASHED}"
    rf"|\s*,\s*{NOT_A_SHARE}{ONE}(?=(?:\s*,\s*\d{{1,5}}){{0,20}}\s*(?:&|and\b|மற்றும்)\s*\d)(?:{JOIN}{SUBDIVISION})?)*"
)
# A number after a list of numbers that was not understood as a part of it. Whatever it is,
# the person has to look. An extent, a share, a date, "2nd Street" and "30 feet road" are clear.
GOES_ON = (
    r"\s*(?:[,;&+]|\band\b|\bor\b|\bto\b|மற்றும்|அல்லது|முதல்|[-–])[\s,&]*(?:and\s+|மற்றும்\s*)?(?:(?:also\s+)?in\s+)?"
    rf"(?:{NO}\s*)?(?=\d){NOT_A_SHARE}"
    rf"(?!(?:\d{{1,3}}\s\d/\d|\d/\d|\d[\d,]{{0,15}}(?:\.\d+)?(?:\s?[½¼¾])?)\s*{UNIT})"
    rf"(?!{HECTARES}\s*(?:{HECTARE}|{ARE}))(?!\d{{1,2}}[./-]\d{{1,2}}[./-](?:19|20)?\d\d\b)"
    r"(?!\d+\s*%)(?!\d+\s*(?:st|nd|rd|th|bhk|feet|foot|ft|அடி)(?![^\W_]))"
)
# Only a share of the land is dealt with. "Undivided share of 480 sq.ft" is an extent itself.
ANY_FRACTION = (
    rf"(?:(?<![\d/])(?<!no )(?<!no\.)(?<!no\. )(?<!nos\. )(?<!எண் ){FRACTION}|\d{{1,2}}(?:\.\d+)?\s?%|[½¼¾]|\bhalf|\b(?:one|two|three)[\s-]*(?:half|thirds?"
    r"|fourths?|quarters?|fifths?|sixths?|sevenths?|eighths?)|(?:சரி)?பாதி|அரை|கால்|(?:இரண்டில்|மூன்றில்|நான்கில்|நாலில்|ஐந்தில்|ஆறில்|எட்டில்)\s*ஒரு)"
)
PART_SHARE = (
    rf"(?:{ANY_FRACTION}\s*{SHARE}|\bundivided\s+(?:{ANY_FRACTION}\s+)?(?:right|interest)\b"
    r"|\bundivided\s+shares?\s+in\b|பாதி(?![\u0b80-\u0bff])|\bmoiety\b"
    rf"|{ANY_FRACTION}\s+(?:undivided\s+|common\s+)?(?:portion|right|interest|share)s?\b|\bhalf\s+part\b"
    rf"|{ANY_FRACTION}\s+(?:out\s+)?of\b(?=\s+(?:(?:the|a|an|total|said|extent|of)\s+){{0,4}}(?:{AREA}|$))"
    rf"|பொது\S*\s+{FRACTION}"
    rf"|(?:\bshares?\b|பாகம்|பங்கு)[^,;.:\n\d]{{0,25}}[:=\-]\s*{ANY_FRACTION})"
)
# A share of these goes with the land and does not make the land smaller.
WELL = re.compile(
    r"(?i)[^,;\n]{0,40}(?<!\bas )\b(?:well|path\w*|passage|lane|road|motor|pump\w*|lift|stair\w*)\b"
)
TA_WELL = re.compile(r"(?:கிண[றற்]|பாதை|வழி|மொட்டார்)[^,;.\n]{0,25}$")
SHARE_OF = re.compile(  # before an extent: that is all the land, and not the share
    rf"(?i){PART_SHARE}(?:[^\S\n]*(?:in|of|out|from|over)\b(?!.*(?:\bbeing\b|\bi\.?\s?e\b|\bequal|\bcomes?\b|=))|(?<=\bin)|(?<=\bof))[^\n]*$"
)
SHARE_DEALT_WITH = re.compile(
    r"(?i)\b(?:sell|convey|releas|relinquish|settl|gift|giv|transfer|assign|mortgag)\w*\b"
    rf"[^.;\n]{{0,60}}{PART_SHARE}"
)
# Who signs for the owner. The number of that document is not the title to the land.
POWER = r"(?:\bpower\b(?!\s*(?:loom|house|grid))|\bg\.?\s?p\.?\s?a\b|\bp\.?\s?o\.?\s?a\b|\bagents?\b|அதிகார|பவர்|முகவர்)"
TITLE = (
    r"(?:\b(?:sale|settle\w*|gift\w*|partition\w*|release\w*|exchange\w*|purchase\w*|title|will|decree"
    r"|mortgage\w*|lease\w*|bought)\b|கிரை?ய|தான|செட்டில்மெ|பாகப்?\s*பிரிவினை|விடுதலை|உயில்)"
)
# What is left of the land, and what had gone before.
REST = re.compile(r"(?i)(?:\bbalance\b|\bremain(?:ing|der)\b|மீதி|மீத|எஞ்சிய)[^\d\n]{0,40}$")
KEPT = re.compile(r"(?i)[^\d\n]{0,30}?\b(?:retain|kept|keep|reserv)")
PASSAGE = re.compile(r"(?i)\s*(?:(?:wide|common|of)\s+){0,2}(?:passage|path(?:way)?)\b")
_GONE = r"(?:sold|gifted|settled|conveyed|transferred|released|disposed|given)"
GONE_BEFORE = re.compile(
    rf"(?i)(?:\b(?:already|previously|earlier)\s+(?:been\s+)?{_GONE}\b|ஏற்கனவெ)[^\d\n]{{0,25}}$"
)
GONE_AFTER = re.compile(
    rf"(?i)[^\d\n]{{0,30}}?(?:\b(?:already|previously|earlier)\s+(?:been\s+)?{_GONE}\b|ஏற்கனவெ)"
)
LEFT_OUT = re.compile(r"(?i)\b(?:after|less|excluding|except(?:ing)?|deducting|leaving)\b[^\d\n]{0,25}$")
GONE = re.compile(rf"(?i)[^\d\n]{{0,20}}?\b{_GONE}\b")
AREA_NAME = r"(?:Nagar|Colony|Layout|Enclave|NAGAR|COLONY|LAYOUT|ENCLAVE)"
# Words before a name that are not part of it, which matters in a text in capitals.
BEFORE_A_NAME = set(
    "a all and approved at bearing being building by called cmda common corner district door"
    " dtcp feet flat floor foot from ft house in known land layout named near of on plot"
    " portion private property public shop site situated taluk that the to village wide with"
    .split()
)
NOT_A_VILLAGE = {"this", "said", "same", "revenue", "registration", "guideline", "old"}
NOT_A_VILLAGE |= {"மெற்படி", "மெலெ", "அதெ", "இந்த", "பதிவு", "வருவாய்"}
LABELS = (
    r"(?:(?:registration|revenue|guideline)\s+)?village(?:\s+name)?|street(?:\s+name)?"
    r"|nature(?:\s+of\s+(?:the\s+)?document)?|extent|built[- ]?up(?:\s+area)?|floor"
    r"|status|date|(?:apartment|building|project)(?:\s+name)?|taluk|district"
    r"|(?:t\.?\s?s\.?|s\.?|survey)\s*no\.?"
    r"|tp\s*no\.?|remarks?|door\s*no\.?|flat\s*no\.?"
)
TA_NAME = r"[^\s,.:;\d][^,.:;\n\d]{0,40}?"

# ---- Where the property starts and ends ----

HEADING = re.compile(
    r"(?:the|first|second|third|property|correct(?:ed)?|item)*schedule(?:of|the|property"
    r"|properties|premises|land|details|description|described|mentioned|referred|to|above"
    r"|hereunder|hereby|sold|mortgaged|leased|settled|conveyed|transferred|gifted|released|correct(?:ed)?|no|item|first|second|third)*"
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
    rf"|\b(?:on|by)\s+the\s+{SIDE}\b(?!\s+(?:side\s+)?(?:\d|to\b|an?\s+extent|{ACRE}|{HECTARE}))"
    rf"|(?<!to )\b{SIDE}\s*(?:side|boundary)?\s*(?:by\b|of\b|:|\t|[-–](?!\s*(?:\d{{3}}|{SIDE})))"
    r"|\bresid(?:ing|ent|es)\b|எல்லை(?!யம்)|கெல்லை|நாற்புற"
    rf"|{TA_SIDE}(?:கு[ ]*[:\-–\t]|கில்|கெ\s)|(?:வட|தென்|கீழ்|மெல்)\s?புறம்\s*[:\-–\t]"
    rf"|[^,.;:\n]{{0,60}}க்கு(?:ம்)?\s+{TA_SIDE}கு"
)
# Where the next property of the same schedule begins.
ITEM = re.compile(
    rf"(?im)\bitem\s*{NO}?\s*[:\-]?\s*(?:\d{{1,2}}|[ivx]{{1,4}})\b|^[ \t]*(?:இனம்|ஐட்டம்)"
    rf"|^[ \t]*\(?\d{{1,2}}[.)](?!\d)(?!\s*(?:on\s+the\s+)?{SIDE})(?!\s*{TA_SIDE}கு)"
    r"|(?<! in\n)(?<! of\n)(?<! at\n)^[ \t]*(?:in\s+)?[^\W\d]{3,30}\s+village\b"
    r"(?=[^\n]{0,60}(?:survey|\b[srt]\.))"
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
