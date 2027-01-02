"""The pages around the work: overview, filters, messages and error pages."""

import ast
import json
import re
import uuid
from datetime import timedelta
from pathlib import Path

from django.test import Client
from django.urls import reverse
from django.utils import timezone

from offices import sheetstore, views
from offices.models import HistoryEntry, LeaseCase, Office, SheetItem, User
from offices.views import lease_note

from .test_access import FORM, PASSWORD, Base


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
        self.assertEqual(list(page.context["recent"]), [])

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

    def test_no_form_is_filled_again_by_the_browser(self):
        """Back would fill it by halves. Only signing in may use saved names."""
        templates = Path(__file__).parents[1] / "templates"
        for page in templates.rglob("*.html"):
            if page.parent.name != "registration":
                for tag in re.findall("<form[^>]*>", page.read_text(encoding="utf-8")):
                    self.assertIn('autocomplete="off"', tag, page.name)

    def test_history_without_a_match_offers_everything(self):
        self.make()
        self.sign_in("officer")
        url, late = reverse("history"), timezone.localdate() + timedelta(days=1)
        for wanted in ({"from": late}, {"to": "2001-01-01"}, {"action": "Nothing"}):
            page = self.client.get(url, wanted)
            self.assertContains(page, "Nothing matches this filter.")
            self.assertContains(page, f'<a href="{url}">Show everything</a>')
            self.assertNotContains(page, "Nothing yet")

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
        reply = self.client.post(reverse("case_new"), FORM | {"monthly_rent": "9000000000000000"})
        self.assertContains(
            reply, "cannot be more than 10,00,00,00,00,000.", status_code=400
        )
        self.assertFalse(LeaseCase.objects.exists())
        self.sign_in("boss")
        url = reverse("admin_home")
        reply = self.client.post(url, {"name": self.a.name})
        words = "There is already an office with this name."
        self.assertContains(reply, words, count=1)
        wide = "  ".join(self.a.name.split())
        for name in (self.a.name.upper(), f" {self.a.name.lower()} ", wide):
            self.assertContains(self.client.post(url, {"name": name}), words, count=1)
        # An office from before this rule can have two spaces in its name.
        Office.objects.create(name="North  Office")
        reply = self.client.post(url, {"name": " north office "})
        self.assertContains(reply, words, count=1)
        self.client.post(url, {"name": " South   Office "})
        self.assertTrue(Office.objects.filter(name="South Office").exists())
        self.a.full_clean()  # its own name is no clash

    def test_names_of_offices_and_people(self):
        """Said by the server: what is missing, and a name that is too long is not cut."""
        self.sign_in("boss")
        home = reverse("admin_home")
        office = reverse("admin_office", args=[self.a.pk])
        login = {"first_name": "New", "username": "new.name", "role": "staff"}
        for url, sent, name, longest in (
            (home, {}, "name", 120),
            (office, login, "first_name", 150),
            (office, login, "username", 150),
        ):
            with self.subTest(name=name):
                page = self.client.get(url).content.decode()
                box = re.search(rf'<input[^>]*name="{name}"[^>]*>', page)[0]
                self.assertNotIn("maxlength", box)
                for text, words in (
                    ("", "Enter "),
                    ("n" * (longest + 1), f"This is longer than {longest} characters."),
                ):
                    reply = self.client.post(url, sent | {name: text})
                    problems = reply.context["form"].errors[name]
                    self.assertEqual(len(problems), 1, problems)
                    self.assertIn(words, problems[0])
        self.assertFalse(User.objects.filter(username="new.name").exists())

    def test_reload_after_a_new_login_says_why_the_password_is_gone(self):
        self.sign_in("boss")
        url = reverse("admin_office", args=[self.a.pk])
        login = {"first_name": "New", "username": "new.name", "role": "staff"}
        page = self.client.post(url, login).content.decode()
        address = re.search(r'data-address="([^"]+)"', page)[1]  # app.js opens this one
        reply = self.client.get(address, follow=True)
        self.assertEqual(reply.redirect_chain[-1][0], url)
        self.assertContains(reply, "shown only once. Reset it again if it was lost.")

    def test_messages_say_what_to_do(self):
        """Every refusal in the code, except those that name nothing to be done."""
        fine = (
            "cannot be deleted",
            "cannot be changed",
            "can be changed",
            "cannot be withdrawn or discarded now",  # these four are for programmers
            "nothing to withdraw",
            "Saved → typed here",  # stands below a message that says what to do
        )
        advice = re.compile(
            r"\b(Enter|Choose|Check|check|Correct|Sign|Ask|ask|Give|Tick|Upload|Use|Type|Copy"
            r"|Shorten|Remove|Write|Split|Save|Scan|scan|Publish|Withdraw|Open|press|like"
            r"|Try|start|Change|Tell|tell|confirm|different from)\b"
        )
        seen = 0
        for file in Path(__file__).parents[1].glob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
                called = ast.unparse(call.func)
                adds = called.endswith(".add_error")
                if not adds and called not in (
                    "ReadError",
                    "ValidationError",
                    "messages.error",
                ):
                    continue
                said = call.args[1:] if adds else call.args  # not the name of the box
                parts = [n for a in said for n in ast.walk(a)]
                text = "".join(
                    n.value
                    for n in parts
                    if isinstance(n, ast.Constant) and isinstance(n.value, str)
                )
                if " " not in text or any(words in text for words in fine):
                    continue
                seen += 1
                with self.subTest(file=file.name, text=text):
                    self.assertRegex(text, advice)
        self.assertGreater(seen, 20)

    def test_notes_in_the_records_say_what_to_do(self):
        def lease(**fields):
            return lease_note({"text": json.dumps({"d": {"f": fields}})})

        days = {"inStartDate": "2026-04-01", "inEndDate": "2029-03-31"}
        rent = {"inMonthlyRent": 5000, "inLeaseExtent": 900, "inMaintRate": 2}
        self.assertEqual(lease(**days, **rent), "")
        self.assertEqual(
            lease(**days, **rent | {"inMonthlyRent": 197966}),
            "Still example figures: Monthly Rent. Open it, enter the real figures and "
            "save it again.",
        )
        for wrong in (
            {},
            {"inEndDate": ""},
            {"inEndDate": "2020-01-01"},
            {"inEndDate": "20290-03-31"},
            {"inEndDate": "4026-03-31"},
        ):
            with self.subTest(wrong=wrong):
                note = lease(**(days | wrong if wrong else {}), **rent)
                self.assertRegex(note, r"Open it, correct the dates and save it again\.$")
        for name in ("DIFFER", "OLD_RATES"):
            self.assertRegex(getattr(views, name), "[Oo]pen it, .* save it again")

    def test_an_empty_list_does_not_tell_a_viewer_to_save(self):
        for name, told in (("viewer", False), ("staff", True)):
            self.sign_in(name)
            page = self.client.get(reverse("records"))
            self.assertContains(page, "Nothing saved yet")
            self.assertEqual("Save to office" in page.content.decode(), told)

    def test_a_reason_that_is_too_long_is_refused_and_kept(self):
        case, item = self.make(), self.save_record()
        self.sign_in("officer")
        self.status(case)
        item.status, item.approved_by = item.APPROVED, User.objects.get(username="officer")
        item.save()
        long = "r" * 500 + "END"
        case.refresh_from_db()
        for url, thing, back in (
            (reverse("case_status", args=[case.pk]), case, None),
            (reverse("record_status", args=[item.pk]), item, "q=Sample"),
        ):
            with self.subTest(url=url):
                sent = {"version": thing.version, "reason": long, "filter": back or ""}
                page = self.client.post(url, sent)
                self.assertContains(
                    page, "longer than 500 characters. Shorten it.", status_code=400
                )
                self.assertContains(page, f'value="{long}"', status_code=400)
                self.assertNotContains(page, 'maxlength="500"', status_code=400)
                thing.refresh_from_db()
                self.assertEqual(thing.status, thing.APPROVED)
                self.client.post(url, sent | {"reason": "r" * 500})
                thing.refresh_from_db()
                self.assertEqual(thing.status, thing.DRAFT)

    def test_signed_out_by_somebody_else_is_said(self):
        words = "You were signed out. Sign in again."
        self.assertNotContains(self.client.get("/", follow=True), words)
        self.make()
        for end in ("office", "login"):
            with self.subTest(end=end):
                self.sign_in("staff")
                admin = Client()
                admin.post(reverse("login"), {"username": "boss", "password": PASSWORD})
                person = User.objects.get(username="staff")
                if end == "office":
                    url = reverse("admin_office_status", args=[person.office_id])
                    page = admin.post(url, {"active": "0"}, follow=True)
                    self.assertContains(page, "is now closed.")
                else:
                    url = reverse("admin_user", args=[person.pk])
                    admin.post(url, {"action": "disable"})
                page = self.client.get(reverse("case_list"), follow=True)
                self.assertContains(page, words, count=1)
                if end == "office":
                    page = admin.post(url, {"active": "1"}, follow=True)
                    self.assertContains(page, "is now open.")
        # An office that was closed in another way, so that the login itself still counts.
        User.objects.filter(username="staff").update(is_active=True)
        self.sign_in("staff")
        Office.objects.update(active=False)
        page = self.client.get(reverse("case_list"), follow=True)
        self.assertContains(page, words, count=1)
        self.client.logout()
        self.assertNotContains(self.client.get("/", follow=True), words)

    def test_password_rules_in_simple_words(self):
        self.sign_in("staff")
        url = reverse("password_change")
        page = self.client.get(url)
        for words in ("Use 10 characters or more.", "Use letters too, not only numbers."):
            self.assertContains(page, words)
        self.assertNotContains(page, "personal information")
        for new, words in (
            ("ab1", "This is too short. Use 10 characters or more."),
            ("password123", "Many people use this password"),
            ("84736251908", "This has numbers only. Add some letters."),
        ):
            sent = {"old_password": PASSWORD, "new_password1": new, "new_password2": new}
            self.assertContains(self.client.post(url, sent), words)

    def test_the_history_of_administrators_has_its_own_words(self):
        self.sign_in("boss")
        page = self.client.get(reverse("history"))
        self.assertContains(page, "<h1>History of administrators</h1>")
        self.assertNotContains(page, "action or number")
        self.sign_in("officer")
        self.assertContains(self.client.get(reverse("history")), "<h1>History</h1>")

    def test_a_wrong_old_password_is_named_like_its_box(self):
        new = {"new_password1": "another-Pass-77", "new_password2": "another-Pass-77"}
        for first in (True, False):
            User.objects.filter(username="staff").update(must_change_password=first)
            self.sign_in("staff")
            sent = new | {"old_password": "wrong"}
            form = self.client.post(reverse("password_change"), sent).context["form"]
            word = "temporary" if first else "current"
            self.assertEqual(
                form.errors["old_password"],
                [f"The {word} password is not right. Type it again."],
            )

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

    def test_the_menu_marks_the_open_page(self):
        case = self.make()
        self.sign_in("officer")
        for url, mark in (
            (reverse("case_list"), "page"),
            (reverse("case_detail", args=[case.pk]), "true"),
            (reverse("records"), None),
        ):
            page = self.client.get(url)
            link = f'<a href="{reverse("case_list")}"'
            menu = page.content.decode().partition('id="menu"')[2].partition("</nav>")[0]
            attributes = menu.partition(link)[2].partition(">")[0].strip()
            self.assertEqual(attributes, f'aria-current="{mark}"' if mark else "", url)
            self.assertEqual(menu.count("aria-current"), 1, url)

    def test_one_box_lists_the_problems_of_both_forms(self):
        self.sign_in("staff")
        sent = FORM | {"lessor": "", "end_date": "", "monthly_rent": "-1"}
        page = self.client.post(reverse("case_new"), sent)
        box = page.content.decode().partition('class="errors"')[2].partition("</div>")[0]
        self.assertContains(page, 'class="errors"', count=1, status_code=400)
        for field, words in (
            ("lessor", "Enter the lessor&#x27;s name."),
            ("end_date", "Enter the end date."),
            ("monthly_rent", "Monthly rent (₹): This cannot be less than 0."),
        ):
            self.assertIn(f'<a href="#id_{field}">{words}</a>', box)
        page = self.client.post(reverse("case_new"), FORM | {"end_date": ""})
        self.assertContains(page, 'class="errors"', count=1, status_code=400)

    def test_approving_asks_first_and_only_officers_can(self):
        case, item = self.make(), self.save_record()
        pages = reverse("case_detail", args=[case.pk]), reverse("records")
        for name, times in (("officer", 1), ("staff", 0), ("viewer", 0)):
            self.sign_in(name)
            for url, title in zip(pages, (case.number, item.title), strict=True):
                page = self.client.get(url)
                self.assertContains(page, title)
                self.assertContains(page, "Approve and lock", count=times)
                asks = 'data-confirm="Approve ' if times else "data-confirm"
                self.assertContains(page, asks, count=times)

    def test_short_forms_say_each_problem_once(self):
        self.sign_in("staff")
        page = self.client.post(reverse("password_change"), {})
        for words in ("Current password", "New password again"):
            self.assertContains(page, f">{words}</label>")
        self.assertContains(page, "Enter your current password.", count=1)
        self.sign_in("boss")
        page = self.client.post(reverse("admin_office", args=[self.a.pk]), {"role": "staff"})
        self.assertContains(page, "Enter a username.", count=1)
        self.assertContains(page, 'href="#create-login"')

    def test_the_first_password_is_called_temporary(self):
        self.sign_in("staff")
        person = User.objects.get(username="staff")
        for first, word, other in ((True, "Temporary", "Current"), (False, "Current", "Temporary")):
            person.must_change_password = first
            person.save()
            page = self.client.post(reverse("password_change"), {})
            self.assertContains(page, f">{word} password</label>")
            self.assertContains(page, f"Enter your {word.lower()} password.")
            self.assertNotContains(page, f">{other} password</label>")

    def test_help_says_what_is_accepted(self):
        self.sign_in("staff")
        page = self.client.get(reverse("password_change"))
        self.assertContains(page, "Type the new password again.")
        self.assertNotContains(page, "for verification")
        self.sign_in("boss")
        url = reverse("admin_office", args=[self.a.pk])
        new = {"first_name": "New Person", "role": "staff"}
        for name in ("a@b", "a+b", "two words", "பெயர்", "line\nend"):
            with self.subTest(name=name):
                page = self.client.post(url, new | {"username": name})
                self.assertContains(page, "Use only letters a to z, numbers and . _ -")
                self.assertNotContains(page, "@/./+")
        self.client.post(url, new | {"username": "New.person_1-a"})
        self.assertTrue(User.objects.filter(username="new.person_1-a").exists())

    def test_history_is_in_words(self):
        case = self.make(monthly_rent="25000")
        sent = FORM | {
            "version": case.version,
            "monthly_rent": "26000.5",
            "end_date": "2029-03-30",
            "escalation": "7.5",
            "maint_mode": "fixed",
            "document_ref": "TP/1/2026",
            "pay_type": ["Advance"],
            "pay_amount": ["150000"],
        }
        LeaseCase.objects.update(document_ref="", inputs=case.inputs | {"payments": []})
        self.client.post(reverse("case_edit", args=[case.pk]), sent)
        detail = HistoryEntry.objects.filter(action="Edited").get().detail
        for words in (
            "Monthly rent: ₹ 25,000 → ₹ 26,000.5",
            "End date: 31-03-2029 → 30-03-2029",
            "Rent increase: 5% → 7.5%",
            "Maintenance basis: Extent × rate → Fixed monthly amount",
            "Document / TP number: empty → TP/1/2026",
            "Payments: none → Advance (Lessee → Lessor) ₹ 1,50,000",
        ):
            self.assertIn(words, detail)
        self.assertNotIn("_", detail)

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

    def test_approval_while_someone_is_editing_keeps_what_they_typed(self):
        case = self.make()
        url = reverse("case_edit", args=[case.pk])
        self.sign_in("officer")
        self.status(case)
        self.sign_in("staff")
        typed = {"lessor": "Typed for an hour", "monthly_rent": "12345", "version": 1}
        reply = self.client.post(url, FORM | typed)
        self.assertContains(reply, "approved while you were editing", status_code=400)
        self.assertContains(reply, 'value="Typed for an hour"', status_code=400)
        self.assertContains(reply, 'value="12345"', status_code=400)
        self.assertContains(reply, " data-unsaved>", status_code=400)
        case.refresh_from_db()
        self.assertEqual((case.lessor, case.status), (FORM["lessor"], "approved"))
        # Also when the form is not complete. Opening the form is still refused.
        reply = self.client.post(url, FORM | typed | {"lessee": ""})
        self.assertContains(reply, "approved while you were editing", status_code=400)
        self.assertRedirects(self.client.get(url), reverse("case_detail", args=[case.pk]))
