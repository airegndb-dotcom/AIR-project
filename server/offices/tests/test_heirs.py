import copy
import json
import math
import re
import time
import uuid
from pathlib import Path

from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from offices import sheetstore
from offices.heirs import (
    LAWS,
    MAX_GENERATIONS,
    MAX_PEOPLE,
    MEN,
    WOMEN,
    work_out,
)
from offices.models import SheetItem, User

from .test_access import Base

FILE = json.loads((Path(__file__).parent / "heir_cases.json").read_text("utf-8"))
TEXTS, GENS = FILE["texts"], FILE["gens"]


def item(d, **more):
    text = json.dumps({"v": 1, "d": d} | more)
    return {"tab": "heir", "title": "Sample family", "text": text}


def full(case):
    """The chart as the page saved it. See the end of tests/make-heir-cases.js."""
    d = copy.deepcopy(case["d"])
    for person in d["sons"] + d["daughters"]:
        person["chain"] = [copy.deepcopy(GENS[n]) for n in person["chain"]]
    for name in ("wife", "mother", "father"):
        d[name] = [copy.deepcopy(GENS[n]) for n in d[name]]
    return d


CASES = [(case, full(case)) for case in FILE["cases"]]


def shares(data):
    return work_out(data)["rows"]


def plain(text):
    return " ".join(text.split())


def text(number):
    return None if number is None else TEXTS[number]


def living():
    kinds = ("wife", "sons", "daughters", "father", "mother", "brother", "sister")
    return {
        "died": False,
        "name": "",
        "dateOfDeath": "",
        "heirs": dict.fromkeys(kinds, 0),
    }


def person(name="", **heirs):
    chain = [living()]
    if heirs:
        chain[0].update(died=True, dateOfDeath="2015-03-04")
        chain[0]["heirs"].update(heirs)
        chain.append(living())
    return {"name": name, "chain": chain}


def chart(sons=(), daughters=(), **f):
    f = {
        "heirLaw": "hindu",
        "heirBros": "0",
        "heirSis": "0",
        "heirWives": "1",
        "heirPropVal": "",
        "heirQ1": "Father",
        "heirPurchaserName": "Sample Owner",
        "heirPurchaserDod": "2020-01-01",
        "heirWife": "No",
        "heirMother": "No",
        "heirFather": "No",
        "heirSons": str(len(sons)),
        "heirDaughters": str(len(daughters)),
        "heirQ2": "Detailed",
        "heirQ3": "No",
        "hrRef": "",
        "hrProp": "",
    } | f
    people = {name: [living()] for name in ("wife", "mother", "father")}
    names = dict.fromkeys(people, "")
    return {"f": f, "sons": [*sons], "daughters": [*daughters], "names": names} | people


class SheetMatchTests(SimpleTestCase):
    def test_every_share_matches_the_sheet(self):
        self.assertGreaterEqual(len(CASES), 400)
        for number, (case, d) in enumerate(CASES):
            with self.subTest(case=number, f=d["f"]):
                shown = []
                for row in case["rows"]:
                    share, each = row[3] if isinstance(row[3], list) else (row[3], "")
                    amount = row[5] if len(row) > 5 else ""
                    shown.append((row[1], text(row[2]), share, each, row[4], amount))
                names = ("heir", "basis", "share", "each", "percent", "amount")
                found = shares(item(d))
                self.assertEqual([tuple(r[n] for n in names) for r in found], shown)

    def test_everything_else_matches_the_sheet(self):
        for number, (case, d) in enumerate(CASES):
            with self.subTest(case=number, f=d["f"]):
                found = work_out(item(d))
                self.assertEqual(found["title"], text(case["law"]) or "")
                self.assertEqual(found["stage"], text(case["stage"]) or "")
                total = found["total"]
                total = [total["share"], total["percent"]] if total else []
                self.assertEqual(total, case["total"])
                self.assertEqual(found["notes"], [text(n) for n in case["notes"]])
                self.assertEqual(found["points"], [text(n) for n in case["points"]])
                family = [
                    [
                        plain(p["relation"] + (p["name"] and " — " + p["name"])),
                        plain(p["status"]),
                        str(p["count"]),
                    ]
                    for p in found["family"]
                ]
                known = [[who, text(status), n] for who, status, n in case["family"]]
                self.assertEqual(family, known)
                self.assertEqual(found["count"], case["count"])

    def test_the_cases_cover_every_law_and_owner(self):
        seen = {(d["f"]["heirLaw"], d["f"]["heirQ1"] in MEN) for _, d in CASES}
        self.assertEqual(seen, {(law, man) for law in LAWS for man in (True, False)})
        self.assertEqual({d["f"]["heirQ1"] for _, d in CASES}, {"", *MEN, *WOMEN})
        notes = " ".join(text(n) for case, _ in CASES for n in case["notes"])
        for word in ("Awl", "Radd", "Doctrine of representation", "s.33A"):
            self.assertIn(word, notes)


class SharesTests(SimpleTestCase):
    def found(self, *people, **f):
        return [(r["heir"], r["share"]) for r in shares(item(chart(*people, **f)))]

    def test_worked_out_by_hand(self):
        family = ([person("A")], [person("B")])
        both = {"heirWife": "Yes", "heirMother": "Yes"}
        for law, share in [
            ("hindu", ["1/4"] * 4),
            # A wife 1/8, the mother 1/6, and the son twice the daughter in the rest.
            ("muslim", ["1/8", "1/6", "17/36", "17/72"]),
            ("isa", ["1/3", "1/3", "1/3"]),
            ("parsi", ["2/7", "2/7", "2/7", "1/7"]),
        ]:
            with self.subTest(law=law):
                found = self.found(*family, heirLaw=law, **both)
                self.assertEqual([s for _, s in found], share)

    def test_names_come_with_the_shares(self):
        d = chart([person("Sample Son")], heirWife="Yes")
        d["names"]["wife"] = "Sample Wife"
        found = shares(item(d))
        self.assertEqual([r["name"] for r in found], ["Sample Wife", "Sample Son"])

    def test_wives_are_shown_only_for_a_muslim_man_with_a_wife(self):
        for law, owner, wife, typed, shown in [
            ("muslim", "Father", "Yes", "3", 3),
            ("muslim", "Father", "Yes", "0", 1),  # never fewer than one, like the sheet
            ("muslim", "Mother", "Yes", "3", None),
            ("muslim", "Father", "No", "3", None),
            *((law, "Father", "Yes", "3", None) for law in ("hindu", "isa", "parsi")),
        ]:
            with self.subTest(law=law, owner=owner, wife=wife, typed=typed):
                d = chart(heirLaw=law, heirQ1=owner, heirWife=wife, heirWives=typed)
                self.assertEqual(work_out(item(d))["wives"], shown)

    def test_a_child_who_died_after_the_owner_only_gets_a_warning(self):
        # The owner decided to keep this rule as it is. See HANDOVER.md.
        before, after = person("A", wife=1, sons=1), person("A", wife=1, sons=1)
        after["chain"][0]["dateOfDeath"] = "2021-02-01"
        first, second = (
            work_out(item(chart([p], heirPurchaserName="Test Owner")))
            for p in (before, after)
        )
        self.assertEqual(first["rows"], second["rows"])
        self.assertEqual(first["points"], [])
        self.assertIn("died on or after the owner’s date of death", second["points"][0])

    def points(self, *people, **f):
        known = {"heirPurchaserName": "Test Owner", "heirPurchaserDod": "2024-05-10"}
        return work_out(item(chart(*people, **known | f)))["points"]

    def test_example_entries_are_named(self):
        sample = [person("Sample Son"), person("B")]
        self.assertEqual(
            self.points(sample, heirPurchaserName="Sample Owner"),
            ["Still example figures: Purchaser's Name, Son 1."],
        )
        self.assertEqual(self.points([person("A")]), [])

    def test_numbers_and_dates_that_cannot_be_right_are_named(self):
        kid = [person("A")]
        date = "The owner’s date of death cannot be right: {}."
        for f, point in [
            ({"heirPropVal": "-5"}, "The property value is below zero, so"),
            ({"heirBros": "-3"}, "Surviving brothers: “-3” is counted as 0."),
            ({"heirSons": "1.4"}, "Sons: “1.4” is counted as 1."),
            ({"heirPurchaserDod": "20240-05-10"}, date.format("10/05/20240")),
            ({"heirPurchaserDod": "2999-05-10"}, date.format("10/05/2999")),
        ]:
            with self.subTest(f=f):
                found = self.points(kid, **f)
                self.assertEqual(len(found), 1, found)
                self.assertTrue(found[0].startswith(point), found)

    def test_a_later_generation_without_a_date_of_death_is_named(self):
        son = person("A", sons=1)
        son["chain"][1].update(died=True)
        son["chain"][1]["heirs"]["sons"] = 1
        self.assertEqual(
            self.points([son]),
            [
                "Son 1 (A): a later generation has also died, but a date of death is "
                "not entered."
            ],
        )

    def test_heirs_who_are_counted_but_take_no_share_are_explained(self):
        words = " in the list of legal heirs, but only 2 of them take a share under"
        for law in ("hindu", "isa", "parsi"):
            with self.subTest(law=law):
                family = [person("A")], [person("B", wife=1, sons=2)]
                self.assertEqual(
                    self.points(*family, heirLaw=law),
                    [
                        f"Daughter 1 (B): 3 heirs are counted{words} the selected law "
                        "(not: Husband)."
                    ],
                )
        son = person("A", wife=1, sons=2)
        self.assertIn(words, self.points([son], heirLaw="muslim")[0])
        self.assertEqual(self.points([son, person("B")], heirLaw="muslim"), [])

    def test_the_list_of_heirs_and_the_shares_are_compared(self):
        muslim = {"heirLaw": "muslim", "heirWife": "Yes", "heirWives": "3"}
        for f, words in [
            ({"heirQ1": "Mother", "heirMother": "Yes"}, "Mother: counted in the list"),
            (muslim, "The shares are for 3 wives, but the list"),
        ]:
            with self.subTest(f=f):
                self.assertIn(words, " ".join(self.points([person("A")], **f)))
        f = {"heirLaw": "isa", "heirWife": "Yes", "heirBros": "1", "heirSis": "2"}
        words = "also gives a share to the brother and sisters. The list"
        self.assertIn(words, " ".join(self.points(**f)))

    def test_the_chart_is_not_changed_and_the_result_can_be_sent_as_json(self):
        data = item(CASES[0][1])
        before = copy.deepcopy(data)
        json.dumps(work_out(data), allow_nan=False)
        self.assertEqual(data, before)


class MalformedTests(SimpleTestCase):
    ODD = (
        None,
        True,
        1,
        1.5,
        -1,
        10**400,
        math.nan,
        math.inf,
        [],
        {},
        [[]],
        [1],
        "NaN",
        "Infinity",
        "1_000",
        " 1",
        "1\n",
        "٣",
        "0x10",
        "1e999",
        "9" * 100_000,
        "x",
        "__proto__",
    )

    def refuse(self, data):
        with self.assertRaises(ValueError) as caught:
            shares(data)
        self.assertIs(type(caught.exception), ValueError)

    def good(self):
        d = chart([person("A", sons=1)], [person("B")], heirWife="Yes")
        shares(item(d))
        return d

    def test_not_a_chart(self):
        good = item(self.good())
        deep = '{"v":1,"d":' + "[" * 300_000
        for data in (
            *(None, [], "x", 1, {}, good | {"tab": "lease"}, good | {"tab": ["heir"]}),
            *(good | {"text": t} for t in (None, 1, {}, "", "x", "[]", "null", deep)),
            good | {"text": '{"v":1,"d":{}}'},
            good | {"text": '{"v":1,"d":[]}'},
            good | {"text": '{"v":1,"d":' + "9" * 5000 + "}"},
            good | {"text": good["text"] + " " * 1_000_000},
            item(self.good(), v=2),
        ):
            with self.subTest(data=repr(data)[:60]):
                self.refuse(data)

    def test_missing_or_wrong_fields(self):
        texts = ("heirPurchaserName", "hrRef", "hrProp")
        places = [("f", name) for name in self.good()["f"] if name != "heirQ2"]
        places += [("names", name) for name in ("wife", "mother", "father")]
        places += [(name,) for name in self.good()]
        for start in (("sons", 0), ("daughters", 0)):
            places += [(*start, "name"), (*start, "chain")]
        for start in (("sons", 0, "chain", 0), ("wife", 0), ("mother", 0)):
            places += [(*start, k) for k in living()]
            places += [(*start, "heirs", k) for k in living()["heirs"]]
        for *way, last in places:
            with self.subTest(way=way, missing=last):
                d = spot = self.good()
                for step in way:
                    spot = spot[step]
                del spot[last]
                self.refuse(item(d))
            free = last in texts or last in ("name", "wife", "mother", "father")
            for odd in self.ODD:
                if isinstance(odd, str) and free or last == "died" and odd is True:
                    continue
                if way[-1:] == ["heirs"] and type(odd) is int and odd == 1:
                    continue
                with self.subTest(way=way, name=last, odd=repr(odd)[:30]):
                    d = spot = self.good()
                    for step in way:
                        spot = spot[step]
                    spot[last] = odd
                    self.refuse(item(d))

    def test_numbers_that_do_not_fit(self):
        many = str(MAX_PEOPLE + 1)
        for f in (
            {"heirBros": many},
            {"heirSis": many},
            {"heirWives": many},
            {"heirSons": "2"},
            {"heirSons": many},
            {"heirDaughters": "1e300"},
            {"heirLaw": "roman"},
            {"heirQ1": "Uncle"},
            {"heirQ1": ""},  # the sheet has no children then
            {"heirPurchaserDod": "2020-13-01"},
            {"heirPurchaserDod": "01/01/2020"},
        ):
            with self.subTest(f=f):
                self.refuse(item(chart([person()], **{"heirSons": "1"} | f)))
        self.refuse(item(chart([person()] * (MAX_PEOPLE + 1))))
        self.refuse(item(chart([person(sons=201)])))
        long = {"name": "", "chain": [living()] * (MAX_GENERATIONS + 1)}
        self.refuse(item(chart([long])))

    def test_500_people_fit_and_501_do_not(self):
        for box in ("heirBros", "heirSis", "heirWives"):
            with self.subTest(box=box):
                shares(item(chart(**{box: "500"})))
                self.refuse(item(chart(**{box: "501"})))
        for name in ("sons", "daughters"):
            with self.subTest(name=name):
                shares(item(chart(**{name: [person()] * 500})))
                self.refuse(item(chart(**{name: [person()] * 501})))

    def test_half_a_character_is_refused(self):
        self.refuse(item(chart([person("\ud800")])))

    def test_hostile_input_is_quick(self):
        dead = [person("x", sons=200)["chain"][0]] * MAX_GENERATIONS
        people = [{"name": "x", "chain": [person(sons=200)["chain"][0]]}] * MAX_PEOPLE
        good = item(chart())
        slow = [
            item(chart(people, people, heirLaw=law, heirWife="Yes")) for law in LAWS
        ]
        slow += [item(chart([{"name": "", "chain": dead}] * 80, heirPropVal="1e308"))]
        slow += [good | {"text": c * 1_000_000} for c in ("[", "9", '{"a":', '"', " ")]
        slow += [good | {"text": "[" * 5_000_000}]
        start = time.monotonic()
        for data in slow:
            try:
                work_out(data)
            except ValueError:
                pass
        self.assertLess(time.monotonic() - start, 3)


class PageTests(Base):
    def add(self, d=None, **more):
        d = d or chart([person("Sample Son")], heirWife="Yes", heirPropVal="100001")
        values = {
            "office": self.a,
            "area": sheetstore.RECORD,
            "key": uuid.uuid4(),
            "title": "Sample family",
            "data": item(d),
            "updated_by": User.objects.get(username="staff"),
        }
        return SheetItem.objects.create(**values | more)

    def page(self, saved):
        return self.client.get(reverse("record_heirs", args=[saved.pk]))

    def test_everyone_in_the_office_can_open_it(self):
        saved = self.add()
        for name in ["staff", "officer", "viewer"]:
            with self.subTest(name=name):
                self.sign_in(name)
                page = self.page(saved)
                for words in ["Sample Son", "Widow", "1/2", "50%", "₹ 50,001"]:
                    self.assertContains(page, words)
                self.assertContains(page, "Wife: name is not entered.")
                self.assertContains(page, "Not approved yet")
                records = self.client.get(reverse("records"))
                self.assertContains(records, reverse("record_heirs", args=[saved.pk]))

    def test_a_number_that_the_sheet_could_not_read_is_named(self):
        self.sign_in("officer")
        later = chart([person("A")])
        later["sons"][0]["chain"][0]["typed"] = {"sons": "?1.5.2"}
        for d, typed in [
            (chart(heirBros="?1,5"), "1,5"),
            (chart(heirPropVal="?1.00.000"), "1.00.000"),
            (later, "1.5.2"),
        ]:
            with self.subTest(typed=typed):
                saved = self.add(d)
                words = f"Not complete: “{typed}” cannot be read as a number."
                page = self.page(saved)
                self.assertContains(page, words)
                self.assertNotContains(page, 'id="shares"')
                self.assertContains(self.client.get(reverse("records")), words)
        # A question mark in a name or a reference is no figure.
        saved = self.add(chart([person("? unknown")], hrRef="?7"))
        self.assertNotContains(self.page(saved), "Not complete")

    def test_a_record_that_cannot_be_opened_does_not_stop_the_page(self):
        self.sign_in("officer")
        for change in ({}, {"text": 5}, {"text": "x"}, {"text": "[]"}, {"text": "[" * 9999}):
            for tab in ("heir", "target"):
                with self.subTest(change=str(change)[:20], tab=tab):
                    SheetItem.objects.all().delete()
                    saved = self.add(data={"tab": tab, "title": "Odd", "at": 0} | change)
                    self.assertEqual(self.client.get(reverse("records")).status_code, 200)
                    if tab == "heir":
                        self.assertContains(self.page(saved), "could not be worked out")

    def test_the_family_table_suits_a_phone_and_long_families(self):
        saved = self.add(chart([person("A")] * 12))
        self.sign_in("viewer")
        family = self.page(saved).content.decode().split('id="family"')[1]
        family = family.split("</section>")[0]
        self.assertIn('<table class="list">', family)
        self.assertEqual(family.count('<td class="count nowrap">'), 12)
        self.assertEqual(family.count('data-label="Status"'), 12)
        self.assertEqual(family.count('data-label="Effective heirs"'), 13)

    def test_shares_of_brothers_and_sisters_are_not_called_no_heirs(self):
        self.sign_in("officer")
        page = self.page(self.add(chart(heirBros="2", heirSis="1")))
        self.assertContains(
            page,
            "No spouse, parent or child is entered. "
            "The shares go to the brothers and sister.",
        )
        self.assertNotContains(page, "No heirs are entered.")
        self.assertContains(self.page(self.add(chart())), "No heirs are entered.")

    def test_gaps_who_died_and_the_shares_are_in_their_own_cells(self):
        dead = person("Sample One", wife=1, sons=2)
        d = chart([dead, person("Sample Two")], heirPurchaserName="", heirPurchaserDod="")
        self.sign_in("viewer")
        page = self.page(self.add(d))
        cells = [
            "<dt>Deceased owner (purchaser)</dt><dd>Name not entered (Father)</dd>",
            "<dt>Date of death</dt><dd>Not entered</dd>",
            '<td data-label="Status">Deceased (04/03/2015) → 3 legal heirs '
            "[Wife:1, Sons:2]</td>",
            '<td class="num" data-label="Effective heirs">3</td>',
            '<td class="num" data-label="Share"><span><b>1/2</b>'
            '<small class="under">each 1/6</small></span></td>',
        ]
        for cell in cells:
            with self.subTest(cell=cell):
                self.assertContains(page, cell, count=1)

    def test_nobody_else_can_open_it(self):
        saved = self.add()
        self.client.logout()
        self.assertEqual(self.page(saved).status_code, 302)
        self.sign_in("other")
        self.assertEqual(self.page(saved).status_code, 404)
        records = self.client.get(reverse("records"))
        self.assertNotContains(records, "Heirs and shares")
        self.sign_in("boss")  # an administrator belongs to no office
        self.assertEqual(self.page(saved).status_code, 403)

    def test_it_only_shows_and_never_changes(self):
        saved = self.add()
        self.sign_in("officer")
        url = reverse("record_heirs", args=[saved.pk])
        self.assertEqual(self.client.post(url).status_code, 405)

    def test_only_saved_heir_charts_open(self):
        lease = self.add(data=item(chart()) | {"tab": "lease"})
        entry = self.add(area=sheetstore.ENTRY)
        deleted = self.add(deleted=True)
        colleague = User.objects.get(username="officer")
        private = self.add(owner=colleague, area="sheetSave.heir")
        self.sign_in("staff")
        for saved in (lease, entry, deleted, private):
            self.assertEqual(self.page(saved).status_code, 404)
        for pk in ("0", "9" * 30):
            url = reverse("record_heirs", args=[1]).replace("1", pk)
            self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get(reverse("records")), "Heirs and shares")

    def test_approval_is_shown(self):
        officer = User.objects.get(username="officer")
        saved = self.add(
            status=SheetItem.APPROVED, approved_by=officer, approved_at=timezone.now()
        )
        self.sign_in("viewer")
        page = self.page(saved)
        self.assertContains(page, "tag approved")
        self.assertContains(page, officer.display_name)
        self.assertNotContains(page, "Not approved yet")

    def test_a_damaged_chart_says_so(self):
        for text in ('{"v":1,"d":{}}', '{"v":1,"d":{"f":"\\ud800"}}'):
            saved = self.add(data=item(chart()) | {"text": text})
            self.sign_in("staff")
            self.assertContains(self.page(saved), "could not be worked out")

    def test_page_code_in_a_name_cannot_run(self):
        d = chart([person("<script>x</script>")], heirPurchaserName="<b>y</b>")
        saved = self.add(d, title="<i>z</i>")
        self.sign_in("staff")
        page = self.page(saved).content.decode()
        for code in ("<script>x", "<b>y", "<i>z"):
            self.assertNotIn(code, page)

    def test_no_owner_chosen(self):
        saved = self.add(chart(heirQ1=""))
        self.sign_in("staff")
        page = self.page(saved)
        self.assertContains(page, "Select who purchased the property")
        self.assertIsNone(re.search(r"\(\)", page.content.decode()))
