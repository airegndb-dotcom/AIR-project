"""Amounts as people type them. Nothing typed may be left out, changed or guessed."""

from django.test import SimpleTestCase
from django.urls import reverse

from offices.amounts import read
from offices.forms import plain
from offices.models import LeaseCase

from .test_access import FORM, Base

LAKH = ("100000", "1,00,000", "100,000", "1,00,000/-", "1,00,000 /-", "₹ 1,00,000")
LAKH += ("Rs. 1,00,000", "Rs.1,00,000/-", "rs 100000", "INR 1,00,000.00", "1 00 000")
LAKH += ("₹1\u00a000\u00a0000", " 1,00,000 ", "0100000")
UNCLEAR = ("1,5", "1.00.000", "1,00,00", "1,0000", "1,00 000", "1.", ".5", "1e5", "1_000")
UNCLEAR += ("5%", "one", "1/2", "1,00,000-", "Rs", "٣", "1+1", "1 5", "nan", "inf", "--1")
UNCLEAR += ("Rs. .5", "1,00,000/-/-", "₹", ",100", "1" * 61, "12,345,67")


class ReadTests(SimpleTestCase):
    def test_usual_ways_of_writing(self):
        for text in LAKH:
            self.assertEqual(read(text), 100000, text)
        for text, number in (("12,34,567.50", 1234567.5), ("1,234,567", 1234567)):
            self.assertEqual(float(read(text)), number, text)
        self.assertEqual(read("-5"), -5)
        self.assertEqual(read("−5"), -5)

    def test_what_is_not_clear_is_refused(self):
        for text in UNCLEAR:
            self.assertIsNone(read(text), text)

    def test_a_saved_number_can_be_read_again(self):
        for number in (0.0, 25000.0, 2.75, 1e12, 0.00001, 123456789.123):
            self.assertEqual(float(read(plain(number))), number)


class LeaseAmountTests(Base):
    def send(self, **changes):
        self.sign_in("staff")
        return self.client.post(reverse("case_new"), FORM | changes)

    def test_a_deposit_is_read_or_refused_but_never_left_out(self):
        for text in LAKH:
            with self.subTest(text=text):
                self.assertEqual(self.send(pay_amount=[text]).status_code, 302)
                case = LeaseCase.objects.latest("pk")
                self.assertEqual(case.inputs["payments"], [["Advance", 100000]])
        before = LeaseCase.objects.count()
        for text in (*UNCLEAR, "", " ", "-5"):
            with self.subTest(text=text):
                page = self.send(pay_amount=[text])
                self.assertContains(page, '<a href="#pay-1">Payment 1: ', status_code=400)
                self.assertContains(page, 'id="pay-1"', status_code=400)
                self.assertEqual(page.context["inputs"].payment_rows[0]["amount"], text)
        for odd in ({"pay_amount": []}, {"pay_type": []}, {"pay_type": ["Premium"] * 2}):
            self.assertEqual(self.send(**odd).status_code, 400)
        self.assertEqual(LeaseCase.objects.count(), before)

    def test_every_number_box_reads_the_same(self):
        boxes = ("monthly_rent", "extent", "car_rate", "bike_rate", "maint_rate")
        boxes += ("maint_fixed", "stamp_paid", "car_count", "bike_count")
        for name in boxes:
            with self.subTest(name=name):
                self.assertEqual(self.send(**{name: "Rs. 1,00,000/-"}).status_code, 302)
                self.assertEqual(LeaseCase.objects.latest("pk").inputs[name], 100000)
                page = self.send(**{name: "1.00.000"})
                self.assertContains(page, 'value="1.00.000"', status_code=400)
                self.assertContains(page, "cannot be read as a number", status_code=400)
        # Half a car, or an increase every one and a half years, would be rounded.
        for name in ("car_count", "bike_count", "esc_interval"):
            page = self.send(**{name: "1.5"})
            self.assertContains(page, "must be a whole number", status_code=400)

    def test_figures_that_do_not_count_are_named(self):
        self.sign_in("staff")
        for sent, words in (
            ({"car_rate": "1000"}, "“Car parking” is 0"),
            ({"car_rate": "1000"}, "Car parking rate (₹ / month) 1,000 is not used"),
            ({"maint_fixed": "500"}, "the maintenance basis is extent × rate"),
            ({"maint_rate": "5"}, "“Lease extent” is 0"),
            ({"maint_mode": "fixed", "maint_rate": "5"}, "is a fixed monthly amount"),
        ):
            page = self.client.post(reverse("preview"), FORM | sent)
            self.assertContains(page, words)
            page = self.client.post(reverse("case_new"), FORM | sent, follow=True)
            self.assertContains(page, words)
        self.assertNotContains(self.client.post(reverse("preview"), FORM), "not used")

    def test_a_rent_of_nothing_and_too_much_stamp_paid_are_named(self):
        self.sign_in("staff")
        zero, over = "Monthly rent is 0.", "is more than the stamp duty ₹"
        page = self.client.post(reverse("preview"), FORM)
        self.assertNotContains(page, zero)
        self.assertNotContains(page, over)
        self.assertContains(
            self.client.post(reverse("preview"), FORM | {"monthly_rent": "0"}), zero
        )
        page = self.client.post(reverse("preview"), FORM | {"stamp_paid": "9,00,000"})
        self.assertContains(page, f"Stamp already paid ₹ 9,00,000 {over}")
        self.assertContains(page, "so the total payable is below zero. Check the amount.")
        duty = page.context["r"]["duty"][1]["value"]
        for paid, count in ((duty, 0), (duty + 1, 1)):
            page = self.client.post(reverse("preview"), FORM | {"stamp_paid": str(paid)})
            self.assertContains(page, over, count=count)
            self.assertNotContains(page, "below zero")

    def test_an_increase_in_part_of_a_year_is_explained(self):
        self.sign_in("staff")
        for months, words in (("6", "every year."), ("18", "every 2 years.")):
            sent = {"escalation": "5", "esc_interval": months, "esc_unit": "month"}
            page = self.client.post(reverse("preview"), FORM | sent)
            self.assertContains(page, f"every {months} months counts as {words}")

    def test_paise_of_a_payment_are_in_the_history(self):
        case = self.make()
        self.sign_in("officer")
        url = reverse("case_edit", args=[case.pk])
        self.client.post(url, FORM | {"pay_amount": ["50000.50"], "version": 1})
        detail = case.historyentry_set.first().detail
        self.assertIn("₹ 50,000.5", detail)

    def test_without_dates_there_are_no_figures(self):
        self.sign_in("staff")
        page = self.client.post(reverse("preview"), FORM | {"end_date": ""})
        self.assertContains(page, "Enter the start date, end date and rent")
        self.assertNotContains(page, "Total payable")

    def test_long_text_is_not_cut_by_the_browser(self):
        self.sign_in("staff")
        self.assertNotContains(self.client.get(reverse("case_new")), "maxlength")
        page = self.send(lessor="x" * 201)
        self.assertContains(page, "x" * 201, status_code=400)
