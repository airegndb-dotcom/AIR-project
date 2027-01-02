import base64
import json
import re
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, BrokenBarrierError, Thread
from unittest.mock import patch

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import (
    Client,
    SimpleTestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone

from offices import inspection, rates, sheetstore
from offices.models import HistoryEntry, Office, RateSchedule, User
from offices.views import figures_note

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
        period = rates.period(inspection.BUILT_IN).replace("-", ".")
        self.assertIn(f"<b>{period}</b>Rate period", self.page)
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
        return rates.draft()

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
        names = ("detail", "publish", "withdraw", "discard")
        urls += [reverse(f"rate_{n}", args=[draft.pk]) for n in names]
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
        for usual in ("2130", "2,130", "₹ 2,130/-", "Rs. 2130.00"):
            self.assertEqual(self.edit(draft, **{"rcc-0-0": usual}).status_code, 302)
            self.assertEqual(draft.rates["rcc"][0][0], 2130)
        version, saved = draft.version, draft.rates
        long = "2130 typed with a long remark"
        page = self.edit(draft, **{"rcc-0-0": long})
        self.assertContains(page, f'value="{long}"', status_code=400)
        odds = ("", "0", "-5", "12.5", "1,5", "1.00.000", "1e3", "x", "٣", "1234567")
        for odd in (*odds, "<b>"):
            with self.subTest(odd=odd):
                answer = self.edit(draft, **{"rcc-0-0": odd, "madras-1-1": "1600"})
                self.assertEqual(answer.status_code, 400)
                self.assertContains(answer, "1 of the rates below", status_code=400)
                self.assertContains(answer, 'value="1600"', status_code=400)
                self.assertNotContains(answer, "<b>&", status_code=400)
                self.assertEqual((draft.version, draft.rates), (version, saved))
        missing = self.form(draft)
        del missing["godown-2-3"]
        answer = self.client.post(reverse("rate_detail", args=[draft.pk]), missing)
        self.assertEqual(answer.status_code, 400)

    def test_periods_do_not_overlap(self):
        draft = self.draft()
        for start, end in [
            ("2026-08-15", "2027-08-15"),
            ("2025-01-01", "2025-08-16"),
            ("2025-06-01", "2027-01-01"),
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
        page = self.publish(draft)
        self.assertContains(page, "overlap the published rates")
        self.assertContains(page, "Change the days, or withdraw those rates first.")
        draft = RateSchedule(pk=0, start=date(2026, 1, 1), end=date(2026, 2, 1))
        problem = rates.problem(draft)  # the built-in rates cannot be withdrawn
        self.assertRegex(problem, r"16-08-2025 to 15-08-2026\. Change the days\.$")
        self.assertIsNone(draft.published_at)
        self.assertEqual(rates.published(), [inspection.BUILT_IN, other])

    def test_publishing_needs_the_order_and_a_confirmation(self):
        draft = self.draft()
        self.assertContains(self.publish(draft), "Enter the order")
        self.edit(draft)
        url, words = self.url("publish", draft), "No rate is different from the ones before"
        self.assertContains(self.client.get(url), words)
        self.edit(draft, invented(5))
        self.assertNotContains(self.client.get(url), words)
        self.assertContains(self.publish(draft, checked=""), "Tick the box")
        self.assertContains(self.publish(draft, version="1"), "have changed")
        self.client.get(reverse("rate_publish", args=[draft.pk]))
        draft.refresh_from_db()
        self.assertIsNone(draft.published_at)

    def test_an_older_page_never_overwrites_newer_work(self):
        draft = self.draft()
        self.edit(draft, invented(5))
        answer = self.edit(draft, invented(9), version=1)
        self.assertContains(answer, "You, in another tab", status_code=400)
        self.assertEqual(draft.rates, invented(5))

    def test_replacing_the_work_of_someone_else_takes_a_second_save(self):
        draft = self.draft()
        url = self.url("detail", draft)
        self.edit(draft, invented(5))
        User.objects.create_user("second", role=User.ADMIN, must_change_password=False)
        self.client.force_login(User.objects.get(username="second"))
        page = self.client.post(url, self.form(draft, invented(9), version=1))
        for text in ("boss saved this draft", "not saved", 'value="2139"'):
            self.assertContains(page, text, status_code=400)
        draft.refresh_from_db()
        self.assertEqual((draft.rates, draft.version), (invented(5), 2))
        # The page that is shown now carries the version it warned about, and no later one.
        form = page.content.decode().partition('id="rates"')[2].partition("</form>")[0]
        self.assertIn('name="version" value="2"', form)
        self.client.post(url, self.form(draft, invented(7), version=2))
        page = self.edit(draft, invented(9), version=2)
        self.assertEqual((page.status_code, draft.rates), (400, invented(7)))
        self.assertRedirects(self.edit(draft, invented(9), version=3), url)
        self.assertEqual((draft.rates, draft.version), (invented(9), 4))
        self.assertEqual(draft.changed_by.username, "second")
        # The same form sent twice is not a conflict.
        self.assertRedirects(self.edit(draft, invented(9), version=3), url)
        self.assertEqual(draft.version, 4)

    def test_a_refused_form_is_marked_as_not_saved(self):
        draft = self.draft()
        url = self.url("detail", draft)
        self.assertNotContains(self.client.get(url), "data-unsaved")
        refused = [{"rcc-0-0": "x"}, {"version": 9}, {"start": "2026-08-15"}]
        for changes in refused:
            page = self.client.post(url, self.form(draft, invented(5), **changes))
            self.assertContains(page, " data-unsaved>", status_code=400)
        draft.discard(draft.created_by)
        page = self.client.post(url, self.form(draft, invented(5)))
        self.assertContains(page, " data-unsaved>", status_code=400)

    def test_published_rates_never_change(self):
        s = self.published()
        answer = self.edit(s, invented(1))
        self.assertContains(answer, "published already. Nothing was", status_code=400)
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
            self.assertIn("16-08-2026 to 15-08-2027", h.detail)
            self.assertIn("135 of 135", h.detail)
        self.assertEqual(s.published_by.username, "boss")

    def test_a_gap_is_pointed_out(self):
        draft = self.draft()
        self.edit(draft, start="2026-09-01")
        page = self.client.get(reverse("rate_publish", args=[draft.pk]))
        self.assertContains(page, "No rates cover 16-08-2026 to 31-08-2026")
        self.assertNotContains(page, "01-09-2027")

    def test_a_gap_before_the_next_rates_is_pointed_out(self):
        self.published(start="2027-08-16", end="2028-08-15")
        draft = self.draft()
        self.edit(draft, start="2026-08-16", end="2027-07-31")
        page = self.client.get(reverse("rate_publish", args=[draft.pk]))
        self.assertContains(page, "No rates cover", count=1)
        self.assertContains(page, "No rates cover 01-08-2027 to 15-08-2027")
        self.edit(draft, start="2026-08-16", end="2027-08-15")
        page = self.client.get(reverse("rate_publish", args=[draft.pk]))
        self.assertNotContains(page, "No rates cover")

    def test_a_long_period_is_refused(self):
        draft = self.draft()
        for end in ("2072-08-15", "2028-08-16"):
            answer = self.edit(draft, end=end)
            self.assertContains(answer, "longer than 2 years", status_code=400)
        # A draft from before this limit is stopped when publishing.
        RateSchedule.objects.filter(pk=draft.pk).update(
            end=date(2072, 8, 15), reference=ORDER
        )
        self.assertContains(self.publish(draft), "longer than 2 years")
        self.assertIsNone(draft.published_at)

    def test_a_period_other_than_a_year_is_pointed_out(self):
        draft = self.draft()
        url = reverse("rate_publish", args=[draft.pk])
        for end, warned in [
            ("2027-08-15", False),
            ("2027-08-14", True),
            ("2027-08-16", True),
            ("2028-08-15", True),
        ]:
            with self.subTest(end=end):
                self.assertEqual(self.edit(draft, end=end).status_code, 302)
                page = self.client.get(url)
                self.assertContains(page, "not one year", count=int(warned))
        self.assertContains(page, "731 days")
        self.assertContains(page, "would end on 15-08-2027")
        self.assertEqual(rates.last_day(date(2028, 2, 29)), date(2029, 2, 28))

    def test_the_order_is_needed_before_publishing(self):
        page = self.client.get(reverse("rate_detail", args=[self.draft().pk]))
        self.assertContains(page, "(needed before publishing)", count=1)
        self.assertNotContains(page, "(optional)")

    def test_a_refused_form_is_still_compared_with_the_saved_draft(self):
        first = self.published()
        draft = self.draft()
        answer = self.edit(draft, **{"start": "2025-01-01", "rcc-0-0": "x"})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(answer.context["before"], first)
        self.assertEqual(answer.context["s"].start, draft.start)

    def test_rates_are_never_compared_with_themselves(self):
        early = self.published(start="2024-08-16", end="2025-08-15")
        page = self.client.get(reverse("rate_detail", args=[early.pk]))
        self.assertIs(page.context["before"], inspection.BUILT_IN)
        self.assertContains(page, "+₹ 100", count=135)

    def test_one_draft_only(self):
        draft = self.draft()
        answer = self.client.post(reverse("rate_new"), follow=True)
        self.assertContains(answer, "You have started a draft already")
        self.assertEqual(answer.context["s"], draft)
        with self.assertRaises(IntegrityError), transaction.atomic():
            rates.new_draft(draft.created_by)

    def discard(self, draft, version=None):
        url = reverse("rate_discard", args=[draft.pk])
        return self.client.post(url, {"version": version or draft.version}, follow=True)

    def colleague(self):
        return User.objects.create_user("second", first_name="Second", role="admin")

    def test_a_draft_can_be_discarded(self):
        draft = self.draft()
        page = self.client.get(reverse("rate_detail", args=[draft.pk]))
        self.assertContains(page, 'data-confirm="Discard this draft?"')
        self.edit(draft)
        you = "You, in another tab or window, changed this draft."
        self.assertContains(self.discard(draft, 1), you)
        for person, name in ((self.colleague(), "Second"), (None, "Someone else")):
            RateSchedule.objects.filter(pk=draft.pk).update(changed_by=person)
            self.assertContains(self.discard(draft, 1), f"{name} changed this draft.")
        self.assertTrue(RateSchedule.objects.exists())
        page = self.discard(draft)
        self.assertContains(page, "The draft was discarded")
        # It stays in the list with who and when, and is not used.
        self.assertContains(page, "Discarded</span>")
        self.assertContains(page, "boss, ")
        self.assertIsNone(rates.draft())
        self.assertEqual(rates.for_page(), [])
        self.assertEqual(rates.published(), [inspection.BUILT_IN])
        self.assertContains(self.discard(draft), "discarded already")
        self.assertContains(self.publish(draft), "discarded already")
        with self.assertRaises(ValueError):
            draft.save()
        page = self.client.get(self.url("detail", draft))
        self.assertContains(page, "never used")
        self.assertContains(page, "Copy to a new draft")
        self.client.post(reverse("rate_new"), {"copy": draft.pk})
        self.assertEqual(rates.draft().reference, ORDER)
        self.discard(rates.draft())
        s = self.published()
        self.assertContains(self.discard(s), "so they were not discarded")
        self.assertEqual(rates.published(), [inspection.BUILT_IN, s])

    def test_typing_is_kept_when_someone_else_discards_the_draft(self):
        draft = self.draft()
        typed = self.form(draft, invented(5))
        draft.discard(draft.created_by)
        url = self.url("detail", draft)
        page = self.client.post(url, typed)
        text = "You, in another tab or window, discarded this draft. Nothing was saved."
        self.assertContains(page, text, status_code=400)
        second = self.colleague()
        RateSchedule.objects.filter(pk=draft.pk).update(withdrawn_by=second)
        page = self.client.post(url, typed)
        text = "Second discarded this draft. Nothing was saved."
        self.assertContains(page, text, status_code=400)
        self.assertContains(page, 'value="2135"', status_code=400)
        self.assertContains(page, ORDER, status_code=400)
        self.assertNotContains(page, "Discard this draft?", status_code=400)
        self.assertIsNone(rates.draft())
        self.assertContains(page, "To keep it as a new draft, press Save", status_code=400)
        # The form shown now can be saved as a new draft, unless there is one again.
        self.assertContains(page, 'name="again"', status_code=400)
        other = rates.new_draft(second)
        for again in ({}, {"again": "1"}, {"again": "2"}):
            name = "Second"
            if again == {"again": "2"}:
                name = "you, in another tab or window"
                RateSchedule.objects.filter(pk=other.pk).update(created_by=draft.created_by)
            page = self.client.post(url, typed | again)
            for text in (
                f"There is another draft now, started by {name}.",
                "Publish or discard that draft first, then press Save draft here.",
                f'<a href="{self.url("detail", other)}" target="_blank">',
                'value="2135"',
                'name="again"',
            ):
                self.assertContains(page, text, status_code=400)
            self.assertNotContains(page, "To keep it as a new draft", status_code=400)
        other.discard(draft.created_by)
        page = self.client.post(url, typed | {"again": "1", "rcc-0-0": "x"})
        self.assertContains(page, "1 of the rates below", status_code=400)
        page = self.client.post(url, typed | {"again": "1"})
        self.assertRedirects(page, self.url("detail", rates.draft()))
        self.assertEqual(rates.draft().rates, invented(5))
        draft.refresh_from_db()
        self.assertEqual(draft.rates, invented(0))

    def test_a_large_change_is_pointed_out(self):
        draft = self.draft()

        def page(**changes):
            self.edit(draft, **changes)
            return self.client.get(self.url("publish", draft))

        title = "More than 50% different from before"
        # 2130 x 1.5 = 3195 and 2130 x 0.5 = 1065 are just within.
        for rate, warned in ((3195, 0), (3196, 1), (1065, 0), (1064, 1)):
            with self.subTest(rate=rate):
                shown = page(**{"rcc-0-0": rate})
                self.assertContains(shown, title, count=warned)
        shown = page(**{"rcc-0-0": 21300, "godown-2-3": 115})
        self.assertContains(
            shown,
            "Independent – RCC roof, A · Load bearing – TW, "
            "Chennai &amp; other Corporations: ₹ 2130 → ₹ 21300",
        )
        self.assertContains(shown, "Other locations: ₹ 1150 → ₹ 115<")
        self.edit(draft, invented(9000))
        shown = self.client.get(self.url("publish", draft))
        self.assertContains(shown, "→", count=10)
        self.assertContains(shown, "and 125 more")

    def url(self, name, s):
        return reverse(f"rate_{name}", args=[s.pk])

    def withdraw(self, s, **changes):
        data = {"reason": "Rate for class A mistyped", "checked": "1"} | changes
        answer = self.client.post(self.url("withdraw", s), data, follow=True)
        s.refresh_from_db()
        return answer

    def test_withdrawing_asks_first(self):
        s = self.published()
        self.assertContains(self.client.get(self.url("detail", s)), "Withdraw…")
        page = self.client.get(self.url("withdraw", s))
        self.assertContains(page, "use the rates for 16-08-2025 to 15-08-2026")
        self.assertContains(page, "cannot be put back")
        answer = self.withdraw(s, reason="  ")
        self.assertContains(answer, "Give a reason", status_code=400)
        answer = self.withdraw(s, checked="")
        self.assertContains(answer, "Tick the box", status_code=400)
        self.assertContains(answer, 'value="Rate for class A mistyped"', status_code=400)
        self.assertIsNone(s.withdrawn_at)

    def test_withdrawn_rates_stay_with_who_when_and_why(self):
        s = self.published()
        self.assertContains(self.withdraw(s), "are withdrawn")
        self.assertEqual(s.withdrawn_by.username, "boss")
        self.assertEqual(
            (s.rates, rates.published()), (invented(), [inspection.BUILT_IN])
        )
        for url in (reverse("rate_list"), self.url("detail", s)):
            page = self.client.get(url)
            self.assertContains(page, "Rate for class A mistyped")
            self.assertContains(page, "Withdrawn")
            when = timezone.localtime(s.withdrawn_at).strftime("%d-%m-%Y %H:%M")
            self.assertContains(page, when)
        found = HistoryEntry.objects.filter(action="Building rates withdrawn")
        self.assertEqual({h.office for h in found}, set(Office.objects.all()))
        for h in found:
            self.assertIn("boss", h.who)
            self.assertIn("16-08-2026 to 15-08-2027", h.detail)
            self.assertIn("Reason: Rate for class A mistyped", h.detail)

    def test_withdrawn_rates_never_change(self):
        s = self.published()
        self.withdraw(s)
        before = RateSchedule.objects.values().get(pk=s.pk)
        self.edit(s, invented(1))
        self.publish(s)
        self.discard(s)
        self.assertContains(self.withdraw(s, reason="Again"), "nothing to withdraw")
        for change in (s.save, s.delete, lambda: s.withdraw(s.withdrawn_by, "Again")):
            with self.assertRaises(ValueError):
                change()
        self.assertEqual(RateSchedule.objects.values().get(pk=s.pk), before)
        self.assertEqual(
            HistoryEntry.objects.filter(action__contains="withdrawn").count(), 2
        )

    def test_what_cannot_be_withdrawn(self):
        draft = self.draft()
        self.assertContains(self.withdraw(draft), "nothing to withdraw")
        with self.assertRaises(ValueError):
            draft.withdraw(draft.created_by, "x")
        page = self.client.get(reverse("rate_built_in"))
        self.assertNotContains(page, "Withdraw")

    def test_withdrawn_days_are_free_for_a_corrected_copy(self):
        s = self.published()
        self.withdraw(s)
        self.assertContains(self.client.get(self.url("detail", s)), "Correct in a new")
        self.client.post(reverse("rate_new"), {"copy": s.pk})
        draft = rates.draft()
        for name in ("start", "end", "reference", "rates"):
            self.assertEqual(getattr(draft, name), getattr(s, name))
        page = self.client.get(self.url("detail", s))
        self.assertNotContains(page, "Correct in a new")
        self.edit(draft, invented(5))
        self.publish(draft)
        self.assertEqual(rates.published(), [inspection.BUILT_IN, draft])
        self.assertEqual(rates.withdrawn(), [s])

    def test_only_published_rates_can_be_copied(self):
        draft = self.draft()
        for odd in ("x", "٣", "²", "9" * 30, "0", str(draft.pk), "-1"):
            answer = self.client.post(reverse("rate_new"), {"copy": odd})
            self.assertEqual(answer.status_code, 404, odd)

    def test_records_name_withdrawn_rates(self):
        s = self.published()
        # 500 x (2130 + 100) x 0.99 x 0.99, worked out with the rates later withdrawn
        made = entry(date="2026-09-01", value=1092812, total=9612812, rates=rates.key(s))
        self.withdraw(s)

        def note(data):
            return figures_note(data, rates.published(), rates.withdrawn())

        self.assertEqual(
            note(made),
            "Made with withdrawn building rates (16-08-2026 to 15-08-2027). The figures "
            "are different with the rates for its date now: value, total. This is right "
            "only if the old rates are meant. If not, open it, press “Use the rates for …” "
            "and save it again.",
        )
        # Replaced by rates that are the same for this building.
        self.client.post(reverse("rate_new"), {"copy": s.pk})
        draft = rates.draft()
        self.edit(draft, invented())
        self.publish(draft)
        self.assertIn("The figures are the same with", note(made))
        self.assertIn("Made with withdrawn", note(made | {"rates": "2026-08-16"}))
        self.assertEqual(note(made | {"rates": rates.key(draft)}), "ok")
        # The name alone proves nothing.
        self.assertIn("differ from the rules: land", note(made | {"land": 1}))
        self.assertIn("could not be checked", note(made | {"rows": None}))
        for odd in (None, 5, [1], {"a": 1}):
            self.assertEqual(note(made | {"rates": odd}), "ok")
        # The Records page itself.
        staff = User.objects.get(username="staff")
        staff.office.sheetitem_set.create(
            area=sheetstore.INSPECTION,
            key=sheetstore.uuid.uuid4(),
            title="1/2026",
            data=made,
            updated_by=staff,
        )
        self.sign_in("staff")
        page = self.client.get(reverse("records"))
        self.assertContains(page, "Made with withdrawn building rates")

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
        self.assertContains(page, "Saved with the building rates for 16-08-2025", count=1)
        self.assertContains(page, "right only if the old rates are meant", count=1)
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
                    "key": f"2026-08-16#{draft.pk}",
                    "from": "2026-08-16",
                    "to": "2027-08-15",
                    "ref": "</script><b>Order",
                    "withdrawn": False,
                    "rates": invented(),
                }
            ],
        )

    def test_the_page_still_gets_withdrawn_rates_marked(self):
        s = self.published()
        s.withdraw(s.created_by, "Mistyped")
        self.assertEqual([x["withdrawn"] for x in rates.for_page()], [True])
        self.assertIn('"withdrawn": true', self.frame())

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


@skipUnlessDBFeature("has_select_for_update")  # SQLite allows one writer at a time
class SameMomentTests(TransactionTestCase):
    """Two administrators press a button at the same moment.

    Both wait for each other inside the view, where one of them must not get to.
    """

    def setUp(self):
        Office.objects.create(name="Office A")
        self.people = [
            User.objects.create(username=n, role="admin", must_change_password=False)
            for n in ("one", "two")
        ]

    def both(self, url, data, meet):
        """Runs both requests. `meet` names the function of rates.py where they wait."""
        together, answers = Barrier(2), {}
        real = getattr(rates, meet)

        def wait(*args):
            try:
                together.wait(1.5)
            except BrokenBarrierError:
                pass  # the other one is held back, as it should be
            return real(*args)

        def run(user):
            client = Client()
            client.force_login(user, "django.contrib.auth.backends.ModelBackend")
            answers[user.username] = client.post(url, data)
            connection.close()

        with patch.object(rates, meet, wait):
            threads = [Thread(target=run, args=[user]) for user in self.people]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual([a.status_code for a in answers.values()], [302, 302])
        return [a.url for a in answers.values()]

    def test_a_draft_is_published_once(self):
        draft = rates.new_draft(self.people[0])
        draft.reference = ORDER
        draft.save()
        url = reverse("rate_publish", args=[draft.pk])
        self.both(url, {"version": "1", "checked": "1"}, "problem")
        self.assertEqual(HistoryEntry.objects.count(), 1)

    def test_rates_are_withdrawn_once(self):
        s = rates.new_draft(self.people[0])
        s.published_by, s.published_at = self.people[0], timezone.now()
        s.save()
        url = reverse("rate_withdraw", args=[s.pk])
        # Both would write the reason, and the second would replace the first.
        self.both(url, {"reason": "Mistyped", "checked": "1"}, "period")
        self.assertEqual(HistoryEntry.objects.count(), 1)

    def test_one_draft_is_started(self):
        first, second_ = self.both(reverse("rate_new"), {}, "new_draft")
        self.assertEqual(first, second_)
        self.assertEqual(RateSchedule.objects.count(), 1)


class MigrationTests(TransactionTestCase):
    REASON = "Extra draft, put aside by an update"

    def test_one_of_several_drafts_is_kept(self):
        def go(name=None):
            executor = MigrationExecutor(connection)
            [newest] = executor.loader.graph.leaf_nodes("offices")
            to = ("offices", name) if name else newest
            executor.migrate([to])
            return executor.loader.project_state([to]).apps

        self.addCleanup(go)
        old = go("0004_rate_schedule")
        user = old.get_model("offices", "User").objects.create(username="a", role="admin")
        Old = old.get_model("offices", "RateSchedule")
        details = {"start": date(2026, 8, 16), "end": date(2027, 8, 15)}
        for version, at in ((1, None), (4, None), (2, None), (1, timezone.now())):
            Old.objects.create(
                **details,
                version=version,
                created_by=user,
                published_at=at,
                published_by=user if at else None,
                rates=inspection.BUILT_IN.rates | {"lig": [[version], [1], [1]]},
            )
        go()
        self.assertEqual(rates.draft().version, 4)
        # Nothing is lost: the others can still be opened and copied.
        aside = rates.discarded()
        self.assertEqual(sorted(s.rates["lig"][0][0] for s in aside), [1, 2])
        self.assertEqual({s.withdrawn_reason for s in aside}, {self.REASON})
        self.assertEqual(len(rates.saved()), 1)
        self.assertEqual(len(rates.published()), 2)
        client = Client()
        boss = User.objects.create(username="b", role="admin", must_change_password=False)
        client.force_login(boss, "django.contrib.auth.backends.ModelBackend")
        for url in (reverse("rate_list"), reverse("rate_detail", args=[aside[0].pk])):
            self.assertContains(client.get(url), self.REASON)
