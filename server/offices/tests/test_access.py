import re
import secrets
import tempfile
from io import BytesIO, StringIO
from pathlib import Path

from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from docx import Document

from offices.models import HistoryEntry, LeaseCase, Office, User

PASSWORD = "Aa-" + secrets.token_urlsafe(12)
FORM = {
    "document_ref": "TP/1",
    "lessor": "Sample Lessor",
    "lessee": "Sample Lessee",
    "property_details": "Plot 1",
    "start_date": "2026-04-01",
    "end_date": "2029-03-31",
    "extent": "0",
    "monthly_rent": "10000",
    "escalation": "5",
    "esc_interval": "1",
    "esc_unit": "year",
    "car_count": "0",
    "car_rate": "0",
    "bike_count": "0",
    "bike_rate": "0",
    "maint_mode": "extent",
    "maint_rate": "0",
    "maint_fixed": "0",
    "service_tax": "0",
    "stamp_paid": "0",
    "pay_type": ["Advance"],
    "pay_amount": ["50000"],
}


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Office.objects.create(name="Office A")
        cls.b = Office.objects.create(name="Office B")
        for name, office, role in [
            ("boss", None, "admin"),
            ("officer", cls.a, "officer"),
            ("staff", cls.a, "staff"),
            ("viewer", cls.a, "viewer"),
            ("other", cls.b, "officer"),
        ]:
            user = User(
                username=name, office=office, role=role, must_change_password=False
            )
            user.set_password(PASSWORD)
            user.save()

    def sign_in(self, name, password=PASSWORD):
        self.client.logout()
        return self.client.post(
            reverse("login"), {"username": name, "password": password}
        )

    def make(self, name="staff", **changes):
        self.sign_in(name)
        response = self.client.post(reverse("case_new"), FORM | changes)
        self.assertEqual(response.status_code, 302, response.content[:3000])
        return LeaseCase.objects.first()

    def status(self, case, **data):
        case.refresh_from_db()
        url = reverse("case_status", args=[case.pk])
        return self.client.post(url, {"version": case.version} | data)


class AccessTests(Base):
    def test_signed_out_people_see_only_the_login_page(self):
        case = self.make()
        self.client.logout()
        for name, args in [
            ("home", []),
            ("case_list", []),
            ("case_new", []),
            ("preview", []),
            ("case_detail", [case.pk]),
            ("case_edit", [case.pk]),
            ("case_status", [case.pk]),
            ("case_report", [case.pk]),
            ("history", []),
            ("admin_home", []),
            ("admin_office", [self.a.pk]),
            ("admin_office_status", [self.a.pk]),
            ("admin_user", [1]),
            ("password_change", []),
        ]:
            with self.subTest(page=name):
                url = reverse(name, args=args)
                for response in (self.client.get(url), self.client.post(url)):
                    self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_another_office_cannot_reach_a_case(self):
        case = self.make()
        self.sign_in("other")
        for name in ("case_detail", "case_edit", "case_report"):
            url = reverse(name, args=[case.pk])
            self.assertEqual(self.client.get(url).status_code, 404)
        url = reverse("case_edit", args=[case.pk])
        self.assertEqual(self.client.post(url, FORM).status_code, 404)
        self.assertEqual(self.status(case).status_code, 404)
        for url in (reverse("case_list"), reverse("case_list") + "?q=Sample"):
            self.assertNotContains(self.client.get(url), "Sample Lessor")
        self.assertNotContains(self.client.get(reverse("history")), "staff")

    def test_roles(self):
        case = self.make()
        edit = reverse("case_edit", args=[case.pk])
        office = reverse("admin_office", args=[self.a.pk])
        expected = {
            # name: (view case, new, edit, history, admin portal)
            "officer": (200, 200, 200, 200, 403),
            "staff": (200, 200, 200, 403, 403),
            "viewer": (200, 403, 403, 403, 403),
            "boss": (403, 403, 403, 403, 200),
        }
        for name, codes in expected.items():
            self.sign_in(name)
            urls = (
                reverse("case_detail", args=[case.pk]),
                reverse("case_new"),
                edit,
                reverse("history"),
                office,
            )
            got = tuple(self.client.get(u).status_code for u in urls)
            self.assertEqual(got, codes, name)
        for name in ("staff", "viewer", "boss"):
            self.sign_in(name)
            self.assertEqual(self.status(case).status_code, 403, name)

    def test_only_admin_can_use_admin_actions(self):
        staff = User.objects.get(username="staff")
        for name in ("officer", "staff", "viewer"):
            self.sign_in(name)
            for url in (
                reverse("admin_user", args=[staff.pk]),
                reverse("admin_office_status", args=[self.b.pk]),
                reverse("admin_home"),
                reverse("admin_office", args=[self.a.pk]),
            ):
                response = self.client.post(url, {"action": "password", "name": "X"})
                self.assertEqual(response.status_code, 403)

    def test_closed_office_is_blocked_at_once(self):
        self.sign_in("staff")
        Office.objects.filter(pk=self.a.pk).update(active=False)
        self.assertRedirects(self.client.get(reverse("case_list")), reverse("login"))
        self.assertContains(self.sign_in("staff"), "This office account is closed.")

    def test_five_wrong_passwords_lock_the_login(self):
        for _ in range(5):
            response = self.sign_in("staff", "wrong")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.sign_in("staff").status_code, 429)
        # A reset by the administrator ends the lock.
        self.sign_in("boss")
        staff = User.objects.get(username="staff")
        reply = self.client.post(
            reverse("admin_user", args=[staff.pk]), {"action": "password"}
        )
        self.assertEqual(
            self.sign_in("staff", reply.context["password"]).status_code, 302
        )


class AdminPortalTests(Base):
    def test_create_office_and_login_then_first_sign_in(self):
        self.sign_in("boss")
        self.client.post(reverse("admin_home"), {"name": "Office C"})
        office = Office.objects.get(name="Office C")
        url = reverse("admin_office", args=[office.pk])
        reply = self.client.post(
            url, {"first_name": "New Person", "username": "NewUser", "role": "staff"}
        )
        password = reply.context["password"]
        self.assertContains(reply, password)
        self.assertNotContains(self.client.get(url), password)

        self.sign_in("newuser", password)
        change = reverse("password_change")
        self.assertRedirects(self.client.get(reverse("case_list")), change)
        self.assertRedirects(self.client.post(reverse("case_new"), FORM), change)
        data = {"old_password": password}
        same = data | {"new_password1": password, "new_password2": password}
        self.assertContains(self.client.post(change, same), "different from")
        new = data | {"new_password1": PASSWORD, "new_password2": PASSWORD}
        self.client.post(change, new)
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 200)

    def test_admin_role_cannot_be_given_to_an_office_login(self):
        self.sign_in("boss")
        url = reverse("admin_office", args=[self.a.pk])
        self.client.post(
            url, {"first_name": "X", "username": "sneaky", "role": "admin"}
        )
        self.assertFalse(User.objects.filter(username="sneaky").exists())

    def test_disable_signs_the_person_out(self):
        staff = User.objects.get(username="staff")
        self.sign_in("staff")
        User.objects.filter(pk=staff.pk).update(is_active=False)
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)
        self.assertEqual(self.sign_in("staff").status_code, 200)

    def test_create_admin_command(self):
        out = StringIO()
        call_command("create_admin", "Root", stdout=out)
        password = re.search(r"password: (\S+)", out.getvalue())[1]
        self.assertRedirects(
            self.sign_in("root", password),
            reverse("home"),
            fetch_redirect_response=False,
        )


class DemoTests(TestCase):
    def test_demo_logins_are_refused_on_a_real_server(self):
        with self.assertRaises(CommandError):
            call_command("create_demo", stdout=StringIO())
        self.assertFalse(User.objects.exists())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.sheet = Path(folder.name) / "sheets" / "sheet.html"
        changed = override_settings(SHEET_FILE=self.sheet)
        changed.enable()
        self.addCleanup(changed.disable)

    @override_settings(DEBUG=True)
    def test_a_sheet_is_only_replaced_when_asked(self):
        call_command("create_demo", stdout=StringIO())
        office = Office.objects.get()
        own = self.sheet.with_name(f"office-{office.pk}.html")
        built = self.sheet.read_bytes()
        for file in (self.sheet, own):
            file.write_text("older")
        call_command("create_demo", stdout=StringIO())
        self.assertEqual({self.sheet.read_text(), own.read_text()}, {"older"})
        call_command("create_demo", "--new-sheet", stdout=StringIO())
        self.assertEqual({self.sheet.read_bytes(), own.read_bytes()}, {built})

    @override_settings(DEBUG=True)
    def test_demo_logins_work_and_can_be_created_twice(self):
        call_command("create_demo", stdout=StringIO())
        call_command("create_demo", stdout=StringIO())
        self.assertEqual(LeaseCase.objects.count(), 1)
        for name in ("admin", "officer", "staff", "viewer"):
            data = {"username": name, "password": f"demo-{name}"}
            self.client.post(reverse("login"), data)
            page = self.client.get(reverse("home"), follow=True)
            self.assertEqual(page.status_code, 200)
            self.assertNotContains(page, "Choose a new password")
            self.assertContains(page, "Sign out")
            self.client.logout()


class CaseTests(Base):
    def test_numbers_run_separately_in_each_office(self):
        first, second = self.make(), self.make()
        other = self.make("other")
        self.assertEqual(int(second.number[-4:]), int(first.number[-4:]) + 1)
        self.assertEqual(other.number, first.number)

    def test_approve_locks_and_reopen_needs_a_reason(self):
        case = self.make()
        self.sign_in("officer")
        self.status(case)
        case.refresh_from_db()
        self.assertEqual(
            (case.status, case.approved_by.username), ("approved", "officer")
        )
        url = reverse("case_edit", args=[case.pk])
        self.client.post(url, FORM | {"lessor": "Changed", "version": case.version})
        case.refresh_from_db()
        self.assertEqual(case.lessor, "Sample Lessor")
        self.status(case)
        case.refresh_from_db()
        self.assertEqual(case.status, "approved")
        self.status(case, reason="Wrong rent")
        case.refresh_from_db()
        self.assertEqual((case.status, case.approved_by), ("draft", None))

    def test_two_people_editing_do_not_overwrite_each_other(self):
        case = self.make()
        url = reverse("case_edit", args=[case.pk])
        self.client.post(url, FORM | {"lessor": "First", "version": 1})
        reply = self.client.post(url, FORM | {"lessor": "Second", "version": 1})
        self.assertContains(reply, "Someone else changed", status_code=400)
        # Pressing Save again must not get past the warning.
        self.assertContains(reply, 'name="version" value="1"', status_code=400)
        # The page asks before leaving: this is not saved. A fresh form has nothing to lose.
        self.assertContains(reply, " data-unsaved>", status_code=400)
        self.assertNotContains(self.client.get(url), "data-unsaved")
        case.refresh_from_db()
        self.assertEqual(case.lessor, "First")

    def test_saving_twice_makes_one_calculation(self):
        self.sign_in("staff")
        page = self.client.get(reverse("case_new")).content.decode()
        key = page.split('name="form_key" value="')[1].split('"')[0]
        replies = [
            self.client.post(reverse("case_new"), FORM | {"form_key": key})
            for _ in range(2)
        ]
        case = LeaseCase.objects.get()
        for reply in replies:
            self.assertRedirects(reply, reverse("case_detail", args=[case.pk]))
        for odd in ["", "x"]:  # still saves
            self.client.post(reverse("case_new"), FORM | {"form_key": odd})
        self.assertEqual(LeaseCase.objects.count(), 3)

    def test_the_same_change_sent_twice_is_no_clash(self):
        case = self.make()
        url = reverse("case_edit", args=[case.pk])
        for _ in range(2):
            reply = self.client.post(url, FORM | {"lessor": "New", "version": 1})
            self.assertRedirects(reply, reverse("case_detail", args=[case.pk]))
        case.refresh_from_db()
        self.assertEqual(case.version, 2)

    def test_a_form_opened_by_another_login_is_not_saved(self):
        case = self.make()
        url = reverse("case_edit", args=[case.pk])
        me = User.objects.get(username="staff").pk
        self.assertContains(self.client.get(url), f'name="opened_by" value="{me}"')
        form = FORM | {"lessor": "Changed", "version": 1, "opened_by": me}
        for name, target in [("officer", url), ("other", reverse("case_new"))]:
            self.sign_in(name)
            reply = self.client.post(target, form)
            self.assertContains(reply, "Someone else has signed in", status_code=400)
            self.assertContains(
                reply, f'name="opened_by" value="{me}"', status_code=400
            )
        self.assertEqual(LeaseCase.objects.count(), 1)
        self.sign_in("staff")
        self.assertEqual(self.client.post(url, form).status_code, 302)

    def test_dates_at_the_end_of_the_calendar_are_refused(self):
        self.sign_in("staff")
        dates = {"start_date": "9990-01-01", "end_date": "9999-12-31"}
        reply = self.client.post(reverse("preview"), FORM | dates)
        self.assertContains(reply, "check these dates")

    def test_officer_cannot_approve_a_version_they_have_not_seen(self):
        case = self.make()
        self.client.post(
            reverse("case_edit", args=[case.pk]),
            FORM | {"monthly_rent": "1", "version": 1},
        )
        self.sign_in("officer")
        self.client.post(reverse("case_status", args=[case.pk]), {"version": 1})
        case.refresh_from_db()
        self.assertEqual(case.status, "draft")

    def test_history_records_changes_and_cannot_be_altered(self):
        case = self.make()
        self.client.post(
            reverse("case_edit", args=[case.pk]),
            FORM | {"monthly_rent": "12000", "version": 1},
        )
        entry = HistoryEntry.objects.filter(case=case).first()
        self.assertEqual(entry.action, "Edited")
        self.assertEqual(entry.detail, "Monthly rent: ₹ 10,000 → ₹ 12,000")
        with self.assertRaises(ValueError):
            entry.save()
        with self.assertRaises(ValueError):
            entry.delete()

    def test_bad_input_is_refused(self):
        self.sign_in("staff")
        for bad in (
            {"end_date": "2020-01-01"},
            {"end_date": "9999-12-31"},
            {"monthly_rent": "-5"},
            {"monthly_rent": "nan"},
            {"monthly_rent": "inf"},
            {"pay_type": ["Nonsense"]},
            {"pay_amount": ["abc"]},
            {"lessor": ""},
        ):
            with self.subTest(bad=bad):
                reply = self.client.post(reverse("case_new"), FORM | bad)
                self.assertEqual(reply.status_code, 400)
        self.assertEqual(LeaseCase.objects.count(), 0)

    def test_typed_html_is_shown_as_text(self):
        case = self.make(lessor="<script>alert(1)</script>")
        for name in ("case_list", "case_detail"):
            args = [case.pk] if name == "case_detail" else []
            page = self.client.get(reverse(name, args=args))
            self.assertNotContains(page, "<script>alert(1)")

    def test_word_report_shows_the_saved_figures(self):
        case = self.make(lessor="தமிழ் & <Owner>")
        reply = self.client.get(reverse("case_report", args=[case.pk]))
        doc = Document(BytesIO(reply.content))
        text = "\n".join(p.text for p in doc.paragraphs)
        self.assertIn("DRAFT: NOT APPROVED", text)
        self.assertIn("தமிழ் & <Owner>", text)
        cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
        # 1,20,000 + 1,26,000 + 1,32,300 rent + 50,000 advance; duty 1% + fee 1%.
        self.assertIn("₹ 4,28,300", cells)
        self.assertIn("₹ 8,566", cells)
        self.sign_in("officer")
        self.status(case)
        reply = self.client.get(reverse("case_report", args=[case.pk]))
        text = "\n".join(p.text for p in Document(BytesIO(reply.content)).paragraphs)
        self.assertNotIn("DRAFT", text)
        self.assertIn("Approved by: officer", text)


class HeaderTests(Base):
    def test_security_headers(self):
        reply = self.client.get(reverse("login"))
        self.assertIn("default-src 'self'", reply["Content-Security-Policy"])
        self.assertEqual(reply["X-Frame-Options"], "DENY")
        self.sign_in("staff")
        page = self.client.get(reverse("case_list"))
        self.assertEqual(page["Cache-Control"], "no-store")


class SessionTests(Base):
    def test_a_disabled_login_does_not_come_back_by_itself(self):
        self.sign_in("staff")
        old = self.client.cookies["sessionid"].value
        staff = User.objects.get(username="staff")
        self.sign_in("boss")
        for action in ["disable", "enable"]:
            self.client.post(reverse("admin_user", args=[staff.pk]), {"action": action})
        self.client.cookies["sessionid"] = old
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)

    def test_a_closed_office_is_signed_out(self):
        self.sign_in("staff")
        old = self.client.cookies["sessionid"].value
        self.sign_in("boss")
        for active in ["0", "1"]:
            url = reverse("admin_office_status", args=[self.a.pk])
            self.client.post(url, {"active": active})
        self.assertEqual(self.client.get(reverse("admin_home")).status_code, 200)
        self.client.cookies["sessionid"] = old
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)

    def test_the_own_password_cannot_be_guessed(self):
        self.sign_in("staff")
        for _ in range(5):
            form = {"old_password": "wrong", "new_password1": "x", "new_password2": "x"}
            answer = self.client.post(reverse("password_change"), form)
        self.assertRedirects(answer, reverse("login"))
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)

    def test_control_characters_do_not_break_the_report(self):
        case = self.make()
        LeaseCase.objects.update(lessor="A\x0bB")
        answer = self.client.get(reverse("case_report", args=[case.pk]))
        self.assertEqual(answer.status_code, 200)
