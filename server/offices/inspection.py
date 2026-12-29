"""Building inspection value, matching the page in src/building-inspection.html.

check() works a saved inspection out again, in the same order as calc(), shareInfo()
and summary() on the page, so the figures agree to the last digit.
tests/test_inspection.py checks this against entries saved by the page itself.
Change RULES_VERSION whenever a rate or rule below changes.

The rates here are the built-in schedule. Later ones are entered by an administrator
(rates.py) and given to check(). The date of inspection decides which one is used.

Only the details that decide a figure are looked at. The document number, village,
street and descriptions are not checked here.
"""

import math
import re
from datetime import date
from typing import NamedTuple

RULES_VERSION = "inspection-2025-08"
FIGURES = ("area", "value", "land", "total", "comp")
MAX_ROWS = 500
MAX_DIGITS = 64

# Yearly depreciation in %, for each class.
_LB = (1, 1, 1.5, 2, 2, 1.5, 1)
_RCC = (*_LB, 1, 1, 1, 1)

# Type: (depreciation by class, carpet area multiplier for flats, rates by location).
# Locations: Chennai and other Corporations, municipal limits, other locations.
TYPES = {
    "rcc": (
        _RCC,
        None,
        (
            (2130, 1920, 1780, 1620, 1340, 1440, 1480, 2380, 2160, 1730, 1690),
            (1890, 1710, 1570, 1450, 1200, 1290, 1330, 2110, 1920, 1540, 1510),
            (1810, 1640, 1510, 1390, 1160, 1240, 1280, 2020, 1840, 1480, 1450),
        ),
    ),
    "madras": (
        _LB,
        None,
        (
            (1970, 1760, 1610, 1470, 1310, 1330, 1380),
            (1760, 1570, 1440, 1320, 1180, 1190, 1240),
            (1690, 1510, 1380, 1260, 1140, 1150, 1190),
        ),
    ),
    "mangalore": (
        _LB,
        None,
        (
            (1640, 1490, 1370, 1260, 1140, 1160, 1210),
            (1480, 1350, 1240, 1150, 1040, 1060, 1100),
            (1430, 1300, 1200, 1110, 1010, 1030, 1070),
        ),
    ),
    "acsheet": (
        _LB,
        None,
        (
            (1360, 1280, 1180, 1130, 1050, 1080, 1120),
            (1230, 1170, 1080, 1030, 970, 990, 1030),
            (1190, 1130, 1040, 1000, 940, 960, 990),
        ),
    ),
    "metal": (
        _LB,
        None,
        (
            (1380, 1320, 1210, 1070, 1080, 1110, 1150),
            (1260, 1200, 1100, 980, 990, 1010, 1050),
            (1210, 1160, 1070, 950, 960, 980, 1020),
        ),
    ),
    "lig": ((1,), 1.2, ((2180,), (1920,), (1840,))),
    "hig": ((1,), 1.4, ((3230,), (2840,), (2710,))),
    "godown": (
        (1, 1, 1, 1),
        None,
        (
            (1460, 1350, 1510, 1380),
            (1280, 1190, 1320, 1210),
            (1220, 1130, 1260, 1150),
        ),
    ),
}


class Schedule(NamedTuple):
    """The same details as a published models.RateSchedule."""

    start: date
    end: date
    reference: str
    rates: dict


BUILT_IN = Schedule(
    date(2025, 8, 16),
    date(2026, 8, 15),
    "Proc. No. HDO(B)/65325/2001 dated 07.08.2025",
    {name: [list(place) for place in rates] for name, (_, _, rates) in TYPES.items()},
)

BUILDING_TYPES = ("house", "apartment", "godown")
BASES = ("sba", "carpet")
# Nature of document: stamp duty %, registration fee %.
NATURES = {
    "sale": (7, 2),
    "setfam": (1, 1),
    "setnon": (7, 2),
    "relfam": (1, 1),
    "relnon": (7, 1),
    "partfam": (1, 1),
    "partnon": (4, 1),
    "poanon": (1, 1),
}

_NUMBER = re.compile(r"-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_AMOUNT = re.compile(r"[0-9]*\.?[0-9]*")
_WHOLE = re.compile(r"-?[0-9]+")


def _bad(name):
    return ValueError(f"The inspection could not be checked: {name}.")


def _finite(n, name):
    if not math.isfinite(n):
        raise _bad(name)
    return n


def _round(n, name):
    """Math.round: halves go up. Adding 0.5 first would round some numbers wrongly."""
    whole = float(math.floor(_finite(n, name)))
    return whole + 1 if n - whole >= 0.5 else whole


def _get(data, name):
    if name not in data:
        raise _bad(name)
    return data[name]


def _one_of(data, name, allowed):
    value = _get(data, name)
    if not isinstance(value, str) or value not in allowed:
        raise _bad(name)
    return value


def _typed(data, name, pattern=_NUMBER):
    """What was typed in a box: "" or a number written as text."""
    text = _get(data, name)
    if not isinstance(text, str) or len(text) > MAX_DIGITS:
        raise _bad(name)
    if text and not pattern.fullmatch(text):
        raise _bad(name)
    _number(text, name)
    return text


def _number(text, name):
    """parseFloat(text) || 0"""
    return 0.0 if text in ("", ".") else _finite(float(text), name)


def _whole(text):
    """parseInt(text) || 0, which stops at the first character that is not a digit."""
    found = _WHOLE.match(text)
    return float(found[0]) if found else 0.0


def _saved(data, name):
    value = _get(data, name)
    if type(value) not in (int, float):
        raise _bad(name)
    try:
        return _finite(float(value), name)
    except OverflowError:
        raise _bad(name) from None


def _class(row, count):
    """The page keeps a number at first and text once a class has been picked."""
    cls = _get(row, "cls")
    if isinstance(cls, str) and len(cls) <= 2 and re.fullmatch("[0-9]+", cls):
        cls = int(cls)
    if type(cls) is not int or not 0 <= cls < count:
        raise _bad("cls")
    return cls


def choose(schedules, day):
    """rateFor(): the schedule for a date of inspection.

    A date that no schedule covers uses the one before it, and the page warns. An
    inspection without a date uses the built-in one.
    """
    if day is None:
        return BUILT_IN
    started = [s for s in schedules if s.start <= day]
    if started:
        return max(started, key=lambda s: s.start)
    return min(schedules, key=lambda s: s.start)


def _day(data):
    text = data.get("date") or ""
    if not isinstance(text, str):
        raise _bad("date")
    if not text:
        return None
    if not re.fullmatch("[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
        raise _bad("date")
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise _bad("date") from None


def _row(row, loc, rates):
    """calc(): the area counted and the value of one component."""
    if not isinstance(row, dict):
        raise _bad("rows")
    kind = _one_of(row, "type", TYPES)
    depreciation, multiplier, _ = TYPES[kind]
    cls = _class(row, len(depreciation))
    basis = _one_of(row, "basis", BASES)
    years = max(0.0, _number(_typed(row, "age"), "age"))
    area = max(0.0, _number(_typed(row, "area"), "area"))
    rate = rates[kind][loc][cls] * math.pow(1 - depreciation[cls] / 100, years)
    if multiplier and basis == "carpet":
        area = area * multiplier
    return area, _round(area * rate, "area")


def _share(data):
    """shareInfo(): a share that makes no sense counts as the full value."""
    on = _get(data, "share")
    if not isinstance(on, bool):
        raise _bad("share")
    top, bottom = _whole(_typed(data, "sn")), _whole(_typed(data, "sd"))
    if not on or not top or not bottom or top > bottom:
        return 1.0
    return top / bottom


def _fee(short, nature):
    """Compounding fee: the gap to the next 500 rupees, and 500 more if under 200."""
    stamp, registration = NATURES[nature]
    _finite(short * 10, "comp")
    duty = float(math.floor(short * stamp / 100 + 1e-9))
    duty += math.floor(short * registration / 100 + 1e-9)
    fee = (math.floor(duty / 500) + 1.0) * 500 - duty
    return fee + 500 if fee < 200 else fee


def _tidy(n):
    return int(n) if n.is_integer() and abs(n) < 2**53 else n


def check(data, schedules=(BUILT_IN,)):
    """Works out a saved inspection again, with the schedule for its date.

    Returns the figures as they should be, and in "differs" the names of those that
    were saved differently. Raises ValueError if the entry cannot be understood.
    """
    if not isinstance(data, dict):
        raise _bad("entry")
    saved = {name: _saved(data, name) for name in FIGURES}
    loc = _get(data, "loc")
    if type(loc) is not int or loc not in (0, 1, 2):
        raise _bad("loc")
    _one_of(data, "btype", BUILDING_TYPES)
    nature = _one_of(data, "nature", NATURES)
    rows = _get(data, "rows")
    if not isinstance(rows, list) or len(rows) > MAX_ROWS:
        raise _bad("rows")

    rates = choose(schedules, _day(data)).rates
    area = value = 0.0
    for row in rows:
        row_area, row_value = _row(row, loc, rates)
        area += row_area
        value += row_value

    share = _share(data)
    extent = _number(_typed(data, "extent"), "extent")
    guideline = _number(_typed(data, "gv", _AMOUNT), "gv")
    land = _round(_round(extent * guideline, "land") * share, "land")
    building = _round(value * share, "value")

    short = 0.0
    for name, worth in (("dland", land), ("dbldg", building)):
        given = _typed(data, name, _AMOUNT)
        if given:
            short += max(0.0, worth - _number(given, name))
    figures = {
        "area": area,
        "value": value,
        "land": land,
        "total": land + building,
        "comp": _fee(short, nature) if short > 0 else 0.0,
    }
    for name, figure in figures.items():
        _finite(figure, name)
    result = {name: _tidy(figure) for name, figure in figures.items()}
    result["differs"] = [name for name in FIGURES if figures[name] != saved[name]]
    return result
