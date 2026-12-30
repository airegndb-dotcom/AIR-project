"""Forms that were open while a backup was restored. Version numbers then start again."""

import uuid
from pathlib import Path

from django.urls import reverse

from offices import rates
from offices.models import DataMark, HistoryEntry, LeaseCase, SheetItem

from .test_access import FORM
from .test_rates import RateBase

RESTORED = "The data was restored from a backup"


class RestoreMarkTests(RateBase):
    def field(self, url):
        """The mark as the page has it."""
        page = self.client.get(url).content.decode()
        marks = page.split('name="mark" value="')[1:]
        self.assertTrue(marks, url)
        self.assertEqual({m.split('"')[0] for m in marks}, {DataMark.current()})
        self.assertEqual(page.count('name="version"'), len(marks), url)
        return DataMark.current()

    def test_every_form_with_a_version_sends_the_mark(self):
        folder = Path(__file__).parents[1] / "templates"
        found = 0
        for file in folder.rglob("*.html"):
            for form in file.read_text(encoding="utf-8").split("<form")[1:]:
                form = form.split("</form>")[0]
                # Withdrawing sends no version, but the number of the rates.
                if 'name="version"' in form or file.name == "rate_withdraw.html":
                    found += 1
                    with self.subTest(file=file.name):
                        self.assertIn("{% data_mark %}", form)
        self.assertEqual(found, 9)

    def test_a_lease_form_is_shown_again_with_what_was_typed(self):
        case = self.make()
        url = reverse("case_edit", args=[case.pk])
        old = self.field(url)
        DataMark.renew()
        form = FORM | {"lessor": "Typed for an hour", "version": 1, "mark": old}
        for _ in range(2):  # pressing Save again does not get past it
            reply = self.client.post(url, form)
            self.assertContains(reply, RESTORED, status_code=400)
            self.assertContains(reply, 'value="Typed for an hour"', status_code=400)
            self.assertContains(reply, f'name="mark" value="{old}"', status_code=400)
        self.assertEqual(LeaseCase.objects.get().lessor, FORM["lessor"])
        # Also when that calculation is not in the backup.
        gone = reverse("case_edit", args=[case.pk + 1])
        reply = self.client.post(gone, form)
        self.assertContains(reply, 'value="Typed for an hour"', status_code=400)

    def test_nothing_is_approved_by_an_older_page(self):
        case = self.make()
        self.sign_in("officer")
        old = self.field(reverse("case_detail", args=[case.pk]))
        DataMark.renew()
        reply = self.status(case, mark=old)
        self.assertRedirects(reply, reverse("case_list"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("case_list")), RESTORED)
        case.refresh_from_db()
        self.assertEqual(case.status, "draft")
        item = SheetItem.objects.create(
            office=self.a,
            area="todayTokens",
            key=uuid.uuid4(),
            title="TP/1",
            data={},
            updated_by=case.created_by,
        )
        for mark, status in [(old, "draft"), (DataMark.current(), "approved")]:
            url = reverse("record_status", args=[item.pk])
            self.client.post(url, {"version": 1, "mark": mark})
            item.refresh_from_db()
            self.assertEqual(item.status, status)
        self.status(case, mark=DataMark.current())
        self.field(reverse("case_detail", args=[case.pk]))  # now for reopening

    def test_rates_typed_before_can_become_a_new_draft(self):
        draft = self.draft()
        url = reverse("rate_detail", args=[draft.pk])
        old = self.field(url)
        DataMark.renew()
        form = self.form(draft, reference="Typed for an hour") | {"mark": old}
        reply = self.client.post(url, form)
        self.assertContains(reply, RESTORED, status_code=400)
        self.assertContains(reply, "Typed for an hour", status_code=400)
        self.assertNotEqual(rates.draft().reference, "Typed for an hour")
        for name in ["rate_publish", "rate_discard", "rate_withdraw"]:
            answer = self.client.post(
                reverse(name, args=[draft.pk]),
                {"version": draft.version, "checked": "1", "mark": old, "reason": "x"},
            )
            to = reverse("rate_list")
            self.assertRedirects(answer, to, fetch_redirect_response=False)
            self.assertContains(self.client.get(to), RESTORED)
        draft.refresh_from_db()
        self.assertFalse(draft.published_at or draft.withdrawn_at)
        self.assertFalse(HistoryEntry.objects.filter(action__contains="rates").exists())
