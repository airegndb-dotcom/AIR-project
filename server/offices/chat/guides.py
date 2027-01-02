"""What the assistant may answer from, and the guide pages that its links open.

Nothing is written twice. The words come from the guides in this repository, the rules from
the constants that the calculations use, and the rates from what is published. A test fails
when a file or a heading is missing.
"""

import math
import re
from datetime import date
from functools import lru_cache
from typing import NamedTuple

from django.conf import settings
from django.urls import reverse
from django.utils import timezone
from django.utils.html import conditional_escape, format_html, format_html_join
from django.utils.safestring import mark_safe

from .. import heirs, inspection, lease, rates

ROOT = settings.BASE_DIR.parent
USER_GUIDE = ROOT / "docs/USER_GUIDE.md"
README = settings.BASE_DIR / "README.md"
# Headings of the README that are of use to the office, and their titles here.
# The other chapters are for administrators and developers.
FROM_README = {
    "What it does": "Who may do what",
    "What is saved, and who sees it": "What is saved, and who sees it",
}
# A paragraph that names a file or a command of the program is for developers.
FOR_DEVELOPERS = re.compile(r"`[^`]*(?:[/_]|\.\w+)[^`]*`|\]\([^)]*\)")

ABOUT_ITSELF = "how-the-office-assistant"  # not shown where there is none
# Sections of one search, their letters, and those of one section
FOUND, LETTERS, LONGEST = 4, 6000, 3500


class Section(NamedTuple):
    id: str
    title: str
    text: str
    url: str


def _slug(title):
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50].strip("-")


def _headings(path):
    """{heading: text up to the next heading} of a Markdown file."""
    text = path.read_text("utf-8")
    parts = re.split(r"(?m)^#{1,4} +(.+)$", text)
    return {
        title.strip(): body.strip() for title, body in zip(parts[1::2], parts[2::2])
    }


def _for_users(text):
    parts = re.split(r"\n\s*\n", text)
    return "\n\n".join(p for p in parts if not FOR_DEVELOPERS.search(p))


# Names as on the inspection page. A test compares them with it.
NATURES = {
    "sale": "Sale deed",
    "setfam": "Settlement – Family member",
    "setnon": "Settlement – Non family member",
    "relfam": "Release – Family member",
    "relnon": "Release – Non family member",
    "partfam": "Partition – Family member",
    "partnon": "Partition – Non family member",
    "poanon": "Power of attorney – Non family member",
}


SLAB_YEARS = (29, 30, 100)  # one of each slab


def _lease_rules():
    percent = lease.percent
    names = ("Less than 30 years", "30 years to 99 years, both included", "More than 99 years")
    slabs = "\n".join(
        f"- {name}: stamp duty {percent(rate)}%. The application calls this “{called}”."
        for name, (called, rate) in zip(names, map(lease.slab, SLAB_YEARS))
    )
    paid = ", ".join(
        kind for kind, _ in lease.PAYMENT_TYPES if kind != lease.REVERSE_GUARANTEE
    )
    guarantee = percent(lease.BANK_GUARANTEE_RATE)
    return (
        f"Stamp duty is a part of the grand total, by the term of the lease:\n\n{slabs}\n\n"
        "The registration fee is 1% of the grand total, and at most "
        f"{lease.inr(lease.REGISTRATION_FEE_CAP)}. Stamp duty has no upper limit.\n\n"
        "The grand total is the rent for the whole term, parking, maintenance, service tax, "
        f"and what the lessee pays the lessor: {paid}. A bank guarantee that the lessor gives "
        "the lessee is not in the grand total.\n\n"
        f"A bank guarantee has its own stamp duty of {guarantee}%, in both directions.\n\n"
        f"{lease.HOW_RENT} {lease.HOW_TAX} Both the start date and the end date count. "
        "Parking and maintenance count whole months only. The rent increase is added at the "
        "start of a lease year.\n\n"
        "Total payable = stamp duty − stamp already paid + registration fee + stamp duty on "
        "bank guarantees."
    )


def _nature_rules():
    lines = "\n".join(
        f"- {NATURES[key]}: stamp duty {stamp}%, registration fee {fee}%"
        for key, (stamp, fee) in inspection.NATURES.items()
    )
    return (
        f"These percentages are used on the inspection page:\n\n{lines}\n\n"
        "A lease has other rules, see Lease rules."
    )


def _building_rules():
    titles = {kind: title for kind, (title, _) in rates.NAMES.items()}
    wear = []
    for kind, (percents, _, _) in inspection.TYPES.items():
        classes = [name.split(" · ")[0] for name in rates.NAMES[kind][1]]
        each = ", ".join(f"{c} {p:g}%" for c, p in zip(classes, percents))
        wear.append(f"- {titles[kind]}: {each}")
    carpet = "\n".join(
        f"- {titles[kind]}: carpet area × {factor:g}"
        for kind, (_, factor, _) in inspection.TYPES.items()
        if factor
    )
    return (
        "Building value = area × rate for each sq. ft × (1 − depreciation ÷ 100) raised to "
        "the age in years. Each part of the building is worked out on its own and then "
        "added.\n\nDepreciation for each year of age, by class:\n\n"
        + "\n".join(wear)
        + "\n\n"
        "The area of a flat is the super built-up area. When only the carpet area is known, "
        f"it is raised:\n\n{carpet}\n\n"
        "Land value = extent × guideline value. For a share, both values are multiplied by "
        "the share.\n\nThe date of inspection decides which building rates are used. A date "
        "that no published rates cover uses the rates before it. A date before the first "
        "published rates uses the first ones. The page shows a warning in both cases."
    )


def _heir_rules():
    laws = "\n".join(f"- {name}" for name in heirs.LAWS.values())
    return (
        f"The Legal Heir Flow Chart works out shares under one of these laws:\n\n{laws}\n\n"
        "The shares depend on the whole family, so enter the family in the chart. Do not "
        "work a share out by hand.\n\n"
        "A child who died is treated as having died before the owner. When a person died "
        "after the owner, the shares can be different: ask a lawyer.\n\n"
        "The shares are general guidance and not legal advice."
    )


RULES = {
    "Lease rules: stamp duty, registration fee and grand total": _lease_rules,
    "Stamp duty and registration fee by nature of document": _nature_rules,
    "Building value rules: depreciation, area and share": _building_rules,
    "Legal heir rules: which laws": _heir_rules,
}


@lru_cache(maxsize=1)
def written():
    """The sections that only change with a new version of the application, by group."""

    def group(prefix, items):
        return [
            Section(f"{prefix}-{_slug(t)}", t, text, f"{page}#{prefix}-{_slug(t)}")
            for t, text in items
        ]

    page = reverse("guide")
    guide = list(_headings(USER_GUIDE).items())[1:]  # the first one is the title
    readme = _headings(README)
    more = [(new, _for_users(readme[old])) for old, new in FROM_README.items()]
    return {
        "How to": group("how", guide),
        "Rules": group("rule", ((title, make()) for title, make in RULES.items())),
        "More details": group("more", more),
    }


def fixed():
    return [section for group in written().values() for section in group]


def contents():
    """The titles for the instructions. The same for everyone until a new version."""
    return "\n".join(f"- {s.title}" for s in fixed())


def _in_time(schedule, schedules, day):
    text = f"For inspections from {rates.period(schedule)}."
    if day < schedule.start:
        text += (
            f" {day:%d.%m.%Y} is before the first published rates. The application uses these "
            "first rates for it and shows a warning. It does not know the rates of that time."
        )
    elif day > schedule.end:
        later = any(s.start > schedule.end for s in schedules)
        text += (
            f" No rates are published for {day:%d.%m.%Y}. "
            + ("" if later else "This period is over and no later rates are published. ")
            + "The application uses these rates, the last ones before it, and shows a warning."
        )
    return text


def rate_sections(day=None):
    """The published building rates for a day, one section for each kind of building."""
    schedules, day = rates.published(), day or timezone.localdate()
    s = inspection.choose(schedules, day)
    number = getattr(s, "pk", 0)
    page = (
        reverse("guide_rates_of", args=[number]) if number else reverse("guide_rates")
    )
    when, found = _in_time(s, schedules, day), []
    order = f" Order: {s.reference}." if s.reference else ""
    for place, kind in enumerate(rates.table(s.rates), 1):
        rows = "\n".join(
            f"- Class {row['label']}: "
            + "; ".join(f"{c['place']} ₹ {c['rate']}" for c in row["cells"])
            for row in kind["rows"]
        )
        found.append(
            Section(
                f"rates-{number}-{place}",
                f"Building rates {rates.period(s)}: {kind['title']}",
                f"{when}{order} Rates in rupees for each sq. ft, before depreciation:\n\n{rows}",
                f"{page}#rates-{place}",
            )
        )
    return found


def schedule(number):
    """The published rates that a link names, or None."""
    for s in rates.published():
        if getattr(s, "pk", 0) == number:
            return s
    return None


# ---- Search ----

_COMMON = set(
    "a an and are as at be by can do does for from get how i if in is it me my not of on or "
    "please that the there this to we what when where which who why will with you".split()
)


# The same thing in other words, each with the words that the guide uses for it.
_SAME = {
    "approval authorise authorize sanction confirm": "approve",
    "permission role right allow access": "may officer staff viewer",
    "unlock unapprove": "reopen",
    "remove erase": "delete",
    "modify amend update": "change edit",
    "signin login logon": "signing password",
    "logout signout": "sign",
    "legatee heirship succession": "heir",
    "charge": "fee",
    "tax": "duty",
    "scan pdf photo": "upload",
    "audit log": "history",
}
# Tamil words by their beginning, because the endings change. The guide is in English.
_TAMIL = {
    "குத்தகை": "lease",
    "முத்திரை": "stamp duty",
    "தீர்வை": "duty",
    "பதிவுக்": "registration fee",
    "பதிவு": "registration",
    "கட்டணம்": "fee",
    "வாரிசு": "heir",
    "பங்கு": "share",
    "கட்டிட": "building",
    "கட்டட": "building",
    "மதிப்பு": "value",
    "வழிகாட்டி": "guideline",
    "தேய்மான": "depreciation",
    "விகித": "rate",
    "ஆய்வு": "inspection",
    "கடவுச்சொல்": "password",
    "உள்நுழை": "signing password",
    "சேமி": "save",
    "ஒப்புதல்": "approve",
    "அங்கீகாரம்": "approve",
    "அங்கீகரி": "approve",
    "பூட்ட": "lock approve",
    "அனுமதி": "may officer staff viewer",
    "அலுவலர்": "officer",
    "நீக்க": "delete",
    "மாற்ற": "change",
    "வரலாறு": "history",
    "அறிக்கை": "report",
    "டோக்கன்": "token",
    "இலக்கு": "target",
    "மொழிபெயர்": "translate",
    "அச்சு": "print",
    "ஆவண": "document",
    "வாடகை": "rent",
}


def _stems(text):
    """What is looked for: {word: the words that count as it}."""
    same = {_words(w)[0]: _words(new) for old, new in _SAME.items() for w in old.split()}
    wanted = {w: {w, *same.get(w, ())} for w in _words(text)}
    for word in re.findall(r"[\u0b80-\u0bff]+", text):
        for start, english in _TAMIL.items():
            if word.startswith(start):
                wanted[word] = set(_words(english))
                break
    return wanted


def _words(text):
    found = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in _COMMON:
            continue
        for end in ("ing", "ed", "es", "s"):
            if word.endswith(end) and len(word) - len(end) >= 3:
                word = word[: -len(end)]
                break
        found.append(word.removesuffix("e"))
    return found


def search(words, day=None):
    """The sections that fit best, the best first."""
    wanted = _stems(words)
    sections = fixed() + rate_sections(day)
    texts = [(set(_words(s.title)), _words(s.text)) for s in sections]
    spread = {
        w: sum(w in title or w in body for title, body in texts)
        for same in wanted.values()
        for w in same
    }

    def points(word, title, body):
        if not spread[word]:
            return 0
        rare = math.log(1 + len(sections) / spread[word])
        return rare * (3 * (word in title) + math.log(1 + body.count(word)))

    scored = []
    for section, (title, body) in zip(sections, texts):
        # Of words that mean the same, the one that fits best counts.
        score = sum(max(points(w, title, body) for w in same) for same in wanted.values())
        if score:
            scored.append((score, section))
    scored.sort(key=lambda x: -x[0])
    found, left = [], LETTERS
    for score, section in scored[:FOUND]:
        if score < scored[0][0] / 4 or left < 300:
            break
        text = section.text
        if len(text) > min(LONGEST, left):
            text = text[: min(LONGEST, left)].rsplit("\n", 1)[0] + "\n(shortened)"
        left -= len(text)
        found.append(section._replace(text=text))
    return found


def day_from(text):
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


# ---- The guide page ----


def _inline(text):
    """Bold and names from the program. Everything else is shown as it is."""
    parts = re.split(r"\*\*(.+?)\*\*|`([^`]+)`", " ".join(text.split()))
    out = []
    for i in range(0, len(parts), 3):
        out.append(conditional_escape(parts[i]))
        if i + 2 < len(parts):
            bold, code = parts[i + 1], parts[i + 2]
            out.append(format_html("<b>{}</b>", bold or code))
    return mark_safe("".join(out))  # noqa: S308, each part is escaped above


def _items(tag, start, block):
    items = re.split(start, "\n" + block)[1:]
    inner = format_html_join("", "<li>{}</li>", ((_inline(i),) for i in items))
    return format_html("<{0}>{1}</{0}>", tag, inner)


def _cells(row):
    return [c.strip() for c in row.strip().strip("|").split("|")]


def _table(block):
    first, _, *rows = block.splitlines()
    names = _cells(first)
    head = format_html_join("", "<th>{}</th>", ((n,) for n in names))
    body = format_html_join(
        "",
        "<tr>{}</tr>",
        (
            (
                format_html_join(
                    "",
                    '<td data-label="{}"{}>{}</td>',
                    (
                        (n, mark_safe(' class="lead"') if not i else "", _inline(c))
                        for i, (n, c) in enumerate(zip(names, _cells(row)))
                    ),
                ),
            )
            for row in rows
        ),
    )
    return format_html(
        '<table class="list"><thead><tr>{}</tr></thead><tbody>{}</tbody></table>',
        head,
        body,
    )


def as_html(text):
    """The few forms that the guides use: paragraphs, lists and tables."""
    out = []
    # A list can follow its introduction without an empty line.
    text = re.sub(r"(?m)^(?!- |\d+\. |  |\|)(.+)\n(?=- |1\. )", r"\1\n\n", text)
    for block in re.split(r"\n\s*\n", text):
        if block.startswith("- "):
            out.append(_items("ul", r"\n- ", block))
        elif re.match(r"\d+\. ", block):
            out.append(_items("ol", r"\n\d+\. ", block))
        elif block.startswith("|"):
            out.append(_table(block))
        elif block.strip():
            out.append(format_html("<p>{}</p>", _inline(block)))
    return mark_safe("".join(out))  # noqa: S308, each part is escaped above
