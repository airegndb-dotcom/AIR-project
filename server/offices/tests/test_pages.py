"""The pages around the work: overview, filters, messages and error pages."""

import uuid
from datetime import timedelta
from pathlib import Path

from django.test import Client
from django.urls import reverse
from django.utils import timezone

from offices import sheetstore
from offices.models import HistoryEntry, LeaseCase, SheetItem, User

from .test_access import FORM, Base


class PageTests(Base):
    def save_record(self, name="staff", title="Sample record", **values):
        person = User.objects.get(username=name)
        return SheetItem.objects.create(
            office=person.office,
            area=sheetstore.ENTRY,
            key=uuid.uuid4(),
            title=title,
            data={},
            updated_by=person,
            **values,
        )

    def test_overview_shows_only_the_own_office(self):
        self.make(lessor="Sample Lessor")
        self.save_record()
        url = reverse("dashboard")
        page = self.client.get(url)
        self.assertEqual(page.context["cases"], {"draft": 1, "approved": 0})
        self.assertEqual(page.context["saved"], {"draft": 1, "approved": 0})
        self.assertContains(page, "Sample record")
        self.sign_in("other")
        page = self.client.get(url)
        self.assertEqual(page.context["cases"], {"draft": 0, "approved": 0})
        self.assertNotContains(page, "Sample Lessor")
        self.assertNotContains(page, "Sample record")

    def test_overview_roles(self):
        self.make()
        for name, status, history in (
            ("officer", 200, True),
            ("staff", 200, False),
            ("viewer", 200, False),
            ("boss", 403, False),
        ):
            self.sign_in(name)
            page = self.client.get(reverse("dashboard"))
            self.assertEqual(page.status_code, status, name)
            self.assertEqual(b"Recent history" in page.content, history, name)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("dashboard")).status_code, 302)

    def test_status_filter(self):
        first, second = self.make(), self.make()
        self.sign_in("officer")
        self.status(first)
        for status, shown in (
            ("draft", [second]),
            ("approved", [first]),
            ("nonsense", [second, first]),
        ):
            page = self.client.get(reverse("case_list"), {"status": status})
            self.assertEqual(list(page.context["page"]), shown)

    def test_history_search_stays_in_the_office(self):
        self.make()
        self.sign_in("officer")
        page = self.client.get(reverse("history"), {"q": "created\0"})
        self.assertEqual([h.action for h in page.context["page"]], ["Created"])
        self.sign_in("other")
        page = self.client.get(reverse("history"), {"q": "created"})
        self.assertEqual(list(page.context["page"]), [])

    def test_history_filters(self):
        self.make()
        self.sign_in("officer")

        def shown(**wanted):
            page = self.client.get(reverse("history"), wanted)
            return {h.action for h in page.context["page"]}

        today = timezone.localdate()
        everything = {"Created", "Signed in"}
        self.assertEqual(shown(), everything)
        self.assertEqual(shown(action="Created"), {"Created"})
        self.assertEqual(shown(action="work"), {"Created"})
        self.assertEqual(shown(**{"from": today, "to": today}), everything)
        self.assertEqual(shown(**{"from": today + timedelta(days=1)}), set())
        self.assertEqual(shown(to=today - timedelta(days=1)), set())
        self.assertEqual(shown(**{"from": "31.12.2026", "to": "x\0"}), everything)

    def test_approving_keeps_the_filter(self):
        self.sign_in("officer")
        for sent, back in (
            ("kind=&q=Sample&status=draft&page=2", "?q=Sample&status=draft&page=2"),
            ("next=//example.com&q=a%26b", "?q=a%26b"),
            ("&".join(["x=1"] * 2000), ""),
            ("//example.com", ""),
        ):
            item = self.save_record()
            answer = self.client.post(
                reverse("record_status", args=[item.pk]),
                {"version": item.version, "filter": sent},
            )
            self.assertEqual(answer.url, reverse("records") + back)

    def test_messages_in_plain_words(self):
        reply = self.sign_in("staff", "wrong")
        self.assertContains(reply, "ask your administrator")
        self.sign_in("staff")
        reply = self.client.post(reverse("case_new"), FORM | {"monthly_rent": "9e15"})
        self.assertContains(
            reply, "cannot be more than 10,00,00,00,00,000.", status_code=400
        )
        self.assertFalse(LeaseCase.objects.exists())
        self.sign_in("boss")
        reply = self.client.post(reverse("admin_home"), {"name": self.a.name})
        self.assertContains(reply, "There is already an office with this name.")

    def test_weak_password_is_explained_at_the_first_box(self):
        self.sign_in("staff")
        sent = {
            "old_password": "wrong",
            "new_password1": "123",
            "new_password2": "123",
        }
        form = self.client.post(reverse("password_change"), sent).context["form"]
        self.assertIn("new_password1", form.errors)
        self.assertNotIn("new_password2", form.errors)

    def test_error_pages(self):
        self.sign_in("staff")
        self.assertContains(
            self.client.get("/nothing/"), "Page not found", status_code=404
        )
        strict = Client(enforce_csrf_checks=True)
        reply = strict.post(reverse("login"), {"username": "staff"})
        self.assertContains(reply, "This page was open too long", status_code=403)

    def test_viewers_are_told_that_nothing_is_saved(self):
        for name, told in (("viewer", True), ("staff", False)):
            self.sign_in(name)
            with self.settings(SHEET_FILE=Path(__file__)):  # any file that exists
                page = self.client.get(reverse("sheet")).content
            self.assertIn(b"<iframe", page)
            self.assertEqual(b"View only" in page, told, name)

    def test_overview_history_leaves_out_sign_ins(self):
        self.make()
        self.sign_in("officer")
        page = self.client.get(reverse("dashboard"))
        self.assertTrue(HistoryEntry.objects.filter(action="Signed in").exists())
        self.assertEqual([h.action for h in page.context["recent"]], ["Created"])
