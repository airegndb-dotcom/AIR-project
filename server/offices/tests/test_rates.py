import base64
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from offices import inspection, rates, sheetstore
from offices.models import HistoryEntry, Office, RateSchedule, User

from .test_access import Base
from .test_inspection import CASES, entry
from .test_sheetstore import PAGE

ORDER = "Proc. No. TEST/1/2026 dated 01.08.2026"
SOURCE = settings.BASE_DIR.parent / "src/building-inspection.html"


def invented(add=100):
    """Made-up rates for tests: the built-in ones and a fixed amount more."""
    return {
        kind: [[rate + add for rate in place] for place in places]
        for kind, places in inspection.BUILT_IN.rates.items()
    }


def second(add=100):
    return inspection.Schedule(date(2026, 8, 16), date(2027, 8, 15), ORDER, invented(add))


class PageMatchTests(SimpleTestCase):
    """The offline sheet has its own copy of the first schedule, so they are compared."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.page = SOURCE.read_text("utf-8")
        block = re.search(r"const TYPES=\{\n(.*?)\n\};", cls.page, re.DOTALL)[1]
        cls.types = dict(re.findall(r"^  (\w+):(\{.*?\]\]\)\})", block, re.M | re.S))
        cls.load_bearing = re.search(r"const LB=(\[.*?\]\]);", cls.page)[1]

    def test_rates_are_those_of_the_page(self):
        found = {
            kind: json.loads(re.search(r"(\[\s*\[[0-9, \[\]\s]+\]\s*\])\)\}$", text)[1])
            for kind, text in self.types.items()
        }
        self.assertEqual(found, inspection.BUILT_IN.rates)
        self.assertEqual(rates.COUNT, 45 * 3)

    def test_period_and_order_are_those_of_the_page(self):
        self.assertIn(f"<b>{rates.period(inspection.BUILT_IN)}</b>Rate period", self.page)
        self.assertIn(f">{inspection.BUILT_IN.reference}</span>", self.page)

    def test_names_are_those_of_the_page(self):
        places = json.loads(re.search(r"const LOCS=(\[.*?\]);", self.page)[1])
        self.assertEqual(places, list(rates.PLACES))
        self.assertEqual(list(self.types), list(rates.NAMES))
        for kind, text in self.types.items():
            classes = re.findall(r'\["([^"]+)","([^"]+)",[0-9.]+\]', text)
            if "mk(LB" in text:
                first = json.loads(self.load_bearing)
                classes = [(code, name) for code, name, _ in first] + classes
            title, names = rates.NAMES[kind]
            with self.subTest(kind=kind):
                self.assertEqual(re.search('name:"([^"]+)"', text)[1], title)
                shown = [n if c == "—" else f"{c} · {n}" for c, n in classes]
                self.assertEqual(shown, list(names))

    def test_the_page_reads_what_the_server_sends(self):
        self.assertIn(rates.HOOK, self.page)


class ChooseTests(SimpleTestCase):
    def test_the_date_decides(self):
        first, new = inspection.BUILT_IN, second()
        later = new._replace(start=date(2028, 1, 1), end=date(2028, 12, 31))
        for day, expected in [
            (None, first),
            (date(2020, 1, 1), first),
            (date(2026, 8, 15), first),
            (date(2026, 8, 16), new),
            (date(2027, 8, 15), new),
            (date(2027, 10, 1), new),  # not covered: the one before it
            (date(2028, 1, 1), later),
            (date(2040, 1, 1), later),
        ]:
            with self.subTest(day=day):
                chosen = inspection.choose([later, new, first], day)
                self.assertEqual(chosen.start, expected.start)

    def test_check_uses_the_schedule_for_the_date(self):
        both = [inspection.BUILT_IN, second()]
        self.assertEqual(inspection.check(entry(), both)["differs"], [])
        # 500 x (2130 + 100) x 0.99 x 0.99 = 10,92,811.5
        result = inspection.check(entry(date="2026-08-16"), both)
        self.assertEqual(result["value"], 1092812)
        self.assertEqual(result["differs"], ["value", "total"])
        # Nothing changes for any earlier inspection, nor without a second schedule.
        for case in CASES:
            self.assertEqual(inspection.check(case, both)["differs"], [])
        self.assertEqual(inspection.check(entry(date="2026-08-16"))["differs"], [])

    def test_dates_that_make_no_sense(self):
        for odd in ("x", "20260816", "2026-02-30", "2026-8-1", "2026-08-16\n", 5, [1]):
            with self.subTest(odd=odd), self.assertRaises(ValueError):
                inspection.check(entry(date=odd))
        for empty in ("", None):
            self.assertEqual(inspection.check(entry(date=empty))["differs"], [])

    def test_change_in_rupees_and_percent(self):
        for new, old, text in [
            (2130, 2130, "No change"),
            (2180, 2130, "+₹ 50 (+2.3%)"),
            (2000, 2130, "−₹ 130 (−6.1%)"),
            (2001, 2000, "+₹ 1 (+0.1%)"),
            (4000, 2000, "+₹ 2000 (+100.0%)"),
        ]:
            self.assertEqual(rates.note(new, old), text)


class RateBase(Base):
    def draft(self):
        self.sign_in("boss")
        self.client.post(reverse("rate_new"))
        return RateSchedule.objects.get(published_at=None)

    def form(self, draft, values=None, **changes):
        values = values or draft.rates
        boxes = {
            f"{kind}-{p}-{c}": str(rate)
            for kind, places in values.items()
            for p, place in enumerate(places)
            for c, rate in enumerate(place)
        }
        details = {"start": draft.start, "end": draft.end, "reference": ORDER}
        return boxes | details | {"version": draft.version} | changes

    def edit(self, draft, values=None, **changes):
        url = reverse("rate_detail", args=[draft.pk])
        answer = self.client.post(url, self.form(draft, values, **changes))
        draft.refresh_from_db()
        return answer

    def publish(self, draft, **changes):
        url = reverse("rate_publish", args=[draft.pk])
        data = {"version": draft.version, "checked": "1"} | changes
        answer = self.client.post(url, data, follow=True)
        draft.refresh_from_db()
        return answer

    def published(self, add=100, **changes):
        draft = self.draft()
        self.assertEqual(self.edit(draft, invented(add), **changes).status_code, 302)
        self.publish(draft)
        self.assertIsNotNone(draft.published_at)
        return draft


class RateAdminTests(RateBase):
    def test_only_administrators(self):
        draft = self.draft()
        urls = [reverse("rate_list"), reverse("rate_new"), reverse("rate_built_in")]
        urls += [reverse(n, args=[draft.pk]) for n in ("rate_detail", "rate_publish")]
        for name in ("officer", "staff", "viewer"):
            self.sign_in(name)
            for url in urls:
                with self.subTest(name=name, url=url):
                    self.assertEqual(self.client.get(url).status_code, 403)
                    self.assertEqual(self.client.post(url, {}).status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(urls[0]).status_code, 302)

    def test_a_draft_is_a_copy_of_the_latest(self):
        draft = self.draft()
        self.assertEqual(draft.rates, inspection.BUILT_IN.rates)
        self.assertEqual((draft.start, draft.end), (date(2026, 8, 16), date(2027, 8, 15)))
        self.assertEqual((draft.reference, draft.created_by.username), ("", "boss"))
        self.assertEqual(self.draft(), draft)  # there is one draft at a time
        self.edit(draft, invented(7))
        self.publish(draft)
        newer = self.draft()
        self.assertEqual(newer.rates, invented(7))
        self.assertEqual(newer.start, date(2027, 8, 16))

    def test_every_rate_has_a_box_and_its_change(self):
        draft = self.draft()
        values = invented(0)
        values["rcc"][0][0] = 2180
        self.edit(draft, values)
        self.assertEqual(draft.rates, values)
        page = self.client.get(reverse("rate_detail", args=[draft.pk])).content.decode()
        self.assertEqual(page.count("data-old="), 135)
        self.assertEqual(page.count("+₹ 50 (+2.3%)"), 1)
        self.assertEqual(page.count("No change"), 134)
        page = self.client.get(reverse("rate_publish", args=[draft.pk]))
        self.assertContains(page, "1 of 135 rates")

    def test_only_whole_positive_rupees(self):
        draft = self.draft()
        for odd in ("", "0", "-5", "12.5", "1,500", "1e3", "x", "٣", "1234567", "<b>"):
            with self.subTest(odd=odd):
                answer = self.edit(draft, **{"rcc-0-0": odd, "madras-1-1": "1600"})
                self.assertEqual(answer.status_code, 400)
                self.assertContains(answer, "1 of the rates below", status_code=400)
                self.assertContains(answer, 'value="1600"', status_code=400)
                self.assertNotContains(answer, "<b>&", status_code=400)
                self.assertEqual((draft.version, draft.rates), (1, invented(0)))
        missing = self.form(draft)
        del missing["godown-2-3"]
        answer = self.client.post(reverse("rate_detail", args=[draft.pk]), missing)
        self.assertEqual(answer.status_code, 400)

    def test_periods_do_not_overlap(self):
        draft = self.draft()
        for start, end in [
            ("2026-08-15", "2027-08-15"),
            ("2025-01-01", "2025-08-16"),
            ("2025-01-01", "2027-01-01"),
            ("2025-09-01", "2025-09-02"),
        ]:
            with self.subTest(start=start):
                answer = self.edit(draft, start=start, end=end)
                self.assertContains(answer, "overlap the published", status_code=400)
        answer = self.edit(draft, start="2027-01-01", end="2026-12-31")
        self.assertContains(answer, "before the first day", status_code=400)
        # It is checked again when publishing, in case another was published meanwhile.
        self.edit(draft)
        user = User.objects.get(username="boss")
        other = RateSchedule.objects.create(
            start=date(2027, 8, 15),
            end=date(2028, 8, 14),
            reference=ORDER,
            rates=invented(),
            created_by=user,
            published_by=user,
            published_at=draft.created_at,
        )
        self.assertContains(self.publish(draft), "overlap the published rates")
        self.assertIsNone(draft.published_at)
        self.assertEqual(rates.published(), [inspection.BUILT_IN, other])

    def test_publishing_needs_the_order_and_a_confirmation(self):
        draft = self.draft()
        self.assertContains(self.publish(draft), "Enter the order")
        self.edit(draft)
        self.assertContains(self.publish(draft, checked=""), "Tick the box")
        self.assertContains(self.publish(draft, version="1"), "have changed")
        self.client.get(reverse("rate_publish", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertIsNone(draft.published_at)

    def test_an_older_page_never_overwrites_newer_work(self):
        draft = self.draft()
        self.edit(draft, invented(5))
        answer = self.edit(draft, invented(9), version=1)
        self.assertContains(answer, "Someone else changed", status_code=400)
        self.assertEqual(draft.rates, invented(5))

    def test_published_rates_never_change(self):
        s = self.published()
        self.assertEqual(self.edit(s, invented(1)).status_code, 302)
        self.assertEqual(s.rates, invented())
        self.assertContains(self.publish(s), "published already")
        for change in (s.save, s.delete):
            with self.assertRaises(ValueError):
                change()
        page = self.client.get(reverse("rate_detail", args=[s.pk]))
        self.assertNotContains(page, "<input name=")
        self.assertContains(page, "+₹ 100", count=135)

    def test_publishing_is_in_the_history_of_every_office(self):
        s = self.published()
        found = HistoryEntry.objects.filter(action="Building rates published")
        self.assertEqual({h.office for h in found}, set(Office.objects.all()))
        for h in found:
            self.assertIn("boss", h.who)
            self.assertIn("16.08.2026 to 15.08.2027", h.detail)
            self.assertIn("135 of 135", h.detail)
        self.assertEqual(s.published_by.username, "boss")

    def test_a_gap_is_pointed_out(self):
        draft = self.draft()
        self.edit(draft, start="2026-09-01")
        page = self.client.get(reverse("rate_publish", args=[draft.pk]))
        self.assertContains(page, "No rates cover 16.08.2026 to 31.08.2026")

    def test_records_use_the_rates_for_the_date(self):
        staff = User.objects.get(username="staff")
        old = entry(date="2026-09-01")  # saved while the first rates were all there was
        for data in (entry(), old, entry(date="2026-09-01", docFull="3/2026", value=5)):
            _, title = sheetstore._clean(sheetstore.INSPECTION, data)
            staff.office.sheetitem_set.create(
                area=sheetstore.INSPECTION,
                key=sheetstore.uuid.uuid4(),
                title=title,
                data=data,
                updated_by=staff,
            )
        self.published()
        self.sign_in("staff")
        page = self.client.get(reverse("records"))
        self.assertContains(page, "Figures checked", count=1)
        self.assertContains(page, "Saved with the building rates for 16.08.2025", count=1)
        self.assertContains(page, "Figures differ from the rules: value, total", count=1)
        # The saved entry itself stays as it was.
        self.assertTrue(staff.office.sheetitem_set.filter(data=old).exists())


class SheetTests(RateBase):
    def frame(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "sheet.html"
        path.write_text(PAGE, "utf-8")
        with override_settings(SHEET_FILE=path):
            self.sign_in("viewer")
            page = self.client.get(reverse("sheet_file")).content.decode()
        return base64.b64decode(sheetstore.FRAME.search(page)[2]).decode()

    def test_the_page_gets_published_rates_only(self):
        draft = self.draft()
        self.edit(draft, invented(), reference="</script><b>Order")
        self.assertNotIn(rates.HOOK, self.frame())
        self.sign_in("boss")
        self.publish(draft)
        frame = self.frame()
        self.assertEqual(frame.count("</script>"), 2)
        sent = json.loads(frame.split(rates.HOOK + "=")[1].split("</script>")[0])
        self.assertEqual(
            sent,
            [
                {
                    "from": "2026-08-16",
                    "to": "2027-08-15",
                    "ref": "</script><b>Order",
                    "rates": invented(),
                }
            ],
        )

    def test_an_older_sheet_is_pointed_out(self):
        self.assertFalse(sheetstore.uses_rates(PAGE.encode()))
        inner = base64.b64encode(SOURCE.read_bytes()).decode()
        page = f'<script type="text/plain" id="biB64">{inner}</script>'
        self.assertTrue(sheetstore.uses_rates(page.encode()))
        path = Path(self.enterContext(TemporaryDirectory())) / "sheet.html"
        self.sign_in("boss")
        for text, count in ((PAGE, 1), (page, 0)):
            path.write_text(text, "utf-8")
            with override_settings(SHEET_FILE=path):
                answer = self.client.get(reverse("rate_list"))
            self.assertContains(answer, "is an older one", count=count)
