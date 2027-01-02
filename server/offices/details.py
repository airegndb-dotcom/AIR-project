"""Finds the work list details in the text of a deed. It never guesses a value."""

import re

from .beside import unknown_beside
from .patterns import (
    ABOUT_A_DEED,
    ACRE,
    AGAIN,
    ANY_FRACTION,
    APART,
    ARE,
    AREA,
    AREA_NAME,
    BEFORE_A_NAME,
    BROKEN_NUMBER,
    CENT,
    END,
    GAP,
    GOES_ON,
    GONE,
    GONE_AFTER,
    GONE_BEFORE,
    HEADING,
    HECTARE,
    ITEM,
    KEPT,
    LABELS,
    LEFT_OUT,
    MORE_AFTER,
    MORE_BEFORE,
    NATURES,
    NO,
    NOT_A_SHARE,
    NOT_A_VILLAGE,
    NOT_THIS,
    PART_SHARE,
    PART_SOLD,
    PASSAGE,
    PERSON,
    POWER,
    PROPERTY,
    REST,
    ROAD,
    SAME,
    SHARE,
    SHARE_DEALT_WITH,
    SHARE_OF,
    SHORT,
    SUB_DIVISION,
    SURVEYS,
    TA_ABOUT_A_DEED,
    TA_LETTER,
    TA_NAME,
    TA_NATURES,
    TA_NO,
    TA_WELL,
    TITLE,
    UNIT,
    WELL,
)


def _shorter(gap):
    return "\n\n" if "\n" in gap[0] else "\t" if "\t" in gap[0] else "  "


def _clean(value):
    return re.sub(r"\s+", " ", value).strip(" \t.,;:-–(")


def _labels(text, names):
    """The values beside or under a label, as office pages and forms show them."""
    values = []
    for match in re.finditer(
        rf"(?im)^(?:[^\w\n]|\d)*(?:{names})[ ]*\*?(?:[ ]*[:\-–]+[ \t]*|\t+|[ ]{{2,}}|[ ]*\n)"
        r"[ \t]*([^\n\t]+)",
        text,
    ):
        value = _clean(re.split(rf"(?i)\s{{2,}}|,\s*(?:{LABELS})\W", match[1])[0])
        if value and not re.fullmatch(rf"(?i)(?:{LABELS})\W*", value):
            values.append(value[:120])
    return values


def _label(text, names):
    return next(iter(_labels(text, names)), "")


def _unique(values):
    """Each value once, whatever its capitals and spaces."""
    first = {}
    for value in values:
        first.setdefault(re.sub(r"\s", "", value).lower(), value)
    return list(first.values())


def _nature(text):
    value = _label(text, r"nature(?:\s+of\s+(?:the\s+)?document)?")
    if value:
        return _known_nature(value, re.search) or value
    # Then the title: the first line that is only the name of a deed. What the text says
    # about "this sale deed" can be about an earlier one.
    start = text[:3000]
    for line in start.split("\n"):
        line = _clean(line)
        if name := _known_nature(line, re.fullmatch):
            return name
        words = re.sub(r"\([^)]*\)", "", line).split()
        if (
            1 < len(words) <= 10
            and re.search(r"(?i)deeds?\b|agreement|attorney|receipt", line)
            and not re.search(r"(?i)\d|[.,:;]|\b(?:this|the|by|is|made|dated)\b", line)
            and all(w[0].isupper() or w in ("of", "for", "and", "cum") for w in words)
        ):
            return _known_nature(line, None) or line.title()[:60]
    known = "|".join(p for p, _ in ABOUT_A_DEED + NATURES)
    made = re.search(
        rf"\bthis\s+((?:\w+\s+(?:of\s+)?)?(?:{known}))\s+(?:is\s+|was\s+)?"
        r"(?:made|executed|entered|witness)",
        start,
        re.I,
    )
    return _known_nature(made[1], re.search) if made else ""


def _known_nature(name, matches):
    for pattern, nature in ABOUT_A_DEED:
        if matches is not re.fullmatch and re.search(pattern, name, re.I):
            return nature
    for pattern, nature in NATURES if matches else []:
        title = rf"(?:this\s+)?(?:draft\s+)?(?:general\s+|special\s+)?{pattern}"
        if matches(title, name, re.I) or nature.lower() == name.lower():
            return nature
    return ""


def _tamil_nature(folded):
    for line in folded[:3000].split("\n"):
        line = line.strip(" .:-")
        if (
            len(line) < 45
            and re.search(r"(?:பத்திரம்|ஆவணம்|ரசீது|ஒப்பந்தம்|உடன்படிக்கை)$", line)
            and not re.search(r"\d", line)
        ):
            for pattern, name in TA_ABOUT_A_DEED:
                if re.search(pattern, line):
                    return name
            names = [name for pattern, name in TA_NATURES if re.search(pattern, line)]
            return names[0] if len(names) == 1 else ""
    return ""


# ---- The property, without the people and the neighbours ----


def _is_heading(line):
    line = line.strip()
    if not 6 <= len(line) <= 90 or not (line[0].isupper() or not line[0].islower()):
        return False
    if line[-1] in ".," and not line.isupper():  # the end of a sentence
        return False
    line = re.sub(r"(?<=[a-z])0(?=[a-z])", "o", line.lower())  # from a scan
    words = re.sub(r"\([^)]*\)|[^\w\u0b80-\u0bff]|[\d_]", " ", line).split()
    words = [w for w in words if len(w) > 1 and not re.fullmatch(r"[ivx]+", w)]
    return bool(HEADING.fullmatch("".join(words).translate(SHORT)))


def _schedule(text):
    """The lines of every schedule of property, or none."""
    lines, on = [], False
    for line in text.split("\n"):
        head, colon, rest = line.partition(":")
        if _is_heading(line) or colon and _is_heading(head):
            on = not re.search(r"(?i)wrong|incorrect|original|earlier", head)
            if lines and on:
                lines += ["", line]
            elif rest and on:
                lines.append(rest)
        elif END.match(line):
            on = False
        elif on:
            lines.append(line)
    return lines


def _joined(lines):
    """Puts a sentence that runs over several lines on one line."""
    out, last = [], ""
    for line in lines:
        if (
            len(last) >= 40
            and line.strip()
            and "\t" not in last + line
            and not re.search(r":\s*$|(?:\w{4}|\d)\.\s*$", last)
            and not NOT_THIS.match(line.translate(SHORT))
            and not ITEM.match(line)
            and not AGAIN.match("\n" + line[:200].translate(SHORT))
        ):
            out[-1].append(line.strip())
        else:
            out.append([line])
        last = line
    return [" ".join(parts) for parts in out]


def _only_this_property(text):
    """Leaves out the boundaries, which name the neighbours' numbers, streets and villages."""
    text = ITEM.sub(r"\n\n\g<0>", text)
    folded = text.translate(SHORT)
    marks = list(NOT_THIS.finditer(folded))
    parts, at = [], 0
    for number, mark in enumerate(marks, 1):
        following = marks[number] if number < len(marks) else None
        end = following.start() if following else len(text)
        close = following and end - mark.end() < 250
        if not close or "\n\n" in folded[mark.end() : end]:
            again = AGAIN.search(folded, mark.end(), end)
            end = again.start() if again else end
        parts += [text[at : mark.start()], "\n"]
        at = end
    return "".join([*parts, text[at:]])


# ---- The values ----


def _names(kind, text, *others):
    """Names such as "Lakshmi Nagar". Others: kinds of name that can stand before it."""
    found = []
    word = r"(?:[A-Z](?:[\w']|\.(?=\w)){0,40}\.?|\d{1,3}(?:st|nd|rd|th|ST|ND|RD|TH))"
    for match in re.finditer(rf"\b(?:{word}[ ]){{1,4}}{kind}\b", text):
        before = text[max(0, match.start() - 20) : match.start()]
        if re.search(r"(?i)\b(?:abutting|adjoining|facing|near|off|to|from)\s+(?:the\s+)?$", before):
            continue  # a road or a village beside it
        words = match[0].split(" ")
        for n in range(len(words) - 2, -1, -1):
            other = n < len(words) - 2 and any(re.fullmatch(o, words[n]) for o in others)
            if (
                other
                or words[n].lower().strip(".") in BEFORE_A_NAME
                or re.match(r"(?i)nos?\b", words[n])
            ):
                words = words[n + 1 :]
                break
        if len(words) > 1:
            found.append(" ".join(words))
    return found


def _villages(text):
    found = _names(r"(?:V[il1]{3}age|VILLAGE)", text, ROAD, AREA_NAME)
    names = [name.rpartition(" ")[0] for name in found]
    return [n for n in names if n.split()[0].lower() not in NOT_A_VILLAGE]


def _tamil_places(folded, text, kind):
    places = []
    for match in re.finditer(
        rf"(?m)(?:^|,)[ \t]*({TA_NAME}\s(?:{kind}))(?=[\s,.]|$)", folded
    ):
        # A name without a comma before it follows the village or the taluk.
        before = re.match(r".*(?:கிராமம்|வட்டம்|மாவட்டம்)\s", match[1])
        start = match.start(1) + (before.end() if before else 0)
        places.append(_clean(text[start : match.end(1)]))
    return places


def _surveys(label, text, more):
    """The best survey numbers, the others, those that go on, a note, and where each stands.

    More: what also shows, right after a number, that the list goes on.
    """
    kinds = {"new": [], "": [], "old": []}
    new, old = r"(?:new|present|current|revised|புதிய)", r"(?:old|former|previous|பழைய)"
    folded, unclear, note, places = text.translate(SHORT), {}, "", {}
    # Or a letter alone follows: "45/2A and B".
    letter = r"(?<=[A-Z])\s*(?:,|&|\band\b)\s*(?-i:[B-Z])\b(?!\.)"
    going_on = re.compile(rf"{GOES_ON}|{more}|{letter}", re.I)
    for match in re.finditer(
        rf"({new}|{old})?\W{{0,3}}(?:{label})\s*[:\-]?\s*(?:({new}|{old})\W{{0,3}})?({SURVEYS})"
        rf"(?:\s*[,(/]?\s*{new}(?:{NO}|{TA_NO})\s*[:\-]?\s*({SURVEYS}))?",
        folded,
        re.I,
    ):
        word = match[1] or match[2] or ""
        kind = "new" if re.match(new, word, re.I) else "old" if word else ""
        kinds[kind if not match[4] else "old"].append(_clean(match[3]))
        if match[4]:
            kinds["new"].append(_clean(match[4]))
        after = folded[match.end() : match.end() + 40]
        if re.match(r"(?i)[ ]*[/\\]|[-.]\d|[ ]?\([ ]*(?:\d|(?:[A-Z]|"+TA_LETTER+r")\d?|\d[A-Z])[ ]*\)", after):
            unclear[_clean(match[4] or match[3])] = _clean(match[0] + after[:15])
        if going_on.match(folded, match.end(), match.end() + 80):
            note = "The list of the %s may go on, so check it."
        start = match.start() + len(re.match(r"\W*", match[0])[0])
        places.setdefault(_clean(match[4] or match[3]), []).append((start, match.end()))
    best = kinds["new"] or kinds[""] or kinds["old"]
    if kinds["old"] and best is kinds["old"]:
        note = "Only an old %s was found, so look for the new one."
    others = [v for kind in kinds.values() if kind is not best for v in kind]
    return _unique(best), others, unclear, note, places


def _elsewhere(text, value, known):
    """A note when the text names a sub-division, or a part of the same number, apart from it."""
    if re.search(SUB_DIVISION, text, re.I):
        return "Check the %s: this file also names a sub-division."
    known = re.sub(r"\s", "", ",".join(known).translate(SHORT)).lower()
    for number in dict.fromkeys(re.findall(r"(?<![\d/])\d+", value)[:3]):
        for match in re.finditer(rf"(?<![\d/.,-]){number}\s?/\s?(?!(?:19|20)\d\d\b)[0-9A-Z]+", text, re.I):
            if re.match(NOT_A_SHARE, text[match.start() :][:60], re.I) and not re.match(rf"\s*{UNIT}", text[match.end() :][:20], re.I):
                if re.sub(r"\s", "", match[0]).lower() not in known:
                    return f"Check the %s: “{_clean(match[0])}” is in this file too."
    return ""


_SQUARE_METRES = [  # of one of each unit
    (CENT, 40.4686),
    (ACRE, 4046.86),
    (HECTARE, 10000),
    (ARE, 100),
    (r"(?:grounds?|க[ி்]ர(?:வு|ௌ)[ணன]்ட\S*)", 222.967),
    (r"(?:sq\.?\s*y(?:ar)?ds?|square\s+yards?)\b\.?", 0.836127),
    (r"(?:sq\.?\s*(?:ft|feet)|sft|s\.\s?ft|square\s+feet)\b\.?|(?:சதுர\s*|சது\.\s*|ச\.\s?)அடி\S*|சதுரடி\S*", 0.092903),
    (r"(?:sq\.?\s*m\w*|square\s+met\w+)\.?|(?:சதுர\s*|சது\.\s*|ச\.\s?)மீ\S*", 1),
]


def _square_metres(area):
    """The size of an extent, or None when it is written in a way that is not known here."""
    area = area.strip(" .")
    first = re.fullmatch(  # "Acre 1.26 cents", "Acre 1 and 26 cents", "Acre 1 cents 26"
        rf"{ACRE}\s*[.:\-]?\s*(\d+)(?:[.\-](\d+)(?:\s*{CENT})?|\s*(?:and|&|,)?\s*(\d+)\s*{CENT}"
        rf"|\s*{CENT}\s*(\d+))?",
        area,
        re.I,
    )
    if first:
        cents = first[3] or first[4]
        return (float(f"{first[1]}.{first[2] or 0}") + int(cents or 0) / 100) * 4046.86
    parts = r"(\d+)[-.:](\d+)[-.:](\d+)"  # hectares, ares and a part of them
    three = re.fullmatch(rf"(?:{HECTARE}\s*[.:\-]?\s*)?{parts}\s*(?:{HECTARE}|{ARE})?", area, re.I)
    if three:
        return int(three[1]) * 10000 + float(f"{three[2]}.{three[3]}") * 100
    one = re.fullmatch(rf"{HECTARE}\s*[.:\-]?\s*(\d+(?:\.\d+)?)", area, re.I)
    if one:
        return float(one[1]) * 10000
    size, at = 0, 0
    while at < len(area):
        figure = re.compile(r"\s*(?:,|&|and|மற்றும்)?\s*(\d[\d,]*(?:\.\d+)?)\s?([½¼¾]?)\s*", re.I).match(area, at)
        unit = figure and next(
            (m.end(), factor) for name, factor in [*_SQUARE_METRES, ("", 0)] if (m := re.compile(name, re.I).match(area, figure.end()))
        )
        if not unit or not unit[1]:
            return None
        more = {"½": 0.5, "¼": 0.25, "¾": 0.75}.get(figure[2], 0)
        size += (float(figure[1].replace(",", "")) + more) * unit[1]
        at = unit[0]
    return size


def _areas(text):
    """The extents of the land, with the best first, and those of the building.

    Then those of which only a part was understood, with their text, whether one of
    them is the total of all the land, those that are themselves a share of the land, and
    where each extent stands in the text.
    """
    folded = text.translate(SHORT)
    rest, share, whole, land, other, total, gone = [], [], [], [], [], [], []
    built, unclear, shared, places, whole_share = [], {}, False, {}, []
    # The last number of a list, as in "45/2 and 46, 600 sq.ft", is no part of the extent.
    numbers = rf"(?:\b{NO}|{TA_NO})\s*[:\-]?\s*{SURVEYS}"
    plain = re.sub(numbers, lambda m: re.sub(r"\d", "x", m[0]), folded, flags=re.I)
    end = 0
    for match in re.finditer(AREA, folded, re.I):
        between = plain[end : match.start()]
        same = end and SAME.fullmatch(between[:40])
        if same:
            end = match.end()
            continue  # the extent before it in another unit
        before, after = between[-80:].split("\n\n")[-1], folded[match.end() :][:30]
        end = match.end()
        words = re.findall(
            r"((?:built|plinth|carpet|construct|கட்ட)\S*(?:\s*up)?(?:\s+(?:area|extent"
            r"|பரப்பு|விஸ்\S*))?|(?:floor|flat|shop|house|building|தளம்)\b(?=[^,;\n]*$))"
            r"|(undivided|\buds\b)|(extent|\bland\b|\bsite\b|\bplot\b|vacant|மனை|நில|விஸ்தீ)",
            before,
            re.I,
        )
        of_building, of_share, of_land = words[-1] if words else ("", "", "")
        if re.search(r"\bper\s*$|\bpark(?:ing)?\b[^,;\n]{0,20}$", before, re.I):
            continue
        of_all = SHARE_OF.search(before)
        shared = shared or bool(of_all)
        behind = folded[match.end() :][:80]
        if KEPT.match(behind) or PASSAGE.match(behind):
            group = gone
        elif REST.search(before):
            group = rest
        elif (
            GONE_BEFORE.search(before)
            or GONE_AFTER.match(behind)
            or (LEFT_OUT.search(before) and GONE.match(behind))
        ):
            group = gone
        elif of_all:
            group = land
        elif shared and re.search(r"(?i)\b(?:being|i\.?\s?e\.?)[^\d\n]{0,15}$", before):
            group = share
        elif match[0].endswith("ில்") or re.search(r"\bout\s+of\s*(?:(?:the|a|an|total|extent|of)\s+){0,5}$", before, re.I):
            group = total
        elif re.match(r"(?i)[\s.(]{0,3}(?:of\s+)?(?:super\s*)?(?:built|plinth|carpet|கட்ட)", after):
            group = built
        elif re.match(r"(?i)[\s.(]{0,3}(?:of\s+)?(?:undivided|uds)\b", after):
            group = share
        elif of_building:
            group = built
        elif of_share or any(w[1] for w in words) or PART_SOLD.search(before):
            group = share
        elif re.search(r"(?:\btotal(?:\s+extent)?|\bin\s+all|மொத்த\S*)[\s:,]*(?:of\s+)?$", before, re.I):
            group = whole
        else:
            group = land if of_land else other
        value = _clean(text[match.start() : end])
        group.append(value)
        # "1/4th undivided share, 1.25 acres" does not say what the 1.25 acres are.
        if group is share and not re.search(rf"{ANY_FRACTION}\s*{SHARE}\W*$", before, re.I):
            whole_share.append(value)
        places.setdefault(value, []).append((match.start(), end))
        broken = re.match(r"\d{3}(?!\d)", match[0]) and BROKEN_NUMBER.search(before)
        if broken or MORE_BEFORE.search(before) or MORE_AFTER.match(after):
            unclear[value] = _clean(text[max(0, match.start() - 25) : end + 15])
    extents = [*rest, *share, *whole, *land, *other, *total, *gone]
    return extents, built, unclear, len(whole) == 1, whole_share, places


def _is_shared(text, whole_text):
    """Whether only a share of the land is dealt with."""
    return bool(SHARE_DEALT_WITH.search(whole_text)) or any(
        not WELL.match(text, match.end()) and not TA_WELL.search(text[: match.start()][-60:])
        for match in re.finditer(PART_SHARE, text, re.I)
    )


def _floor(text):
    """The flat and the floor, the other flats, and whether the list of flats may go on."""
    flat = rf"\bflat{NO}\s*[:\-]?\s*([\w/-]{{1,8}})"
    flats = re.findall(flat, text, re.I)
    goes_on = re.search(rf"{flat}(?:{GOES_ON}|\s*(?:,|&|\band\b)\s*[A-Z]-?\d)", text, re.I)
    level = (
        r"(?:ground|stilt|basement|first|second|third|fourth|fifth|sixth|seventh|eighth"
        r"|ninth|tenth|\d{1,2}(?:st|nd|rd|th))(?:\s+floors?)?"
    )
    floor = re.search(
        rf"\b{level}(?:\s*(?:,|&|\band\b)\s*{level}){{0,5}}(?<=floor|loors)", text, re.I
    )
    parts = [f"Flat No. {flats[0]}"] if flats else []
    if floor:
        parts.append(_clean(floor[0]))
    if not parts:
        order = r"(?:தரை|முதல்|இரண்டாம்|மூன்றாம்|நான்காம்|ஐந்தாம்)"
        floor = re.search(rf"{order}\s*தளம்", text)
        parts = [_clean(floor[0])] if floor else []
    return ", ".join(parts), _unique(flats)[1:], bool(goes_on)


def _earlier(text):
    """The documents that this one names, as number/year, and whether there may be more.

    And those of a power of attorney, which are no title to the land.
    """
    goes_on, powers = False, []

    def of_a_power(start, end):
        """Whether the last document named before the number, in its sentence, is a power."""
        before = text[max(0, start - 200) : end]  # a short line is a heading of its own
        before = re.split(r"(?<=\w{4})\.\s|\n\s*\n|(?m:^[^\n]{0,39}\n)", before)[-1]
        named = re.findall(rf"({POWER})|{TITLE}", before, re.I)
        if named:
            return bool(named[-1])
        return bool(re.match(rf"(?i)[^.;\n\d]{{0,30}}{POWER}", text[end : end + 60]))

    year = r"((?:19|20)\d\d)\b"
    number = r"(\d{1,6}(?:\s*(?:,|&|\band\b)\s*\d{1,6}){0,9})\s*(?:/|of)\s*(?:the\s+year\s+)?"
    start = rf"(?:\bdoc(?:ument)?s?\.?{NO}?|\b(?:deed|registered\s+as){NO}|(?:ஆவண|பத்திர)(?:ம்)?{TA_NO})"
    found = []
    for match in re.finditer(rf"{start}\s*[:\-]?\s*{number}{year}", text, re.I):
        numbers = [f"{n}/{match[2]}" for n in re.findall(r"\d+", match[1])]
        if of_a_power(match.start(), match.end()):
            powers += numbers
            continue
        found += numbers
        at, more = match.end(), re.compile(rf"\s*(?:,|&|\band\b|மற்றும்)\s*{NO}?\s*(\d{{1,6}})\s*/\s*{year}", re.I)
        while following := more.match(text, at):
            found.append(f"{following[1]}/{following[2]}")
            at = following.end()
        goes_on = goes_on or bool(re.match(GOES_ON, text[at:][:80], re.I))
    for match in re.finditer(
        rf"\bR\s*/[^/\n]{{2,40}}/\s*BOOK\s*\d\s*/\s*(\d{{1,6}})\s*/\s*{year}", text, re.I
    ):
        found.append(f"{match[1]}/{match[2]}")
    for pattern in (  # "2004 ஆம் ஆண்டு 345 ஆம் எண்" and "345/2004 ஆவண எண்"
        r"(?P<y>(?:19|20)\d\d)\s*(?:ஆம்|ம்)?\s*(?:ஆண்டு|ஆண்டின்|வருடம்|வருட)\s*"
        r"(?P<n>\d{1,6})\s*(?:ஆம்|ம்)?\s*(?:எண்|நம்பர்)",
        r"(?<![\d/])(?P<n>\d{1,6})\s*/\s*(?P<y>(?:19|20)\d\d)\s*(?:ஆம்\s*)?(?:ஆவண|பத்திர)",
    ):
        for m in re.finditer(pattern, text):
            group = powers if of_a_power(m.start(), m.end()) else found
            group.append(f"{m['n']}/{m['y']}")
    return _unique(found), goes_on, _unique(powers)


def find_details(text):
    """Returns the work list fields found, and notes for the person."""
    text = GAP.sub(_shorter, re.sub(r"[ \u00a0]", " ", text))
    folded = text.translate(SHORT)
    notes, out = [], {}

    tps = _unique(
        f"TP/{a}/{b}"
        for a, b in re.findall(r"\bTP\s*/\s*(\d{6,12})\s*/\s*(20\d\d)\b", text, re.I)
    )
    out["tp"] = tps[0] if tps else ""
    if len(tps) > 1:
        notes.append("More than one TP No. in this file: " + ", ".join(tps[:5]) + ".")
    out["nature"] = _nature(text) or _tamil_nature(folded)

    registered = re.search(
        r"(?im)^[^\w\n]*(?:registered|registration)\s+(?:document\s+)?(?:no|number)\b\.?\s*"
        r"[:\-]?\s*(\d{1,6})\s*(?:/|of)\s*(?:the\s+year\s+)?((?:19|20)\d\d)\b",
        text,
    )
    out["regno"] = f"{registered[1]}/{registered[2]}" if registered else ""
    earlier, goes_on, powers = _earlier(folded)
    # A deed that ends or corrects a power is about that very document.
    about = r"(?:cancel|revo[ck]|rectif)\w*(?:\s*(?:deed|of|the|general|special)){0,5}\s*power|ரத்து|திருத்த"
    if out["nature"] in ("Cancellation", "Rectification", "Power of Attorney") and re.search(about, folded, re.I):
        earlier, powers = _unique(earlier + powers), []
    powers = [n for n in powers if n not in earlier and n != out["regno"]]
    if powers:
        listed = ", ".join(powers[:5])
        notes.append(f"Left out, because it seems to be a power of attorney and no title: {listed}.")
    out["pr"] = ", ".join(n for n in earlier if n != out["regno"])
    if goes_on:
        notes.append("The list of the earlier documents may go on, so check it.")
    refusal = re.search(r"\bRFL\s*/\s*([A-Za-z ]+?)\s*/\s*(\d+)\s*/\s*(20\d\d)\b", text)
    out["refusal"] = f"RFL/{refusal[1]}/{refusal[2]}/{refusal[3]}" if refusal else ""

    # The place and the area come from the schedule alone. The rest of a deed names other
    # places too: the homes of the parties and what they owned before.
    schedule = _schedule(text)
    in_schedule = bool("".join(schedule).strip())
    others = [n for n in _joined(text.split("\n")) if not PERSON.search(n.translate(SHORT))]
    if in_schedule:
        labelled = prose = _only_this_property("\n".join(_joined(schedule)))
    else:
        labelled = _only_this_property("\n".join(others))
        prose = _only_this_property(
            "\n".join(n for n in others if PROPERTY.search(n.translate(SHORT)))
        )
    joined, last = [], 0
    for match in APART.finditer(prose.translate(SHORT)):
        joined += [prose[last : match.end(1)], "/"]
        last = match.end()
    prose = "".join(joined) + prose[last:]
    folded = prose.translate(SHORT)
    if sum(bool(PROPERTY.search(part)) for part in ITEM.split(folded)[1:]) > 1:
        notes.append("This file has more than one property, so check every value.")

    def choose(name, title, values, unclear=()):
        """The first value, unless only a part of it was understood."""
        values = _unique(values)
        if values and values[0] in unclear:
            text = unclear[values[0]]
            notes.append(f"The {title} is not clear, so it was left empty: “…{text}…”.")
            out[name] = ""
            return
        if len(values) > 1:
            listed = ", ".join(values[:8]) + (" …" if len(values) > 8 else "")
            notes.append(f"More than one {title} in this file, so check it: {listed}.")
        # Outside a schedule nothing tells which one belongs to the property.
        out[name] = values[0] if values and (in_schedule or len(values) == 1) else ""

    def check(name, title, places):
        """A note when words that are not known stand beside the value, if it has none yet."""
        if any(title in note for note in notes):
            return
        # Two numbers with a "/" between them: "45/2 / 45/3".
        twice = r"\d\s?/\s?\w+\s+/\s*\w+(?:/\w+)?|(?:/\s?\w+\s?){3}"
        found = re.search(twice, out[name]) if name != "extent" else None
        words = found[0] if found else ""
        if name == "extent":
            for start, end in places.get(out[name], [])[:5]:
                between = SAME.match(folded, end)
                second = between and re.compile(AREA, re.I).match(folded, between.end())
                if second:
                    sizes = [_square_metres(folded[start:end]), _square_metres(second[0])]
                    if not all(sizes) or abs(sizes[0] - sizes[1]) > 0.03 * max(sizes):
                        both = _clean(prose[start : second.end()])
                        notes.append(f"The extent is there in two units that may not agree, so check it: “{both}”.")
                        return
        for value, spots in places.items():
            if out[name] and value in out[name]:
                for start, end in spots[:5]:
                    words = words or unknown_beside(folded, prose, start, end, number=name != "extent")
        if words:
            words = re.sub(r"\s+", " ", words)[:30].strip()
            notes.append(f"The words beside the {title} were not understood, so check it: “{words}”.")

    office = r"(?:registration|revenue|guideline)\s+village(?:\s+name)?"
    choose(
        "village",
        "village",
        _labels(labelled, rf"{office}|village(?:\s+name)?")
        or _labels(labelled, r"கிராமம்(?:\s*பெயர்)?")
        or _villages(prose)
        + [
            prose[m.start(1) : m.end(1)]
            for m in re.finditer(
                r"(?<![^\s,])([^\s,.:;\d]{3,30})\s+கிராம(?:ம்|த்தில்)", folded
            )
            if m[1] not in NOT_A_VILLAGE
        ]
        or _labels("\n".join(others), office),
    )
    side = r"(?:\s(?i:east|west|north|south|extension))?"
    nagars = _names(rf"{AREA_NAME}{side}(?!\s+(?i:village|taluk|district))", prose, ROAD)
    nagars += _tamil_places(folded, prose, "நகர்")
    streets = (
        _labels(labelled, r"street(?:\s+name)?|தெரு(?:வின்)?(?:\s*பெயர்)?")
        or _names(ROAD, prose) + _tamil_places(folded, prose, "தெரு|சாலை|வீதி")
    )
    nagars = [n for n in nagars if not any(n.lower() in s.lower() for s in streets)]
    choose("street", "street", streets)
    choose("street2", "area name", nagars)

    town = rf"(?:\bT\.?\s*S\.?|\btown\s+survey){NO}|(?:நகர|டவுன்)\s*(?:சர்வெ|(?:நில\s*)?அளவை){TA_NO}"
    # "S.No. 5" is often just a serial number, so that short form needs a "/".
    survey = (
        rf"(?:\bR\.?\s*S\.?|\bS\.?\s*F\.?|(?<!town )\b(?:re-?\s?)?survey){NO}"
        rf"|(?<!T\.)(?<!T\. )(?<!T)\bS\.?{NO}(?=\s*[:\-]?\s*\d+\s?/)"
        rf"|(?:(?<=old )|(?<=new ))s\.\s?{NO}"
        rf"|(?<!நகர )(?<!டவுன் )(?:சர்வெ|நில\s*அளவை|புல|(?<!ந\.)ச\.){TA_NO}|க\.\s?ச\."
    )
    extents, built, unclear, total, shares, places = _areas(prose)
    # After another number, "S.No. 46" without a "/" is one too.
    alone = rf"\s*(?:[,&]|\band\b)?\s*(?:others\b|etc\b|பிற|முதலிய)|\s*(?:[,;&]|\band\b)\s*(?:and\s+)?\bS\.?{NO}\s*\d+\b(?!\s?/)"
    for name, title, label, more in [
        ("ts", "T.S. No.", town, "(?!)"),
        ("sno", "Survey No.", survey, alone),
    ]:
        best, others, goes_on, note, beside = _surveys(label, prose, more)
        # "S.No. 45/2, 10 cents and 45/3, 20 cents"
        later = name == "sno" and re.search(rf"{UNIT}\s*\)?{GOES_ON}\d+\s?/\s?\d", prose, re.I)
        if best and later and not note:
            note = "The list of the %s may go on, so check it."
        if total:  # and that is the land of all these numbers
            best = [", ".join(best)] if best else []
        choose(name, title, best + others, goes_on)
        if note and not (out.get("ts") and note.startswith("Only an old") and name == "sno"):
            notes.append(note % title)
        check(name, title, beside)
        if out[name] and not any(title in n for n in notes):
            note = _elsewhere(folded, out[name], best + others)
            notes += [note % title] if note else []
        elif name == "sno" and not best and not out.get("ts") and re.search(SUB_DIVISION, folded, re.I):
            notes.append(f"This file names a sub-division, but no {title} was found.")
        if not out[name] and not any(title in n for n in notes):
            bare = "" if name == "ts" else rf"|(?<!T\.)(?<!T\. )(?<!T)\bS\.?{NO}"
            left = re.search(
                rf"(?:{label}{bare})[ ]*[:\-]?[ ]*\d[\w/-]*"
                rf"(?:\([^()\n]{{0,30}}\))?(?:[ ]*(?:,|&|\band\b|மற்றும்)[ ]*\d[\w/-]*(?![\w/.½¼¾-]|\s*{UNIT})){{0,9}}",
                folded,
                re.I,
            )
            if left:
                serial = re.search(rf"\bS\.?{NO}[ ]*[:\-]?[ ]*\d+(?![\w/-])", left[0], re.I)
                why = "it may be a serial number" if serial else f"the {title} is not clear"
                found = prose[left.start() : left.end()]
                notes.append(f"“{found}” was left out, because {why}. Check it.")
    choose("extent", "extent", extents, unclear)
    if (
        out["extent"]
        and out["extent"] not in shares
        and _is_shared(folded, text.translate(SHORT))
    ):
        notes.append("Only a share of this land is dealt with, so check the extent.")
    check("extent", "extent", places)
    choose("built", "built-up area", built, unclear)
    out["floor"], flats, goes_on = _floor(prose)
    if goes_on:
        notes.append("The list of the flats may go on, so check it.")
    if flats:
        notes.append("There are more flats in this file: " + ", ".join(flats[:8]) + ".")
    name = _label(labelled, r"(?:apartment|building|project)(?:\s+name)?")
    out["ref"] = "" if re.search(AREA, name, re.I) else name
    if not in_schedule and any(out[n] for n in ("village", "street", "ts", "sno", "extent")):
        notes.append(
            "No schedule of property was found. The place and the extent come from the"
            " rest of the text, so check them."
        )
    out["remark"] = re.sub(r"[ \t]+", " ", "\n".join(schedule)).strip()[:1000]
    return {key: value for key, value in out.items() if value}, notes
