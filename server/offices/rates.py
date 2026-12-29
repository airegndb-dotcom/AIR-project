"""Building rate schedules, which an administrator enters when a new order comes out.

The first schedule is built in (inspection.BUILT_IN). Later ones are in the database.
Only published ones are used. The date of inspection decides which: inspection.choose().
"""

import re
from datetime import date, timedelta

from .inspection import BUILT_IN, TYPES, choose
from .models import RateSchedule

HOOK = "window.__rateSchedules"  # read by src/building-inspection.html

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
RATE = re.compile("[1-9][0-9]{0,5}")


def published():
    """Every schedule in use, the earliest first."""
    saved = RateSchedule.objects.filter(published_at__isnull=False)
    saved = saved.select_related("published_by")
    return sorted([BUILT_IN, *saved], key=lambda s: s.start)


def period(s):
    return f"{s.start:%d.%m.%Y} to {s.end:%d.%m.%Y}"


def for_page():
    """The published schedules as the inspection page reads them. It has the first."""
    return [
        {
            "from": s.start.isoformat(),
            "to": s.end.isoformat(),
            "ref": s.reference,
            "rates": s.rates,
        }
        for s in published()
        if s is not BUILT_IN
    ]


def _others(s):
    return [p for p in published() if p is BUILT_IN or p.pk != s.pk]


def previous(s):
    """The schedule that this one is compared with."""
    return choose(_others(s), s.start - timedelta(days=1))


def overlapping(s):
    return next((p for p in _others(s) if p.start <= s.end and s.start <= p.end), None)


def gap(s):
    """The days before this schedule that no rates cover, as text."""
    before = previous(s)
    first, last = before.end + timedelta(days=1), s.start - timedelta(days=1)
    return f"{first:%d.%m.%Y} to {last:%d.%m.%Y}" if first <= last else ""


def problem(s):
    """Why a draft cannot be published, or nothing."""
    clash = overlapping(s)
    if clash:
        return f"These days overlap the published rates for {period(clash)}."
    if not s.reference:
        return "Enter the order that these rates come from, then publish."
    return ""


def new_draft(user):
    """A copy of the latest rates, for the year that follows them."""
    latest = published()[-1]
    start = latest.end + timedelta(days=1)
    try:
        next_year = start.replace(year=start.year + 1)
    except ValueError:  # 29 February
        next_year = date(start.year + 1, 3, 1)
    return RateSchedule.objects.create(
        start=start,
        end=next_year - timedelta(days=1),
        rates=latest.rates,
        created_by=user,
    )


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
                text = post.get(name, "").strip()
                good = RATE.fullmatch(text)
                row.append(int(text) if good else text[:20])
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
