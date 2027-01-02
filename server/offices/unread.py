"""What stands in the text but was not read.

The patterns of details.py never know every wording. So each field has its own word, such as
"village" or "floor". When that word stands in the text beside something else than the value,
or nothing was read although it is there, the person gets a note that shows the text.
"""

import re

from .beside import PLACE, TA_PLACE
from .patterns import AREA, BEFORE_A_NAME, NO, SHORT, TA_NO

LEVEL = (
    r"(?:(?:(?:lower|upper)\s+)?ground|stilt|basement|cellar|mezzanine|upper|lower|top|first|second|third|fourth|fifth"
    r"|sixth|seventh|eighth|ninth|tenth|\d{1,2}(?:st|nd|rd|th))"
)
FLOORS = re.compile(  # "Ground Floor and First Floor", "Ground + First Floor", "G+1"
    rf"(?i)\b{LEVEL}(?:(?:\s+floors?)?\s*(?:,|&|\+|/|\band\b|\bto\b)\s*{LEVEL}){{0,9}}\s+floors?\b"
    rf"(?:\s*\+\s*\d{{1,2}}(?:\s+(?:upper\s+)?floors?)?|\s*\+\s*{LEVEL}(?:\s+floors?)?)?"
    r"|\b(?:g|ground|stilt)(?:\s+floor)?\s*\+\s*(?:\d{1,2}|ground)(?:\s*\+\s*\d{1,2})?(?:\s+(?:upper\s+)?(?:floors?|storey\w*))?"
)
TA_FLOORS = re.compile(
    r"(?:(?:தரை|முதல்|இரண்டாம்)(?:\s*தள[\u0b80-\u0bff]*)?\s*(?:,|&|\+|மற்றும்)\s*){0,3}"
    r"(?:தரை|அடித்|கீழ்|மெல்|மெல்மாடி|முதல்|முதலாவது|இரண்டா(?:ம்|வது)|மூன்றா(?:ம்|வது)|நான்கா(?:ம்|வது)"
    r"|ஐந்தா(?:ம்|வது)|ஆறா(?:ம்|வது)|\d{1,2}\s?-?\s?(?:ம்|ஆம்|வது|ஆவது))(?:த்)?\s*(?:தள|மாடி)[\u0b80-\u0bff]*"
)
# The building around a flat: "in the second floor of a ground + 3 floors building".
_BUILDING_BEFORE = re.compile(
    r"(?i)\bof\s+(?:an?|the)\s+(?:[\w+-]+\s+){0,3}$|\b(?:consisting\s+of|(?:building|complex|block)\s+(?:with|of|having))\s+$"
)
_BUILDING_AFTER = re.compile(r"(?i)[^,;.\n]{0,20}\b(?:building|complex|block|structure)\b")
_PARKING = re.compile(r"(?i)\bpark(?:ing)?\b[^,;\n]{0,30}$")

_HARMLESS = BEFORE_A_NAME | set(
    "this said same such revenue registration guideline old new sub our my his her their"
    " wide public cement tar mud gravel panchayat municipal corporation main survey schedule"
    " or is are be lying bearing within under north south east west northern southern eastern"
    " western abutting facing residential whole entire each every any no gramam".split()
) - {"corner"}
_TA_HARMLESS = re.compile(
    r"(?:இந்த|அந்த|மெற்படி|மெற்|அதெ|மெலெ|சொந்த|பொது|அரசு|உள்ள|வருவாய்|பதிவு|எண்|அடி|அகல|மண்|தார்|சிமெண்ட்|அமைந்"
    r"|மற்றும்|உட்பட்ட|செர்ந்த|நத்த|நஞ்சை|புஞ்சை|நன்செய்|புன்செய்)[\u0b80-\u0bff]*|[\u0b80-\u0bff]*(?:ள்ள|ட்ட|ர்ந்த|ில்|க்கு|ின்)"
)
_BESIDE_IT = re.compile(r"(?i)\b(?:abutting|adjoining|facing|near|off|to|from|towards)\s+(?:the\s+)?$")
_LETTER = re.compile(r"[\"'‘’“”(]?[A-Zஅ-ஔ][\"'‘’“”)]?")
_EDGE = re.compile(r".*(?:[,;:()\[\]\n\t/]|(?<=\w{4})\.\s)", re.S)


def bare(name):
    return re.sub(r"[^\w\u0b80-\u0bff]|_", "", name.translate(SHORT)).lower()


def _name_before(text, at, any_case):
    """The words of a name that stand before text[at]."""
    clause = text[max(0, at - 70) : at]
    # A quoted letter is a part of the name; brackets and commas end it.
    words = _EDGE.sub("", clause).split()
    name = []
    for word in reversed(words):
        plain = word.strip(".'\"‘’“”-–")
        tamil = re.match(r"[\u0b80-\u0bff]", plain)
        if name == [] and _LETTER.fullmatch(word) and len(words) > 1:
            name.append(word)
            continue
        if name and plain.lower() in ("alias", "@", "urf"):  # both names of one place
            name.append(word)
            continue
        if re.fullmatch(rf"(?i:{PLACE})|{TA_PLACE}", plain) or plain.lower() in _HARMLESS:
            break
        if tamil and _TA_HARMLESS.fullmatch(plain.translate(SHORT)):
            break
        number = re.fullmatch(r"(?i)\d{1,3}(?:st|nd|rd|th)|\d{1,3}-?(?:வது|ஆவது|ம்|ஆம்)", plain)
        if not (tamil or number or plain[:1].isupper() or (any_case and plain.isalpha())):
            break
        name.append(word)
    return " ".join(reversed(name[:5]))


def other_name(text, kind, value, after=False):
    """A name beside a word such as "Village" that is not the value, as it is written."""
    for match in re.finditer(kind, text):
        if _BESIDE_IT.search(text[max(0, match.start() - 90) : match.start()][-40:]):
            continue
        name = _name_before(text, match.start(), any_case=not value)
        if name and _BESIDE_IT.search(text[max(0, match.start() - 90) : match.start() - len(name)][-40:]):
            continue
        if name:
            if bare(name) and bare(name) not in bare(value):
                return re.sub(r"\s+", " ", f"{name} {match[0].strip()}")
        elif after:
            behind = re.compile(
                r"\s+(?:of\s+|named\s+|called\s+|known\s+as\s+)?((?:[A-Z][\w'-]+\s?){1,3})"
            ).match(text, match.end(), match.end() + 60)
            if (
                behind
                and not re.match(rf"(?i)\s*{PLACE}\b", text[behind.end() :][:20])
                and not re.search(rf"(?i)\b{PLACE}\b|officer|admin|account", behind[1])
                and behind[1].split()[0].lower() not in _HARMLESS
                and bare(behind[1]) not in bare(value)
            ):
                return re.sub(r"\s+", " ", match[0] + behind[0]).strip()
    return ""


def floors(text, flat):
    """Every floor of the property, and those of the building around a flat."""
    own, building = [], []
    found = [*FLOORS.finditer(text), *TA_FLOORS.finditer(text.translate(SHORT))]
    for match in sorted(found, key=lambda m: m.start()):
        before = text[max(0, match.start() - 60) : match.start()]
        if _PARKING.search(before):
            continue
        value = re.sub(r"\s+", " ", text[match.start() : match.end()]).strip()
        value = re.sub(r"தள[\u0b80-\u0bff]*$", "தளம்", value)
        value = re.sub(r"மாடி[\u0b80-\u0bff]*$", "மாடி", value)
        around = _BUILDING_BEFORE.search(before) and (
            re.search(r"\+", value) or _BUILDING_AFTER.match(text, match.end(), match.end() + 40)
        )
        (building if around and (own or flat) else own).append(value)
    return own, building


_TALL = re.compile(
    r"(?i)\b(?:(?:two|three|four|five|six|double|multi|\d{1,2})[\s-]*(?:storey|storied|stories|floors?)\w*"
    r"|up\s?stairs?)\b|(?:மாடி|அடுக்கு)[\u0b80-\u0bff]*"
)


def other_floor(text, value, known):
    """Words for a floor that are in none of the floors that were read: "III floor", "upstairs"."""
    read = [m.span() for m in [*FLOORS.finditer(text), *TA_FLOORS.finditer(text.translate(SHORT))]]
    for match in re.finditer(r"(?i)\bfloors?\b|(?:தள(?=ம்|த்)|மாடி(?! வீடு| வீட்டு))[\u0b80-\u0bff]*", text):
        before = text[max(0, match.start() - 60) : match.start()]
        if not any(a <= match.start() < b for a, b in read) and not _PARKING.search(before):
            return _EDGE.sub("", before)[-15:] + text[match.start() : match.end() + 12].split("\n")[0]
    for match in _TALL.finditer(text):
        if not any(bare(match[0]) in bare(k) for k in [value, *known]):
            return match[0]
    return ""


_FLAT = re.compile(
    rf"(?i)\b(?:flat|apartment|unit)\b(?:\s+bearing)?(?:{NO})?\s*[:\-]?\s*[\"'“‘]?((?=[\w/-]{{0,9}}\d)[\w/-]{{1,20}}|(?-i:[A-Z])\b(?!\w))"
    rf"|(?:பிளாட்|ஃபிளாட்|ப்ளாட்|குடியிருப்பு|அடுக்கு\S*(?:\s+வீடு)?)(?:{TA_NO})?\s*[:\-]?\s*((?=[\w/-]{{0,9}}\d)[\w/-]{{1,20}})"
)


def other_flat(text, known):
    for match in _FLAT.finditer(text):
        if bare(match[1] or match[2]) not in [bare(k) for k in known] and not re.match(
            rf"(?i){AREA}", text[match.start(1 if match[1] else 2) :][:40]
        ):
            return match[0]
    return ""


_DEED_WORD = r"(?:\bdoc(?:ument)?s?\b\.?|\bdeeds?\b|\bregistered\b|\bregd\b\.?|ஆவண|பத்திர|எண்ணாக)"
_NOT_A_DEED = re.compile(
    r"(?i)\b(?:tp|patta|plan\w*|permit|approval|d\.?\s?t\.?\s?c\.?\s?p\.?|cmda|survey|[rts]\.?\s*[sf]?\.?|o\.?\s?s\.?|w\.?\s?p\.?"
    r"|e\.?\s?p\.?|suit|case|g\.?\s?o\.?|ms|door|plot|flat|item|book|volume|certificate|aadhaar|pan|cheque|receipt|d)"
    rf"(?:{NO}|\.)?\s*[:\-]?\s*$|(?:பட்டா|சர்வெ|புல|அளவை|மனை|கதவு|வழக்கு|கெட்){TA_NO}\s*$|[/\d]$"
)
_NUMBER_YEAR = re.compile(r"(?<![\d/.\-])(\d{1,6})(?:\s*/\s*(?:19|20)?\d\d|\s+of\s+(?:the\s+year\s+)?(?:19|20)\d\d)(?![\d/.\-]|\s*(?:sq|cent|acre))")
_TA_YEAR = re.compile(  # "1290-ம் எண், 2007-ம் ஆண்டு"
    r"(?<![\d/])(\d{1,6})\s*-?\s*(?:ஆம்|ம்)?\s*(?:எண்|நம்பர்)[^\d\n]{0,12}(?:19|20)\d\d\s*-?\s*(?:ஆம்|ம்)?\s*(?:ஆண்டு|வருட)"
    r"|(?:19|20)\d\d\s*-?\s*(?:ஆம்|ம்)?\s*(?:ஆண்டு|வருட)(?:(?!மாத)[^\d\n.]){0,30}?(\d{1,6})(?![\d/]|\s*(?:-\s*)?(?:தெதி|மாத|சென்|ரூ))"
)
_LABELLED = re.compile(
    rf"(?i)(?:\bdoc(?:ument)?s?\.?|\bdeed|\bregistered\s+(?:as|under)|ஆவண|பத்திர)[\u0b80-\u0bff]*\s*(?:{NO}|{TA_NO})\s*[:\-]?\s*(\d{{1,6}})\b"
)


def other_deed(text, known):
    """The number of a document that is in none of the known ones, as number/year."""
    numbers = {n for k in known for n in re.findall(r"\d+(?=/)", k)}
    for match in _LABELLED.finditer(text):
        if match[1] not in numbers:
            return re.sub(r"\s+", " ", match[0] + re.match(r"[^,;.\n]{0,20}", text[match.end() :][:20])[0])
    for match in _TA_YEAR.finditer(text):
        near = text[max(0, match.start() - 40) : match.end() + 40]
        if (match[1] or match[2]) not in numbers and re.search(_DEED_WORD, near):
            return match[0]
    for match in _NUMBER_YEAR.finditer(text):
        before, after = text[max(0, match.start() - 60) : match.start()], text[match.end() :][:40]
        near = re.split(r"[;\n]|(?<=\w{4})\.\s", before)[-1] + "|" + re.split(r"[;\n.]", after)[0]
        if (
            match[1] not in numbers
            and re.search(_DEED_WORD, near, re.I)
            and not _NOT_A_DEED.search(before)
        ):
            return match[0]
    return ""


def unread_number(text, label):
    """A label such as "T.S." with a number near it."""
    match = re.search(rf"(?i)(?:{label})[^\d\n,;]{{0,25}}\d[\w/-]*", text)
    return re.sub(r"\s+", " ", match[0]) if match else ""
