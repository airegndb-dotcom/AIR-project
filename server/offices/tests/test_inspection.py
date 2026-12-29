import copy
import json
import math
import time
from pathlib import Path

from django.test import SimpleTestCase

from offices.inspection import FIGURES, MAX_ROWS, check

CASES = json.loads((Path(__file__).parent / "inspection_cases.json").read_text("utf-8"))


def entry(row=None, **changes):
    """500 sq.ft of class A, 2 years old: 500 x 2130 x 0.99 x 0.99 = 10,43,806.5.

    The page gets just under the half rupee, so it shows 10,43,806.
    """
    row = {"id": 1, "desc": "Ground floor", "type": "rcc", "cls": "0"} | {
        "basis": "sba",
        "area": "500",
        "age": "2",
        **(row or {}),
    }
    data = {
        "docFull": "1/2026",
        "doc": "1",
        "date": "2026-01-15",
        "loc": 0,
        "btype": "house",
        "village": "",
        "street": "",
        "cls": "",
        "gv": "7100",
        "extent": "1200",
        "dland": "",
        "dbldg": "",
        "comp": 0,
        "nature": "sale",
        "share": False,
        "sn": "",
        "sd": "",
        "rows": [row],
        "area": 500,
        "value": 1043806,
        "land": 8520000,
        "total": 9563806,
        "saved": 0,
    }
    return data | changes


class SheetMatchTests(SimpleTestCase):
    def test_every_figure_matches_the_sheet(self):
        self.assertGreaterEqual(len(CASES), 300)
        for number, case in enumerate(CASES):
            with self.subTest(case=number, data=case):
                result = check(case)
                self.assertEqual(result["differs"], [])
                self.assertEqual(
                    {k: float(result[k]) for k in FIGURES},
                    {k: float(case[k]) for k in FIGURES},
                )

    def test_the_cases_cover_every_rate(self):
        rates = {
            (r["type"], int(r["cls"]), c["loc"])
            for c in CASES
            for r in c["rows"]
            if len(c["rows"]) == 1
        }
        self.assertEqual(len(rates), 45 * 3)


class CheckTests(SimpleTestCase):
    def test_worked_out_by_hand(self):
        # A half share, with the building shown as 5,00,000: 21,903 short.
        # Duty 1,533 + 438 = 1,971; 29 up to 2,000 is under 200, so 500 more.
        data = entry(share=True, sn="1", sd="2", dbldg="500000")
        self.assertEqual(
            check(data),
            {
                "area": 500,
                "value": 1043806,
                "land": 4260000,
                "total": 4781903,
                "comp": 529,
                "differs": ["land", "total", "comp"],
            },
        )

    def test_unchanged_entry_has_no_differences(self):
        self.assertEqual(check(entry())["differs"], [])

    def test_names_each_changed_figure(self):
        good = CASES[0]
        for name in FIGURES:
            for change in (1, -1, 0.5):
                with self.subTest(name=name, change=change):
                    data = good | {name: good[name] + change}
                    self.assertEqual(check(data)["differs"], [name])

    def test_changed_details_are_noticed(self):
        self.assertIn("value", check(entry({"area": "400"}))["differs"])
        self.assertIn("land", check(entry(gv="7000"))["differs"])
        self.assertIn("comp", check(entry(dland="1"))["differs"])

    def test_the_entry_is_not_changed(self):
        data = entry()
        before = copy.deepcopy(data)
        check(data)
        self.assertEqual(data, before)

    def test_result_can_be_sent_as_json(self):
        json.dumps([check(c) for c in CASES], allow_nan=False)


class MalformedTests(SimpleTestCase):
    ODD = (
        None,
        True,
        [],
        {},
        [1],
        b"1",
        math.nan,
        math.inf,
        -math.inf,
        10**400,
        "NaN",
        "Infinity",
        "-inf",
        "1_000",
        "1,000",
        " 1",
        "1\n",
        "٣",
        "0x10",
        "1e999",
        "1e9999999999",
        "9" * 1_000_000,
        "x",
        "__proto__",
        "\ud800",
    )

    def refuse(self, data):
        with self.assertRaises(ValueError) as caught:
            check(data)
        self.assertIs(type(caught.exception), ValueError)

    def test_not_an_entry(self):
        for data in (None, [], "x", 1, {}, {"rows": []}):
            with self.subTest(data=data):
                self.refuse(data)

    def test_missing_or_wrong_fields(self):
        names = ["loc", "nature", "btype", "share", "rows", *FIGURES]
        names += ["gv", "extent", "dland", "dbldg", "sn", "sd"]
        for name in names:
            data = entry()
            del data[name]
            with self.subTest(missing=name):
                self.refuse(data)
            for odd in self.ODD:
                if (name, odd) in (("share", True), ("rows", [])):
                    continue
                with self.subTest(name=name, odd=repr(odd)[:30]):
                    self.refuse(entry(**{name: odd}))

    def test_missing_or_wrong_fields_in_a_row(self):
        for name in ("type", "cls", "basis", "area", "age"):
            data = entry()
            del data["rows"][0][name]
            with self.subTest(missing=name):
                self.refuse(data)
            for odd in self.ODD:
                with self.subTest(name=name, odd=repr(odd)[:30]):
                    self.refuse(entry({name: odd}))

    def test_unknown_categories(self):
        for data in (
            entry(loc=3),
            entry(loc=-1),
            entry(loc="0"),
            entry(btype="shed"),
            entry(btype=["house"]),
            entry(nature="gift"),
            entry({"type": "thatch"}),
            entry({"cls": "11"}),
            entry({"cls": -1}),
            entry({"type": "lig", "cls": "1"}),
            entry({"basis": "plinth"}),
        ):
            with self.subTest(data=data):
                self.refuse(data)

    def test_figures_too_large_to_work_out(self):
        self.refuse(entry({"area": "1e308"}))
        self.refuse(entry({"area": "1e308", "type": "hig", "basis": "carpet"}))
        self.refuse(entry(gv="9" * 60, extent="1e300"))
        self.refuse(entry(share=True, sn="9" * 60, sd="9" * 60, extent="1e305"))

    def test_hostile_input_is_quick(self):
        row = entry()["rows"][0]
        slow = [
            entry(rows=[row] * MAX_ROWS),
            entry(rows=[row | {"age": "1e300"}] * MAX_ROWS),
            entry(rows=[row] * 1_000_000),
            entry(rows=[None] * 1_000_000),
            entry(gv="1" * 5_000_000),
            entry(gv="1" * 5_000_000 + "x"),
            entry(btype="x" * 5_000_000),
        ]
        start = time.monotonic()
        for data in slow:
            try:
                check(data)
            except ValueError:
                pass
        self.assertLess(time.monotonic() - start, 1)
