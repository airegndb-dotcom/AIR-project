"""The words beside a survey number or an extent.

No list has every way to say that a value is only a part of the truth ("presently 45/2B",
"a moiety of 66 cents"). So it is the other way round: the words here are known to change
nothing, and any other word beside a value gives a note for the person.
"""

import re

from .patterns import AREA, NO, PART_SHARE, SIDE, SURVEYS, TA_NO

PLACE = (
    r"(?:villages?|taluks?|districts?|town|city|municipality|corporation|panchayat|union|limits"
    r"|firka|nagar|colony|layout|enclave|gardens?|street|road|salai|avenue|lane|extension|county)"
)
TA_PLACE = (
    r"(?:கிராம|வட்ட|மாவட்ட|நகர|நகர்|தெரு|சாலை|வீதி|ஊராட்சி|பெரூராட்சி|மாநகராட்சி|தாலுகா)[\u0b80-\u0bff]*"
)
_WORD = (
    r"(?:in|on|at|of|the|and|with|together|situated?|lying|being|comprised|comprising|within|which"
    r"|is|are|has|having|an?|as|per|all|that|those|piece|parcel|bearing|(?:ad)?-?\s?measuring"
    r"|measures?|measured|containing|consisting|extents?|area|total|lands?|sites?|vacant|houses?"
    r"|buildings?|property|properties|dry|wet|ayan|tiled|terraced|thatched|punjai?|nanjai?|(?:grama\s*)?natham|manavari|agricultural"
    r"|residential|bounded|boundaries|approved|formed|covered|under|schedule|thereon|therein"
    r"|item|built(?:[-\s]*up)?|plinth|carpet|new|old|our|my|his|her|their|its|existing|belonging|only|patta|flat|plots?|door"
    rf"|registration|sub-?registr\w+|{PLACE})\b"
)
_TA_WORD = (
    r"(?:உள்ள|அமைந்|அடங்கிய|கொண்ட|விஸ்தீ|பரப்|அளவு|மொத்த|ஆக(?![\u0b80-\u0bff])|நில"
    r"|மனை|வீட|வீடு|காலி|பூமி|நஞ்சை|புஞ்சை|நன்செய்|புன்செய்|நத்த|மானாவாரி|கட்டிட|சொத்து|சுமார்"
    r"|வரை(?![\u0b80-\u0bff])|இதற்கு|இதன்|இந்த|எல்லை|நான்கு|பழைய|புதிய|உட்பட்ட|சார்ந்த|தரை|முதல்\s+தள|தள|ஆகிய|நெ\.|மற்றும்|அதில்"
    r"|(?:-\s?)?(?:இல்|ல்|ன்|இன்)(?![\u0b80-\u0bff]))[\u0b80-\u0bff]*"
)
_NAME = r"(?-i:\d{1,3}(?:st|nd|rd|th|ST|ND|RD|TH)|[A-Z](?:[\w'-]+\.?|\.(?=\s?[A-Z])))"
_SURVEY = rf"(?:(?:new|old|re-?)\s*)?(?:[rt]\.?\s*s\.?|s\.?\s*f\.?|s\.?|survey|town\s+survey)(?:{NO}|{TA_NO})\s*[:\-]?\s*{SURVEYS}"
_TA_SURVEY = rf"(?:சர்வெ|நில\s*அளவை|நகர\s*அளவை|நகரளவை|டி\.\s?எஸ்\.?|புல|ச\.){TA_NO}\s*[:\-]?\s*{SURVEYS}"
# These begin something else. After a comma, the rest is then no longer about the value.
_OTHER = "|".join(
    [
        rf"\b(?:plot|door|flat|block|ward|patta|chitta|d\.|shop|item){NO}?\s*[:\-]?\s*[\dA-Z][\w/-]{{0,12}}",
        rf"(?:மனை|பட்டா|கதவு|வார்டு|பிளாக்){TA_NO}\s*[:\-]?\s*\d[\w/-]{{0,12}}",
        rf"(?:{_NAME}\s+){{1,4}}{PLACE}\b",
        rf"(?:[\u0b80-\u0bff.]+\s+){{1,3}}{TA_PLACE}",
        rf"{SIDE}\s*(?:to|by|[-–])\s*{SIDE}\b|(?:கிழமெல்|தென்வடல்)\s*\d+\s*அடி",
    ]
)
# These say nothing of their own, so the words after them count too.
_PLAIN = "|".join(
    [
        rf"(?:or|i\.?\s?e\.?|equal\s+to|equivalent\s+to|அதாவது)\s+(?={AREA})|\bout\s+of\b",
        rf"(?:in|of)\s+this\b|for\s+which\b|(?:on|in)\s+the\s+{SIDE}\s+side\b|இதில்(?:\s+\S{{2,12}}புறம்)?",
        r"(?:one|two|an?)?\s*(?:covered\s+|open\s+)?car\s+park(?:ing)?\b(?:\s+space)?(?:\s+No\.?\s*\d+)?",
        r"to\s+(?:an|the)\s+extent\s+of\b|standing\s+(?:thereon|on\s+it)\b|assessed\s+(?:to|at)\b[^,;\n]{0,15}",
        r"more\s+or\s+less\b|or\s+thereabouts?\b|(?:ground|first|second|third)\s+floor\b",
        r"(?:the\s+)?schedule\s+\W?[A-Z]\b\W?|\W?[A-Z]\W?\s+schedule\b",
        r"undivided\s+(?:shares?|right|interest)\b|\buds\b|\bundivided\b",
        r"(?:க|ரீ)\.(?=\s*$)",  # "க. சர்வே எண்" and "ரீ. சர்வே எண்"
        _WORD,
        _TA_WORD,
    ]
)
_STEP = re.compile(rf"(?:(?P<end>{AREA}|{_SURVEY}|{_TA_SURVEY})|(?P<other>{_OTHER})|(?P<plain>{_PLAIN}))", re.I)
_BETWEEN = re.compile(r"(?:[^\S\n]|[,:()\[\]\"“”'=/–-]|\n(?!\s*\n))*")
_END = re.compile(r"\s*(?:$|[.;]|\n\s*\n)")
_CLAUSE = re.compile(r"[,;:()\t\n]|(?<=\w{4})\.\s")
# After a survey number and a comma, that is about the extent, which has its own note.
_SHARE = re.compile(rf"(?:(?:{SIDE}|undivided|common|an?|my)\s+){{0,3}}{PART_SHARE}", re.I)
_LIST = re.compile(rf"\b{_SURVEY}|{_TA_SURVEY}", re.I)
REACH = 110  # so many letters on each side are looked at


def _after(text, number):
    """The first unknown words after a value: in its own clause and at the start of the next."""
    at, apart = 0, False
    while at < REACH - 30 and not _END.match(text, at):
        between = _BETWEEN.match(text, at)
        apart = apart or bool(re.search(r"[,:()\n]", between[0]))
        at = between.end()
        if _END.match(text, at):
            break
        step = _STEP.match(text, at)
        if number and apart and _SHARE.match(text, at):
            break
        if not step:
            return text[at:][:25]
        if step["end"] or (step["other"] and apart):
            break
        at = step.end()
    return ""


def _before(text):
    """The unknown words before a value in its own clause."""
    starts = [m.end() for m in _CLAUSE.finditer(text)]
    # The commas of "Survey No. 45/2, 46 and 47 measuring" are inside the list.
    starts = sorted(starts + [m.end() for m in _LIST.finditer(text)])
    clause = text[starts[-1] if starts else 0 :]
    at = _BETWEEN.match(clause).end()
    if not starts and len(text) >= REACH:  # the clause began earlier, perhaps within a word
        at = clause.find(" ") + 1
    while at < len(clause):
        step = _STEP.match(clause, at)
        if not step:
            return clause[at:]
        at = _BETWEEN.match(clause, max(step.end(), at + 1)).end()
    return ""


_FLOOR = re.compile(  # around the area of a building these change nothing
    r"(?i)(?:rcc|r\.c\.c\.?|terraced?|residential|commercial|constructed|construction|building|ground|first|second|third"
    r"|fourth|fifth|\d{1,2}(?:st|nd|rd|th)|floors?|plinth|carpet|super|up|used|for|from|to|shop|office|room|hall|sheet"
    r"|roof|roofed|\d\s?bhk|balcony|common|including|inclusive|stilt|g\s*\+\s*\d|தரை[\u0b80-\u0bff]*|முதல்|இரண்டாம்|தள[\u0b80-\u0bff]*|மாடி[\u0b80-\u0bff]*)(?![\w\u0b80-\u0bff])"
)


def unknown_beside(text, shown, start, end, number=False, building=False):
    """The words beside text[start:end] that are not known to be harmless, or nothing.

    Text has only the short Tamil signs, and shown is the same text as it was written.
    """
    if building:
        text = _FLOOR.sub(lambda m: ("in" if len(m[0]) < 3 else "the").ljust(len(m[0])), text[: end + REACH])
    if words := _before(text[max(0, start - REACH) : start]):
        return shown[start - len(words) : start].strip()
    words = _after(text[end : end + REACH], number)
    at = text.find(words, end)
    return shown[at : at + len(words)].strip()
