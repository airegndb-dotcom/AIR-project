"""Lease calculation, matching the "Lease Calculation" tab of src/sheet.html.

The arithmetic is done in the same order as the sheet, so the figures agree.
tests/test_lease.py checks this against figures taken from the sheet itself.
Change RULES_VERSION whenever a rate or rule below changes.
"""

import calendar
import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

RULES_VERSION = "sheet-0.6"
REGISTRATION_FEE_CAP = 40000
BANK_GUARANTEE_RATE = 0.024
HOW_RENT = (
    "Amount = monthly rent × months + monthly rent ÷ 30 × days. Amounts are worked "
    "out in full and then shown in whole rupees."
)
HOW_TAX = "Service tax is on the rent and parking."
REVERSE_GUARANTEE = "Bank Guarantee Reverse"
PAYMENT_TYPES = [
    ("Advance", "Advance (Lessee → Lessor)"),
    ("Security Deposit", "Security Deposit (Lessee → Lessor)"),
    ("Premium", "Premium (Lessee → Lessor)"),
    ("Caution Deposit", "Caution Deposit (Lessee → Lessor)"),
    ("Royalties", "Royalties (Lessee → Lessor)"),
    ("Bank Guarantee", "Bank Guarantee (Lessee → Lessor)"),
    (REVERSE_GUARANTEE, "Bank Guarantee (Lessor → Lessee)"),
]


def round_half_up(n):
    return math.floor(n + 0.5)


def fixed(n, places):
    step = Decimal(1).scaleb(-places)
    return str(Decimal(n).quantize(step, rounding=ROUND_HALF_UP))


def group(digits):
    """Indian commas: 1234567 -> 12,34,567."""
    head, tail = digits[:-3], digits[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return ",".join([*parts, tail])


def inr(n):
    text = "₹ " + group(str(round_half_up(abs(n))))
    return "-" + text if n < 0 else text


def inr_rate(n):
    """A rate as it was typed, like inrRate() in the sheet: ₹ 2.75, ₹ 1,000."""
    paise = round_half_up(abs(n) * 100)
    part = f"{paise % 100:02}".rstrip("0")
    return ("-" if n < 0 and paise else "") + inr(paise // 100) + (part and "." + part)


def quantity(n):
    whole, _, part = fixed(n, 3).partition(".")
    part = part.rstrip("0")
    return group(whole) + ("." + part if part else "")


def percent(rate):
    """Up to 2 decimals and no needless zeros: 5, 2.25, 12.5."""
    whole, _, part = fixed(rate * 100, 2).partition(".")
    part = part.rstrip("0")
    return whole + ("." + part if part else "")


def add_months(start, months):
    """Same day `months` later, or the last day of that month."""
    year, month0 = divmod(start.year * 12 + start.month - 1 + months, 12)
    last = calendar.monthrange(year, month0 + 1)[1]
    return date(year, month0 + 1, min(start.day, last))


def term(start, end):
    """Years, months and days, counting both the start and the end date."""
    after = end + timedelta(days=1)
    total = (after.year - start.year) * 12 + after.month - start.month
    if add_months(start, total) > after:
        total -= 1
    return total // 12, total % 12, (after - add_months(start, total)).days


def explain(data, result):
    """The words beside the figures: what was typed, how the sums work, what to check.

    The same as in the Word report of the sheet: points() and body() in src/sheet.html.
    """
    every = f"{quantity(data['esc_interval'])} {data['esc_unit']}(s)"
    facts = [
        ("Monthly rent", inr_rate(data["monthly_rent"])),
        ("Rent increase", f"{quantity(data['escalation'])}% every {every}"),
        ("Lease extent", f"{quantity(data['extent'])} sq. ft"),
    ]
    points = []
    if not data["monthly_rent"]:
        points.append("The monthly rent is 0.")
    whole = 12 if data["esc_unit"] == "month" else 1
    if data["escalation"] and data["esc_interval"] % whole:
        points.append(
            f"The rent goes up only after whole years. “Increase every {every}” is "
            "rounded, as the rent table shows."
        )
    if any(x["label"].startswith("Net Stamp") and x["value"] < 0 for x in result["duty"]):
        points.append(
            "The net stamp duty is below zero, and this lowers the total payable."
        )
    paid = [n for kind, n in data["payments"] if kind != REVERSE_GUARANTEE]
    back = [n for kind, n in data["payments"] if kind == REVERSE_GUARANTEE]
    totals = [("Total (Lessee → Lessor, included in Grand Total)", sum(paid))]
    if back:
        note = "Bank Guarantee (Lessor → Lessee, not included in Grand Total)"
        totals.append((note, sum(back)))
    return {
        "facts": facts,
        "points": points,
        "rent": HOW_RENT,
        "tax": HOW_TAX if data["service_tax"] else "",
        "totals": totals,
    }


def slab(years):
    if years < 30:
        return "Below 30 years", 0.01
    if years <= 99:
        return "Above 30 years, below 99 years", 0.04
    return "Above 99 years", 0.07


def row(label, value, total=False):
    return {"label": label, "value": value, "total": total}


def calculate(data):
    years, months, days = term(data["start_date"], data["end_date"])
    periods = [(12, 0)] * years
    if months or days:
        periods.append((months, days))
    period_months = years * 12 + months

    every = max(1, round_half_up(data["esc_interval"]))
    if data["esc_unit"] == "month":
        every = max(1, round_half_up(every / 12))
    escalation = data["escalation"] / 100

    monthly = data["monthly_rent"]
    total_rent = 0
    rent = []
    for number, (m, d) in enumerate(periods, 1):
        rise = escalation if number > 1 and (number - 1) % every == 0 else 0
        monthly = monthly + monthly * rise
        amount = monthly * m + monthly / 30 * d
        total_rent += amount
        rent.append(
            {
                "year": number,
                "partial": m < 12 or d > 0,
                "escalation": percent(rise),
                "monthly": monthly,
                "months": m,
                "days": d,
                "amount": amount,
            }
        )

    car = data["car_count"] * data["car_rate"] * period_months
    bike = data["bike_count"] * data["bike_rate"] * period_months
    if data["maint_mode"] == "fixed":
        maintenance = data["maint_fixed"] * period_months
        maint_row = (
            "Maintenance (fixed rate × months)",
            None,
            data["maint_fixed"],
        )
    else:
        maintenance = data["extent"] * data["maint_rate"] * period_months
        maint_row = (
            "Maintenance (extent × rate × months)",
            data["extent"],
            data["maint_rate"],
        )
    charges = [
        {
            "label": label,
            "extent": extent,
            "rate": rate,
            "months": period_months,
            "amount": amount,
        }
        for (label, extent, rate), amount in [
            (
                (
                    "Car Parking (count × rate × months)",
                    data["car_count"],
                    data["car_rate"],
                ),
                car,
            ),
            (
                (
                    "Two-Wheeler Parking (count × rate × months)",
                    data["bike_count"],
                    data["bike_rate"],
                ),
                bike,
            ),
            (maint_row, maintenance),
        ]
    ]

    names = dict(PAYMENT_TYPES)
    deposits = guarantee = reverse = 0
    payments = []
    for kind, amount in data["payments"]:
        payments.append({"label": names[kind], "amount": amount})
        if kind == REVERSE_GUARANTEE:
            reverse += amount
        else:
            deposits += amount
        if kind == "Bank Guarantee":
            guarantee += amount

    tax_rate = data["service_tax"] / 100
    service_tax = (total_rent + car + bike) * tax_rate
    grand = total_rent + car + bike + maintenance + service_tax + deposits

    slab_label, stamp_rate = slab(years + (months * 31 + days) / 372)
    stamp = grand * stamp_rate
    fee_raw = grand * 0.01
    fee = min(fee_raw, REGISTRATION_FEE_CAP)
    net_stamp = stamp - data["stamp_paid"]
    duty_forward = guarantee * BANK_GUARANTEE_RATE
    duty_reverse = reverse * BANK_GUARANTEE_RATE
    payable = net_stamp + fee + duty_forward + duty_reverse
    pct = fixed(stamp_rate * 100, 0)
    capped = ", capped" if fee_raw > REGISTRATION_FEE_CAP else ""

    return {
        "rules": RULES_VERSION,
        "term": {"years": years, "months": months, "days": days},
        "period": f"{period_months} months" + (f" + {days} days" if days else ""),
        "slab": f"{slab_label} — Stamp Duty {pct}% of Grand Total, Registration "
        f"Fee 1% (Subject To Maximum {inr(REGISTRATION_FEE_CAP)})",
        "rent": rent,
        "total_rent": total_rent,
        "charges": charges,
        "payments": payments,
        "summary": [
            row(f"Total Rent (Years 1–{len(periods)})", total_rent),
            row("Maintenance", maintenance),
            row("Parking (Car + Two-Wheeler)", car + bike),
            row(
                f"Service Tax ({percent(tax_rate)}%)",
                service_tax,
            ),
            row("Deposits & Other Payments (Lessee → Lessor)", deposits),
            row("Grand Total", grand, True),
        ],
        "duty": [
            row("Grand Total (from Lease Calculation)", grand),
            row(f"Stamp Duty ({pct}% of Grand Total)", stamp),
            row("Stamp Already Paid (NJ)", data["stamp_paid"]),
            row("Net Stamp Duty Payable", net_stamp, True),
            row(f"Registration Fee (1% of Grand Total{capped})", fee),
            row(
                "Stamp Duty on Bank Guarantee — Lessee → Lessor "
                f"(2.4% of {inr(guarantee)})",
                duty_forward,
            ),
            row(
                "Stamp Duty on Bank Guarantee — Lessor → Lessee "
                f"(2.4% of {inr(reverse)})",
                duty_reverse,
            ),
            row(
                "Total Payable (Stamp Duty + Registration Fee + BG Stamp Duty)",
                payable,
                True,
            ),
        ],
        "grand_total": grand,
        "total_payable": payable,
    }
