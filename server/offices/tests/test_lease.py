import json
from datetime import date
from pathlib import Path

from django.test import SimpleTestCase

from offices.lease import calculate, inr, inr_rate, percent, quantity

CASES = json.loads((Path(__file__).parent / "lease_cases.json").read_text("utf-8"))


def as_sheet(result):
    """Lay the server's result out the way the sheet shows it."""
    rent = [
        [
            f"Year {r['year']}" + (" (partial)" if r["partial"] else ""),
            r["escalation"] + "%",
            inr(r["monthly"]),
            str(r["months"]),
            str(r["days"]),
            inr(r["amount"]),
        ]
        for r in result["rent"]
    ]
    return {
        "term": list(result["term"].values()),
        "period": result["period"],
        "slab": result["slab"],
        "rent": [rent[i] for i in sorted({0, len(rent) // 2, len(rent) - 1})],
        "rent_rows": len(rent),
        "total_rent": inr(result["total_rent"]),
        "charges": [
            [
                c["label"],
                "—" if c["extent"] is None else quantity(c["extent"]),
                inr_rate(c["rate"]),
                str(c["months"]),
                inr(c["amount"]),
            ]
            for c in result["charges"]
        ],
        "summary": [[r["label"], inr(r["value"])] for r in result["summary"]],
        "duty": [[r["label"], inr(r["value"])] for r in result["duty"]],
    }


class SheetMatchTests(SimpleTestCase):
    def test_percentages_have_up_to_two_decimals(self):
        rates = {
            0: "0",
            5: "5",
            2.25: "2.25",
            12.5: "12.5",
            10: "10",
            7.005: "7",
            100: "100",
        }
        for n, shown in rates.items():
            self.assertEqual(percent(n / 100), shown)

    def test_a_typed_rate_keeps_its_paise(self):
        rates = {0: "₹ 0", 2.75: "₹ 2.75", 1000: "₹ 1,000", 99.5: "₹ 99.5"}
        rates |= {1234567.05: "₹ 12,34,567.05", 0.999: "₹ 1", 2.754: "₹ 2.75"}
        for n, shown in rates.items():
            self.assertEqual(inr_rate(n), shown)

    def test_every_figure_matches_the_sheet(self):
        self.assertGreaterEqual(len(CASES), 300)
        for number, case in enumerate(CASES):
            data = dict(case["input"])
            for key in ("start_date", "end_date"):
                data[key] = date.fromisoformat(data[key])
            with self.subTest(case=number, data=case["input"]):
                self.assertEqual(as_sheet(calculate(data)), case["sheet"])
