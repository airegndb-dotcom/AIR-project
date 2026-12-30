"""Legal heirs' shares, matching the Legal Heir tab of src/sheet.html.

The sheet saves only what was typed, so work_out() works the shares out here, in the same
order as lawHindu(), lawMuslim(), lawISA() and lawParsi() on the page. The rules are
copied as they are, also where they look odd: see HANDOVER.md before changing one.
tests/test_heirs.py checks every law against charts shown by the page itself.
Shares are worked out each time a chart is opened and never kept.

A chart that the page could not have saved is refused with a ValueError.
"""

import itertools
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction

from django.utils import timezone

from .lease import group

MAX_SIZE = 1_000_000
MAX_PEOPLE = 500  # sons, daughters, brothers, sisters or wives
TYPED_NUMBERS = {
    "heirBros": "Surviving brothers",
    "heirSis": "Surviving sisters",
    "heirWives": "Wives surviving",
    "heirSons": "Sons",
    "heirDaughters": "Daughters",
}
MAX_HEIRS = 200  # of one kind for one person who died: the sheet's own limit
MAX_GENERATIONS = 50
MAX_DIGITS = 64

LAWS = {
    "hindu": "Hindu / Buddhist / Jain / Sikh — Hindu Succession Act, 1956",
    "muslim": "Muslim (Sunni – Hanafi) — Mohammadan Law (Faraid)",
    "isa": "Christian / Jew / others (not Parsi) — Indian Succession Act, 1925, ss.31–49",
    "parsi": "Parsi — Indian Succession Act, 1925, ss.50–56",
}
MEN = ("Father", "Husband", "Grand Father", "Great Grand Father")
WOMEN = ("Mother", "Wife", "Grand Mother", "Great Grand Mother")
HEIR_LABELS = {
    "wife": "Wife",
    "sons": "Sons",
    "daughters": "Daughters",
    "father": "Father",
    "mother": "Mother",
    "brother": "Brother",
    "sister": "Sister",
}
NOT_CHOSEN = "Select who purchased the property to see the legal heirs' shares."

_NUMBER = re.compile(r"-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_WHOLE = re.compile(r"-?[0-9]+")
_DATE = re.compile(r"[0-9]{4,6}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12][0-9]|3[01])")
# What JavaScript's trim() removes. Python's strip() removes a few others.
_SPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007"
    "\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
)
ZERO, ONE = Fraction(0), Fraction(1)


def _bad(name):
    return ValueError(f"The heir chart could not be understood: {name}.")


# ---- Reading the saved chart ----


def _get(data, name, kind):
    if name not in data or type(data[name]) is not kind:
        raise _bad(name)
    return data[name]


def _one_of(data, name, allowed):
    value = _get(data, name, str)
    if value not in allowed:
        raise _bad(name)
    return value


def _typed(data, name):
    """What was typed in a number box: "" or a number written as text."""
    text = _get(data, name, str)
    if len(text) > MAX_DIGITS or text and not _NUMBER.fullmatch(text):
        raise _bad(name)
    if not math.isfinite(float(text or 0)):
        raise _bad(name)
    return text


def _round(n):
    """Math.round: halves go up. Adding 0.5 first would round some numbers wrongly."""
    whole = math.floor(n)
    return whole + 1 if n - whole >= 0.5 else whole


def _people(n, name, least=0):
    if n > MAX_PEOPLE:
        raise _bad(name)
    return max(least, n)


def _whole(data, name, least=0):
    """parseInt(text) || 0, which stops at the first character that is not a digit."""
    found = _WHOLE.match(_typed(data, name))
    return _people(int(found[0]) if found else 0, name, least)


def _date(data, name):
    text = _get(data, name, str)
    if text and (len(text) > 12 or not _DATE.fullmatch(text)):
        raise _bad(name)
    return text


def _chain(chain, name):
    """A person, then those who stood in for them, for as long as each of them died."""
    if type(chain) is not list or not 1 <= len(chain) <= MAX_GENERATIONS:
        raise _bad(name)
    out = []
    for step in chain:
        if type(step) is not dict:
            raise _bad(name)
        saved = _get(step, "heirs", dict)
        heirs = {kind: _get(saved, kind, int) for kind in HEIR_LABELS}
        if not all(0 <= n <= MAX_HEIRS for n in heirs.values()):
            raise _bad("heirs")
        out.append(
            {
                "died": _get(step, "died", bool),
                "name": _get(step, "name", str),
                "date": _date(step, "dateOfDeath"),
                "heirs": heirs,
            }
        )
    return out


class _Person:
    def __init__(self, label, sex, name, chain, child):
        self.label, self.sex, self.name = label, sex, name
        self.chain, self.child = chain, child
        self.alive = not chain[0]["died"]

    @property
    def count(self):
        """effectiveHeirCount(): the heirs in the last generation that is filled in."""
        count = 1
        for step in self.chain:
            if not step["died"]:
                break
            count = sum(step["heirs"].values())
        return count

    def gone(self):
        """The generations that died, one after the other."""
        return [*itertools.takewhile(lambda step: step["died"], self.chain)]

    def takers(self, law, man):
        """branchRecipients(): those who stand in for a child who died."""
        if len(self.chain) > 1 and self.chain[1]["died"]:
            return self.count
        heirs = self.chain[0]["heirs"]
        widow = self.sex == "M" and (law == "hindu" and man or law == "parsi")
        return heirs["sons"] + heirs["daughters"] + (heirs["wife"] if widow else 0)

    def left_out(self, share):
        """The heirs who take none of it. A widow who takes a part is counted in share."""
        heirs = self.chain[0]["heirs"]
        labels = HEIR_LABELS | ({"wife": "Husband"} if self.sex == "F" else {})
        children = ["sons", "daughters"]
        widow = ["wife"] if share > sum(heirs[k] for k in children) else []
        return [labels[k] for k, n in heirs.items() if n and k not in children + widow]

    def status(self):
        """chainOutcome(): Alive, or who died and how many heirs they left."""
        steps = []
        for step in self.chain:
            if not step["died"]:
                break
            labels = HEIR_LABELS | ({"wife": "Husband"} if self.sex == "F" else {})
            kinds = [f"{labels[k]}:{n}" for k, n in step["heirs"].items() if n]
            count = sum(step["heirs"].values())
            text = f"{step['name']} " if steps and step["name"] else ""
            text += f"Deceased ({_dmy(step['date'])})" if step["date"] else "Deceased"
            text += f" → {count} legal heir{_s(count)}"
            steps.append(text + (f" [{', '.join(kinds)}]" if kinds else ""))
        return " → also died → ".join(steps) or "Alive"


class _Chart:
    def __init__(self, data):
        d = _inner(data)
        f = _get(d, "f", dict)
        self.law = _one_of(f, "heirLaw", LAWS)
        self.owner = _one_of(f, "heirQ1", ("", *MEN, *WOMEN))
        self.man = self.owner not in WOMEN
        self.owner_name = _get(f, "heirPurchaserName", str).strip(_SPACE)
        self.died = _date(f, "heirPurchaserDod")
        self.certificate = _one_of(f, "heirQ3", ("", "Yes", "No"))
        self.reference = _get(f, "hrRef", str).strip(_SPACE)
        self.property = _get(f, "hrProp", str).strip(_SPACE)
        self.bros, self.sis = _whole(f, "heirBros"), _whole(f, "heirSis")
        self.wives = _whole(f, "heirWives", least=1)
        self.value = float(_typed(f, "heirPropVal") or 0)
        self.typed = {name: _typed(f, name) for name in TYPED_NUMBERS}

        names = _get(d, "names", dict)
        self.solo = {}
        for key, box, label, sex in (
            ("wife", "heirWife", *(("Wife", "F") if self.man else ("Husband", "M"))),
            ("mother", "heirMother", "Mother", "F"),
            ("father", "heirFather", "Father", "M"),
        ):
            name, chain = _get(names, key, str), _chain(d.get(key), key)
            if _one_of(f, box, ("Yes", "No")) == "Yes":
                self.solo[key] = _Person(label, sex, name, chain, False)
        self.spouse = "wife" in self.solo
        self.mother, self.father = "mother" in self.solo, "father" in self.solo
        sons = self._children(d, f, "sons", "heirSons", "Son", "M")
        self.kids = sons + self._children(
            d, f, "daughters", "heirDaughters", "Daughter", "F"
        )
        self.family = [*self.solo.values(), *self.kids]

    def _children(self, d, f, name, box, label, sex):
        saved = _get(d, name, list)
        count = _people(max(0, _round(float(_typed(f, box) or 0))), box)
        # The sheet keeps no children until an owner is chosen.
        if len(saved) != (count if self.owner else 0):
            raise _bad(name)
        people = []
        for number, child in enumerate(saved, 1):
            if type(child) is not dict:
                raise _bad(name)
            own_name, chain = _get(child, "name", str), _chain(child.get("chain"), name)
            people.append(_Person(f"{label} {number}", sex, own_name, chain, True))
        return people

    def branches(self):
        """The living children, and those who died and left heirs under this law."""
        dead = [(k, k.takers(self.law, self.man)) for k in self.kids if not k.alive]
        return [k for k in self.kids if k.alive], [(k, n) for k, n in dead if n]


def _inner(data):
    """The saved item holds the chart as text, the way the sheet keeps it."""
    if type(data) is not dict or data.get("tab") != "heir":
        raise _bad("entry")
    text = _get(data, "text", str)
    if len(text) > MAX_SIZE:
        raise _bad("text")
    try:
        saved = json.loads(text)
        # Half of a two-part character cannot be shown on a page.
        json.dumps(saved, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        raise _bad("text") from None
    if type(saved) is not dict or saved.get("v") != 1:
        raise _bad("text")
    return _get(saved, "d", dict)


# ---- Writing numbers as the sheet does ----


def _s(n):
    return "" if n == 1 else "s"


def _dmy(iso):
    return "/".join(reversed(iso.split("-")))


def _float(f):
    return f.numerator / f.denominator


def _percent(f):
    """toFixed(2) rounds the exact value of the number, with halves going up."""
    n = Decimal(_float(f) * 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return re.sub(r"\.?0+\Z", "", str(n)) + "%"


def _money(n):
    whole, _, part = f"{abs(Decimal(repr(n))):f}".partition(".")
    part = part.rstrip("0")
    return f"₹ {'-' if math.copysign(1, n) < 0 else ''}{group(whole)}{'.' + part if part else ''}"


def _amount(value, f):
    """Whole rupees. A small minus amount is shown as -0, like in the sheet."""
    n = value * _float(f)
    return _money(math.copysign(_round(n), n))


def _each(f, count):
    return f"each {f / count}" if count > 1 else ""


# ---- The four laws ----
# Each returns the title, the stage of succession, the rows and the notes. A row is the
# heir, the section or rule, the share, the note under the share, and the person.


def _hindu(c):
    male, sibs = c.man, c.bros + c.sis
    living, branches = c.branches()
    stage, rows, notes, parts = 0, [], [], []
    basis = "s.8(a), s.10 Rules 1-4 (Class I)" if male else "s.15(1)(a), s.16 Rule 2"
    if male:
        if c.spouse:
            parts.append(("Widow", "s.10 Rule 1 (Class I)", 0, c.solo["wife"]))
        if c.mother:
            parts.append(("Mother", "s.10 Rule 2 (Class I)", 0, c.solo["mother"]))
    elif c.spouse:
        parts.append(("Husband", "s.15(1)(a), s.16 (entry (a))", 0, c.solo["wife"]))
    parts += [(k.label, basis, 0, k) for k in living]
    for k, n in branches:
        child = "son" if k.sex == "M" else "daughter"
        rule = (
            f"s.10 Rule 3-4 (branch of pre-deceased {child})"
            if male
            else "s.16 Rule 2 (children of pre-deceased child)"
        )
        parts.append((f"{k.label} (deceased) → {n} heir{_s(n)}", rule, n, k))
    siblings = f"Brothers ({c.bros}) and sisters ({c.sis})"
    if parts:
        f = Fraction(1, len(parts))
        rows = [(rel, rule, f, _each(f, n), who) for rel, rule, n, who in parts]
        if male and c.father:
            notes.append(
                "Father is a Class II heir (s.8(b)) — excluded because a Class I heir "
                "exists."
            )
        if not male:
            notes.append(
                "Assumes self-acquired property (s.15(1)). Under s.15(2), property "
                "inherited from her parents or from her husband/father-in-law goes back "
                "to the source family when she leaves no children."
            )
    elif male:
        stage = 1
        if c.father:
            rows = [("Father", "s.8(b), Class II entry I", ONE, "", c.solo["father"])]
        elif sibs:
            rule = "s.8(b), s.9, s.11 (Class II – equal shares)"
            rows = [(siblings, rule, ONE, f"each {Fraction(1, sibs)}", None)]
        else:
            stage = 2
            notes.append(
                "No Class I heir, father or brother/sister given — succession goes to "
                "Class II relatives, then agnates (s.8(c)), then cognates (s.8(d)), then "
                "Government (s.29). Not computed here."
            )
    elif c.mother or c.father:
        stage = 2
        f = Fraction(1, c.mother + c.father)
        for key in ("mother", "father"):
            if key in c.solo:
                rule = "s.15(1)(c), s.16 Rule 3"
                rows.append((key.capitalize(), rule, f, "", c.solo[key]))
        notes.append(
            "Assumes the husband left no heirs (s.15(1)(b) comes before parents)."
        )
    elif sibs:
        stage = 3
        rule = "s.15(1)(d), s.8 / Schedule (as heirs of father)"
        each = f"each {Fraction(1, sibs)}"
        rows = [(f"{siblings} — heirs of father", rule, ONE, each, None)]
    else:
        stage = 3
        notes.append(
            "No children, husband or parents — passes to the husband's heirs, then the "
            "father's heirs, then the mother's heirs, then Government (s.15(1), s.29). "
            "Not computed here."
        )
    notes += [
        "A child shown as deceased is treated as having died before the owner. Where a "
        "branch has several generations, the branch share is divided equally among the "
        "final heirs listed — check against the legal heir certificate.",
        "Coparcenary / ancestral property of a Mitakshara family follows s.6 (as amended "
        "in 2005), not these rules.",
    ]
    stages = (
        ("Class I heirs (s.8(a))", "Class II heirs (s.8(b))", "Agnates (s.8(c))")
        if male
        else (
            "Children, husband (s.15(1)(a))",
            "Husband's heirs (b)",
            "Mother & father (c)",
            "Father's heirs (d)",
        )
    )
    title = f"Hindu Succession Act, 1956 — {'male' if male else 'female'} intestate"
    return title, stages[stage], rows, notes


def _muslim(c):
    notes, rows = [], []
    sons = sum(k.alive and k.sex == "M" for k in c.kids)
    daughters = sum(k.alive and k.sex == "F" for k in c.kids)
    son, daughter = "Son", "Daughter"
    grandchildren = False
    if not sons + daughters:
        dead = [k.chain[0]["heirs"] for k in c.kids if k.sex == "M"]
        sons = sum(h["sons"] for h in dead)
        daughters = sum(h["daughters"] for h in dead)
        if sons + daughters:
            grandchildren, son, daughter = True, "Son's son", "Son's daughter"
    children, sibs = sons + daughters, c.bros + c.sis

    # Heir, rule, fixed share, parts of what is left over, count for "each", person.
    heirs = []
    spouse = ZERO
    if c.spouse:
        present = "child present" if children else "no child"
        if c.man:
            spouse = Fraction(1, 8 if children else 4)
            many = c.wives > 1
            rel = f"Wives ({c.wives})" if many else "Wife"
            rule = f"Koran 4:12 — {spouse} ({present})"
            rule += ", shared equally" if many else ""
        else:
            spouse = Fraction(1, 4 if children else 2)
            rel, rule = "Husband", f"Koran 4:12 — {spouse} ({present})"
        each = c.wives if c.man else 0
        heirs.append((rel, rule, spouse, 0, each, c.solo["wife"]))
    if c.mother:
        if children or sibs >= 2:
            f = Fraction(1, 6)
            rule = "Mother 1/6 (child or 2+ siblings present)"
        elif c.spouse and c.father:
            f = (1 - spouse) / 3
            rule = "Mother 1/3 of the balance after spouse (Umariyyatain case)"
        else:
            f = Fraction(1, 3)
            rule = "Mother 1/3 (no child, fewer than 2 siblings)"
        heirs.append(("Mother", rule, f, 0, 0, c.solo["mother"]))
    if c.father:
        if sons:
            f, rest, rule = Fraction(1, 6), 0, "Father 1/6 (son present)"
        elif daughters:
            f, rest = Fraction(1, 6), 1
            rule = "Father 1/6 + residuary (only daughters present)"
        else:
            f, rest, rule = ZERO, 1, "Father — residuary (agnate, Group 2)"
        heirs.append(("Father", rule, f, rest, 0, c.solo["father"]))

    def several(name, n):
        return f"{name}s ({n})" if n > 1 else name

    if sons:
        rule = "Residuary — son takes twice a daughter"
        heirs.append((several(son, sons), rule, ZERO, 2 * sons, sons, None))
        if daughters:
            rule, rel = (
                "Residuary with son (1 share each)",
                several(daughter, daughters),
            )
            heirs.append((rel, rule, ZERO, daughters, daughters, None))
    elif daughters:
        f = Fraction(1, 2) if daughters == 1 else Fraction(2, 3)
        rule = (
            "Koran 4:11 — sole daughter 1/2"
            if daughters == 1
            else "Koran 4:11 — two or more daughters 2/3 together"
        )
        heirs.append((several(daughter, daughters), rule, f, 0, daughters, None))
    if sibs and (sons or c.father):
        notes.append(
            "Brothers/sisters are excluded by a son or by the father (Hanafi law)."
        )
    elif sibs and (children or c.bros):
        rule = (
            "Residuary with daughter(s) — brother twice a sister"
            if children
            else "Full brothers/sisters — residuary, brother twice a sister"
        )
        rel = f"Brothers ({c.bros}) / sisters ({c.sis})"
        heirs.append((rel, rule, ZERO, 2 * c.bros + c.sis, 0, None))
    elif sibs:
        f = Fraction(1, 2) if c.sis == 1 else Fraction(2, 3)
        rule = (
            "Full sister 1/2" if c.sis == 1 else "Two or more full sisters 2/3 together"
        )
        heirs.append((several("Sister", c.sis), rule, f, 0, c.sis, None))
    if not grandchildren and not all(k.alive for k in c.kids):
        notes.append(
            "Doctrine of representation is not recognised: descendants of a child who "
            "died earlier get nothing while a nearer relative (child/son) is alive."
        )
    if not heirs:
        note = (
            "No sharer or residuary entered. The estate goes to distant kindred (Class "
            "III) or Government — not computed here."
        )
        title = "Mohammadan Law (Sunni – Hanafi)"
        return title, "Class II Agnatic heirs", [], [note]

    fixed = sum((h[2] for h in heirs), ZERO)
    parts = sum(h[3] for h in heirs)
    left = 1 - fixed
    # Without a residuary, what is left returns to the sharers other than the spouse.
    back = [h for h in heirs if not (c.spouse and h is heirs[0])] or heirs
    back_sum = sum((h[2] for h in back), ZERO)
    for heir in heirs:
        rel, rule, f, rest, count, person = heir
        if left < 0:
            f = f / fixed
        elif left and parts:
            f += left * Fraction(rest, parts)
        elif left and any(h is heir for h in back):
            f += left * f / back_sum
        rows.append((rel, rule, f, _each(f, count), person))
    if left < 0:
        notes.append(
            f"Awl (increase): sharers' fractions total {fixed} (more than unity), so "
            "every share is reduced proportionately — total becomes 1."
        )
    elif left and not parts:
        notes.append(
            "Radd (return): the sharers' fractions total less than unity and there is no "
            f"residuary, so the balance {left} returns to the Koranic sharers in "
            "proportion (the spouse does not take the return unless alone)."
        )
    notes.append(
        "Shia (Ithna Ashari) law differs (no residuaries; descendants and parents form "
        "Class I) — not calculated. Sunni Class III distant kindred and grandparents are "
        "not calculated."
    )
    title = "Mohammadan Law (Sunni – Hanafi) — Faraid"
    return title, "Class I – Koranic sharers", rows, notes


def _isa(c):
    rows, notes, sibs = [], [], c.bros + c.sis
    living, branches = c.branches()
    children = len(living) + len(branches)
    kindred = c.father or c.mother or sibs
    stage = 0

    def descendants(total, start):
        f = total / children
        for k in living:
            rows.append((k.label, f"{start} s.37–40 (equal shares)", f, "", k))
        for k, n in branches:
            rel = f"{k.label} (deceased) → {n} descendant{_s(n)}"
            rows.append((rel, f"{start} s.40 (per stirpes)", f, _each(f, n), k))

    def kin(total):
        if c.father:
            rule = "s.42 — father takes the whole kindred share"
            rows.append(("Father", rule, total, "", c.solo["father"]))
            return
        f = total / (c.mother + sibs)
        if c.mother:
            rule = "s.43 / s.46 — equal shares with brothers and sisters"
            rows.append(("Mother", rule, f, "", c.solo["mother"]))
        if sibs:
            rel = f"Brothers ({c.bros}) / sisters ({c.sis})"
            rule = "s.43 / s.47 — equal shares"
            rows.append((rel, rule, f * sibs, _each(f * sibs, sibs), None))

    if c.spouse:
        spouse, person = "Widow" if c.man else "Widower", c.solo["wife"]
        if children:
            rule = "s.33(a) / s.35 — one-third"
            rows.append((spouse, rule, Fraction(1, 3), "", person))
            descendants(Fraction(2, 3), "s.33(a),")
        elif kindred:
            stage = 1
            rule = "s.33(b) / s.35 — one-half"
            rows.append((spouse, rule, Fraction(1, 2), "", person))
            kin(Fraction(1, 2))
            notes.append(
                "s.33A: for non-Christians, if there are no lineal descendants and the "
                "net estate is ₹5,000 or less the whole goes to the widow; above that "
                "she first takes ₹5,000 (with 4% interest) as a charge and the rest is "
                "divided as above. Not applicable to Indian Christians."
            )
        else:
            stage = 1
            rule = "s.33(c) — whole property (no kindred)"
            rows.append((spouse, rule, ONE, "", person))
    elif children:
        descendants(ONE, "s.34,")
    elif kindred:
        stage = 1
        kin(ONE)
    else:
        stage = 2
        notes.append(
            "No descendants, spouse, parent or brother/sister given — nearest degree of "
            "kindred (s.48), otherwise Government (s.34). Not computed here."
        )
    notes.append(
        "A child shown as deceased is treated as having died before the intestate; "
        "his/her share goes to his/her own descendants (not to a spouse). Deeper "
        "branches are divided equally among the final heirs listed."
    )
    stages = (
        "Spouse + lineal descendants (ss.33–40)",
        "Father / mother / brothers & sisters (ss.41–47)",
        "Nearest kindred (s.48)",
    )
    title = "Indian Succession Act, 1925 — Chapter II (not Parsis)"
    return title, stages[stage], rows, notes


def _parsi(c):
    rows, notes, sibs = [], [], c.bros + c.sis
    living, branches = c.branches()
    children = len(living) + len(branches)
    spouse, husband_or_wife = "Widow" if c.man else "Widower", c.solo.get("wife")
    parents = [c.solo[key] for key in ("father", "mother") if key in c.solo]
    siblings = f"Brothers ({c.bros}) / sisters ({c.sis})"
    half = Fraction(1, 2)
    if children:
        stage = 0
        f = 1 / (children + c.spouse + half * len(parents))
        if c.spouse:
            rule = "s.51(1)(a) — equal share with each child"
            rows.append((spouse, rule, f, "", husband_or_wife))
        rows += [(k.label, "s.51(1) — equal share", f, "", k) for k in living]
        for k, n in branches:
            rel = f"{k.label} (deceased) → {n} heir{_s(n)}"
            son = "(a) — his widow and children"
            rule = "s.53" + (son if k.sex == "M" else "(b) — her children equally")
            rows.append((rel, rule, f, _each(f, n), k))
        rule = "s.51(2) — half the share of a child"
        rows += [(p.label, rule, f / 2, "", p) for p in parents]
    elif c.spouse:
        stage = 1
        if parents or sibs:
            rows.append((spouse, "s.54(a) — one-half", half, "", husband_or_wife))
        else:
            rule = "s.54(e) — whole (no relative entitled)"
            rows.append((spouse, rule, ONE, "", husband_or_wife))
        if parents:
            rule = "s.54(d), Sch. II Part I (1) — equal shares of the other half"
            rows += [(p.label, rule, half / len(parents), "", p) for p in parents]
        elif sibs:
            rule = "s.54(d), Sch. II Part I (2) — equal shares of the other half"
            rows.append((siblings, rule, half, f"each {half / sibs}", None))
    elif parents:
        stage = 2
        rule = "s.55, Sch. II Part II (1) — equal shares"
        rows += [(p.label, rule, ONE / len(parents), "", p) for p in parents]
    elif sibs:
        stage = 2
        rule = "s.55, Sch. II Part II (2) — equal shares"
        rows.append((siblings, rule, ONE, f"each {ONE / sibs}", None))
    else:
        stage = 3
        notes.append(
            "No descendant, spouse, parent or brother/sister given — next in Schedule II "
            "Part II (grandparents, etc.), then nearest kindred (s.56). Not computed "
            "here."
        )
    notes.append(
        "Widows/widowers of lineal descendants (s.54(b),(c)) are not included. A child "
        "shown as deceased is treated as having died before the intestate."
    )
    stages = (
        "Spouse, children, parents (s.51)",
        "Spouse + relatives (s.54)",
        "Relatives, Sch. II Part II (s.55)",
        "Nearest kindred (s.56)",
    )
    title = "Indian Succession Act, 1925 — Parsi intestates (ss.50–56)"
    return title, stages[stage], rows, notes


_RULES = {"hindu": _hindu, "muslim": _muslim, "isa": _isa, "parsi": _parsi}


# ---- The points to check, as listed in the sheet's Word report ----


def _bad_date(iso):
    today = timezone.localdate().isoformat()
    return bool(iso) and (len(iso) != 10 or iso < "1800" or iso > today)


def _siblings(c):
    names = (("brother", c.bros), ("sister", c.sis))
    return " and ".join(name + _s(n) for name, n in names if n)


def _siblings_share(rows):
    return any(row[0].startswith(("Brothers", "Sister")) for row in rows)


def _nobody(c, rows):
    """Said in place of an empty list of legal heirs."""
    if _siblings_share(rows):
        return (
            "No spouse, parent or child is entered. The shares go to the "
            f"{_siblings(c)}."
        )
    return "No heirs are entered."


def _examples(c):
    """heirExamples(): entries that the sheet starts with."""
    out = ["Purchaser's Name"] if c.owner_name == "Sample Owner" else []
    if c.spouse and c.solo["wife"].name == "Sample Spouse":
        out.append(c.solo["wife"].label)
    for p in c.kids:
        dates = [step["date"] for step in p.chain if step["died"]]
        if p.name in ("Sample Son", "Sample Daughter") or any(
            day in ("2020-01-01", "2021-01-01") for day in dates
        ):
            out.append(p.label)
    return out


def _said(people, one, many):
    """One point about these people, or none if there are none."""
    who = [p.label + (f" ({p.name})" if p.name else "") for p in people]
    return [f"{', '.join(who)}: {many if len(who) > 1 else one}"] if who else []


def _points(c, rows):
    if not c.owner:
        return []
    names = _said(
        [p for p in c.family if not p.name],
        "name is not entered.",
        "names are not entered.",
    )
    return [
        *_owner_points(c),
        *_branch_points(c),
        *_death_points(c),
        *names,
        *_list_points(c, rows),
        *_number_points(c),
    ]


def _owner_points(c):
    out = []
    if examples := _examples(c):
        out.append(f"Still example figures: {', '.join(examples)}.")
    if not c.owner_name:
        out.append("The name of the deceased owner is not entered.")
    if not c.died:
        dead = any(not p.alive for p in c.family)
        out.append(
            "The owner’s date of death is not entered"
            + (", so the order of deaths cannot be checked." if dead else ".")
        )
    if _bad_date(c.died):
        out.append(f"The owner’s date of death cannot be right: {_dmy(c.died)}.")
    return out


def _branch_points(c):
    """The heirs of a child who died: how many are listed, and how many take a share."""
    kids = [p for p in c.kids if not p.alive]

    def sons_kids(p):
        heirs = p.chain[0]["heirs"]
        return 0 if p.sex == "F" else heirs["sons"] + heirs["daughters"]

    # Muslim law: children of sons stand in only when no child is alive. Otherwise a
    # note under the shares explains it.
    stand = len(kids) == len(c.kids) and any(map(sons_kids, kids))
    if c.law != "muslim":
        takers = {p: p.takers(c.law, c.man) for p in kids}
    else:
        takers = {p: sons_kids(p) if stand else None for p in kids}

    out = _said(
        [p for p in kids if not p.count and not takers[p]],
        "marked deceased, but no heirs are entered. This branch is counted as 0 heirs "
        "and has no share in the table.",
        "marked deceased, but no heirs are entered. These branches are counted as 0 "
        "heirs and have no share in the table.",
    )
    start = (
        "heirs are entered and counted, but none of them takes a share under the "
        "selected law, so "
    )
    out += _said(
        [p for p in kids if p.count and takers[p] == 0],
        start + "this branch is not in the share table.",
        start + "these branches are not in the share table.",
    )
    for p in kids:
        n, share = p.count, takers[p]
        if not share or share == n:
            continue
        are = "heir is" if n == 1 else "heirs are"
        if len(p.gone()) > 1:
            text = (
                f"{n} {are} counted in the list of legal heirs, but the share table "
                f"counts the children of this son: {share}."
            )
        else:
            text = (
                f"{n} {are} counted in the list of legal heirs, but only {share} of "
                f"them {'takes' if share == 1 else 'take'} a share under the selected "
                f"law (not: {', '.join(p.left_out(share))})."
            )
        out += _said([p], text, text)
    return out


def _death_points(c):
    dead = [p for p in c.family if not p.alive]
    start = "marked “Surviving” and also marked deceased. The share table treats "
    out = _said(
        [p for p in dead if not p.child],
        start + "this person as surviving.",
        start + "them as surviving.",
    )
    if c.died:
        start = (
            "died on or after the owner’s date of death, but the share table assumes "
            "death before the owner. "
        )
        # Compared as text, like the sheet does.
        out += _said(
            [p for p in dead if p.child and p.chain[0]["date"] >= c.died],
            start + "The share may pass to different heirs.",
            start + "These shares may pass to different heirs.",
        )
    out += _said(
        [p for p in dead if not p.chain[0]["date"]],
        "date of death is not entered.",
        "dates of death are not entered.",
    )
    end = " also died, but a date of death is not entered."
    out += _said(
        [p for p in dead if any(not step["date"] for step in p.gone()[1:])],
        "a later generation has" + end,
        "later generations have" + end,
    )
    out += _said(
        [p for p in dead if any(_bad_date(step["date"]) for step in p.gone())],
        "a date of death cannot be right.",
        "dates of death cannot be right.",
    )
    return out


def _wives(c):
    """The sheet asks for the number of wives only for a Muslim man."""
    return c.wives if c.law == "muslim" and c.man and c.spouse else None


def _list_points(c, rows):
    """The list of legal heirs and the share table are made separately."""
    shared = [row[0] for row in rows]
    parents = [c.solo[k] for k in ("mother", "father") if k in c.solo]
    start = "counted in the list of legal heirs, but "
    out = _said(
        [p for p in parents if p.label not in shared],
        start + "takes no share under the selected law.",
        start + "take no share under the selected law.",
    )
    if c.family and _siblings_share(rows):
        out.append(
            f"The share table also gives a share to the {_siblings(c)}. The list of "
            "legal heirs does not count them."
        )
    if (_wives(c) or 0) > 1:
        out.append(
            f"The shares are for {c.wives} wives, but the list of legal heirs counts "
            "one wife."
        )
    return out


def _number_points(c):
    """Numbers that the sheet does not use as they were typed."""
    out = []
    sons, daughters = (sum(p.sex == sex for p in c.kids) for sex in "MF")
    used = (c.bros, c.sis, _wives(c), sons, daughters)
    for (name, label), n in zip(TYPED_NUMBERS.items(), used, strict=True):
        text = c.typed[name]
        if text and n is not None and float(text) != n:
            out.append(f"{label}: “{text}” is counted as {n}.")
    if c.value < 0:
        out.append(
            "The property value is below zero, so the amounts are below zero too."
        )
    return out


# ---- What the pages use ----


def work_out(data):
    """Everything the Legal Heir tab shows for a saved chart (the data of the item).

    Raises ValueError if the chart cannot be understood.
    """
    c = _Chart(data)
    title, stage, rows, notes = "", "", [], [NOT_CHOSEN]
    if c.owner:
        title, stage, rows, notes = _RULES[c.law](c)
    total = sum((row[2] for row in rows), ZERO)
    return {
        "law": LAWS[c.law],
        "owner": c.owner,
        "owner_name": c.owner_name,
        "died": _dmy(c.died),
        "certificate": c.certificate,
        "reference": c.reference,
        "property": c.property,
        "brothers": c.bros,
        "sisters": c.sis,
        "wives": _wives(c),
        "value": _money(c.value) if c.value else "",
        "family": [
            {
                "relation": f"{p.label} of {c.owner}",
                "name": p.name,
                "status": p.status(),
                "count": p.count,
            }
            for p in (c.family if c.owner else [])
        ],
        "count": sum(p.count for p in c.family) if c.owner else 0,
        "title": title,
        "stage": stage,
        "rows": [
            {
                "heir": rel,
                "name": person.name if person else "",
                "basis": rule,
                "share": str(f),
                "each": each,
                "percent": _percent(f),
                "amount": _amount(c.value, f) if c.value else "",
            }
            for rel, rule, f, each, person in rows
        ],
        "total": {"share": str(total), "percent": _percent(total)} if rows else None,
        "notes": notes,
        "points": _points(c, rows),
        "nobody": _nobody(c, rows),
    }
