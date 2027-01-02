"""Building rate schedules, which an administrator enters when a new order comes out.

The first schedule is built in (inspection.BUILT_IN). Later ones are in the database.
Only published ones are used. The date of inspection decides which: inspection.choose().
"""

from datetime import date, timedelta

from . import amounts
from .inspection import BUILT_IN, TYPES, choose
from .models import RateSchedule

HOOK = "window.__rateHistory"  # read by src/building-inspection.html

# Names as on the page. tests/test_rates.py compares them with it.
PLACES = (
    "Chennai & other Corporations",
    "Within all Municipal Limits",
    "Other locations",
)
_LB = (
    "A · Load bearing – TW",
    "A1 · Load bearing – CW",
    "B · Load bearing Pt mud mortar – TW",
    "B1 · Load bearing Pt mud mortar – CW",
    "C · Load bearing mud mortar – CW",
    "D · Load bearing Pt wood – Pt steel",
    "D1 · Load bearing – steel",
)
NAMES = {
    "rcc": (
        "Independent – RCC roof",
        (
            *_LB,
            "E · RCC framed – TW",
            "E1 · RCC framed – CW",
            "E2 · RCC framed – steel",
            "E3 · RCC framed Pt wood Pt steel",
        ),
    ),
    "madras": ("Independent – Madras terrace roof", _LB),
    "mangalore": ("Independent – Mangalore tiled roof", _LB),
    "acsheet": ("Independent – AC sheet roof", _LB),
    "metal": ("Independent – Metal sheet roof", _LB),
    "lig": ("Flat – LIG / MIG apartment", ("Super built-up area",)),
    "hig": ("Flat – HIG / Elite / Luxury apartment", ("Super built-up area",)),
    "godown": (
        "Godown",
        (
            "AC-F · AC sheet – frame str with steel truss",
            "AC-L · AC sheet – load bearing with steel truss",
            "MS-F · Metal sheet – frame str with steel truss",
            "MS-L · Metal sheet – load bearing with steel truss",
        ),
    ),
}
COUNT = sum(len(classes) for _, classes in NAMES.values()) * len(PLACES)
MAX_RATE = 999999


MAX_YEARS = 2
MOST = 10  # rates named in one warning
TOO_LONG = f"The period is longer than {MAX_YEARS} years. Please check the last day."


def saved():
    """Every schedule that was ever published, also those withdrawn."""
    return RateSchedule.objects.filter(published_at__isnull=False).select_related(
        "published_by", "withdrawn_by"
    )


def published():
    """Every schedule in use, the earliest first."""
    return sorted([BUILT_IN, *saved().filter(withdrawn_at=None)], key=lambda s: s.start)


def draft():
    return RateSchedule.objects.filter(published_at=None, withdrawn_at=None).first()


def discarded():
    """Drafts that were discarded. They were never used."""
    rows = RateSchedule.objects.filter(published_at=None, withdrawn_at__isnull=False)
    return list(rows.select_related("withdrawn_by"))


def withdrawn():
    return list(saved().filter(withdrawn_at__isnull=False))


def period(s):
    return f"{s.start:%d-%m-%Y} to {s.end:%d-%m-%Y}"


def key(s):
    """What an inspection keeps to show which schedule it was saved with."""
    return f"{s.start.isoformat()}#{s.pk}"


def named(data, schedules):
    """The schedule that an inspection says it was saved with, or None."""
    # For a short time inspections kept the first day only, like the page says.
    kept = data.get("rates")
    return next((s for s in schedules if kept in (key(s), key(s)[:10])), None)


def for_page():
    """The schedules as the inspection page reads them. It has the built-in one itself."""
    return [
        {
            "key": key(s),
            "from": s.start.isoformat(),
            "to": s.end.isoformat(),
            "ref": s.reference,
            "withdrawn": s.withdrawn_at is not None,
            "rates": s.rates,
        }
        for s in saved()
    ]


def _others(s):
    return [p for p in published() if p is BUILT_IN or p.pk != s.pk]


def previous(s):
    """The schedule that this one is compared with."""
    return choose(_others(s), s.start - timedelta(days=1))


def without(s):
    """The schedule that its days would use if this one were withdrawn."""
    return choose(_others(s), s.start)


def overlapping(s):
    return next((p for p in _others(s) if p.start <= s.end and s.start <= p.end), None)


def clash_words(clash):
    # The built-in rates are always there, so they cannot be withdrawn.
    what = "." if clash is BUILT_IN else ", or withdraw those rates first."
    return (
        f"These days overlap the published rates for {period(clash)}. "
        f"Change the days{what}"
    )


def last_day(start, years=1):
    """The last day of a period of so many years."""
    try:
        after = start.replace(year=start.year + years)
    except ValueError:  # 29 February
        after = date(start.year + years, 3, 1)
    return after - timedelta(days=1)


def too_long(start, end):
    return end > last_day(start, MAX_YEARS)


def _jumps(types):
    """Rates that change by more than half, which is often a slip of a digit."""
    found = [
        f"{t['title']}, {row['label']}, {cell['place']}: ₹ {cell['old']} → ₹ {cell['rate']}"
        for t in types
        for row in t["rows"]
        for cell in row["cells"]
        if abs(cell["change"]) * 2 > cell["old"]
    ]
    if not found:
        return []
    more = [f"and {len(found) - MOST} more"] if len(found) > MOST else []
    title = "More than 50% different from before. Please check for a wrong digit:"
    return ["\n".join([title, *found[:MOST], *more])]


def warnings(s, types):
    """What to look at once more before publishing. types: its table()."""
    found = _jumps(types)
    if s.end != last_day(s.start):
        days = (s.end - s.start).days + 1
        found.append(
            f"The period is not one year: it has {days} days. One year from the first "
            f"day would end on {last_day(s.start):%d-%m-%Y}. Please check the last day."
        )
    others = _others(s)
    before = [p.end for p in others if p.end < s.start]
    after = [p.start for p in others if p.start > s.end]
    day = timedelta(days=1)
    if before and max(before) + day < s.start:
        found.append(_gap(max(before) + day, s.start - day, "the earlier rates"))
    if after and s.end + day < min(after):
        found.append(_gap(s.end + day, min(after) - day, "the rates below"))
    return found


def _gap(first, last, used):
    days = f"{first:%d-%m-%Y} to {last:%d-%m-%Y}"
    return f"No rates cover {days}. Inspections on those days use {used}, with a warning."


def problem(s):
    """Why a draft cannot be published, or nothing."""
    clash = overlapping(s)
    if clash:
        return clash_words(clash)
    if too_long(s.start, s.end):
        return TOO_LONG
    if not s.reference:
        return "Enter the order that these rates come from, then publish."
    return ""


def unsaved_draft(user, source=None):
    """A copy of the latest rates, for the year that follows them.

    source: earlier rates to correct. Then the period and the order are copied too.
    """
    latest = published()[-1]
    start = latest.end + timedelta(days=1)
    if source:
        details = {n: getattr(source, n) for n in ("start", "end", "reference", "rates")}
    else:
        details = {"start": start, "end": last_day(start), "rates": latest.rates}
    return RateSchedule(created_by=user, **details)


def new_draft(user, source=None):
    draft = unsaved_draft(user, source)
    draft.save()
    return draft


def _name(kind, place, cls):
    return f"{kind}-{place}-{cls}"


def read(post):
    """The rates typed in the table, and the names of the boxes that are not right."""
    typed, wrong = {}, set()
    for kind, (depreciation, _, _) in TYPES.items():
        typed[kind] = [[], [], []]
        for place, row in enumerate(typed[kind]):
            for cls in range(len(depreciation)):
                name = _name(kind, place, cls)
                text = post.get(name, "")
                rate = amounts.read(text)
                good = rate is not None and not rate % 1 and 1 <= rate <= MAX_RATE
                row.append(int(rate) if good else text)
                if not good:
                    wrong.add(name)
    return typed, wrong


def table(rates, before=None, wrong=()):
    """The rates for a template: types, then classes, then places."""
    types = []
    for kind, (title, classes) in NAMES.items():
        rows = []
        for cls, label in enumerate(classes):
            row = []
            for place, where in enumerate(PLACES):
                name = _name(kind, place, cls)
                cell = {"name": name, "place": where, "rate": rates[kind][place][cls]}
                cell["wrong"] = name in wrong
                if before:
                    old = cell["old"] = before[kind][place][cls]
                    if not cell["wrong"]:
                        cell["change"] = cell["rate"] - old
                        cell["note"] = note(cell["rate"], old)
                row.append(cell)
            rows.append({"label": label, "cells": row})
        types.append({"title": title, "rows": rows})
    return types


def cells(types):
    return (cell for t in types for row in t["rows"] for cell in row["cells"])


def note(new, old):
    """The change in rupees and percent. static/app.js writes the same while typing."""
    if new == old:
        return "No change"
    sign = "+" if new > old else "−"
    # Whole numbers, so that a half rounds up here and in the browser.
    tenths = (abs(new - old) * 2000 + old) // (2 * old)
    return f"{sign}₹ {abs(new - old)} ({sign}{tenths // 10}.{tenths % 10}%)"
