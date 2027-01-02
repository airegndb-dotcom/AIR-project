import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from datetime import timedelta
from importlib import import_module
from io import BytesIO, StringIO
from pathlib import Path
from threading import Thread
from time import sleep
from urllib.parse import urlencode

from axes.models import AccessAttempt
from django.apps import apps
from django.conf import settings
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management import CommandError, call_command
from django.db import connection, transaction
from django.test import (
    Client,
    SimpleTestCase,
    TestCase,
    TransactionTestCase,
    override_settings,
    skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone
from docx import Document
from docx.shared import Pt

from offices import rates
from offices.lease import inr
from offices.models import HistoryEntry, LeaseCase, Office, User, record
from offices.urls import urlpatterns

from .page_client import address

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
        for page in urlpatterns:
            if page.name == "login":
                continue
            with self.subTest(page=page.name):
                url = address(page, case.pk)
                answer = self.client.get(url)
                if page.name == "sheet_file":  # see leave_frame
                    self.assertContains(answer, "leave-frame.js", status_code=403)
                else:
                    self.assertRedirects(answer, f"{reverse('login')}?next={url}")
                self.assertRedirects(self.client.post(url), reverse("login"))

    def test_a_button_pressed_after_the_time_is_up(self):
        """Signing in must not lead to a page that only a button can open."""
        said = "You were signed out. Nothing was changed."
        login = {"username": "officer", "password": PASSWORD}
        for page in urlpatterns:
            if page.name == "login":
                continue
            with self.subTest(page=page.name):
                self.client = Client()
                url = address(page)
                form = self.client.post(url, follow=True)
                self.assertContains(form, said, count=1)
                there = {"next": form.context["next"]}
                answer = self.client.post(reverse("login"), login | there, follow=True)
                self.assertEqual(answer.status_code, 200)
                self.assertNotContains(answer, said)

    def test_the_sheet_saving_by_itself_leaves_no_message(self):
        self.client.post(reverse("sheet_store"), headers={"X-Sheet-User": "1"})
        self.assertNotContains(self.client.get(reverse("login")), "signed out")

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
            "boss": (403, 403, 403, 200, 200),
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

    def test_every_page_has_its_roles(self):
        """A new page must be added to this list."""
        case = self.make()
        office = {"officer", "staff", "viewer"}
        pages = {
            "home login logout password_change": office | {"boss"},
            "dashboard case_list case_detail case_report": office,
            "sheet sheet_file records record_heirs": office,
            "case_new case_edit preview": {"officer", "staff"},
            "sheet_read sheet_store work_list_save": {"officer", "staff"},
            "case_status record_status": {"officer"},
            "guide guide_rates guide_rates_of": office,
            "chat chat_ask chat_stop chat_language chat_talk chat_delete": office,
            "history": {"officer", "boss"},
            "admin_home admin_office admin_office_status admin_user": {"boss"},
            "admin_office_assistant": {"boss"},
            "rate_list rate_new rate_built_in rate_detail": {"boss"},
            "rate_publish rate_withdraw rate_discard": {"boss"},
        }
        allowed = {name: who for names, who in pages.items() for name in names.split()}
        self.assertEqual(set(allowed), {page.name for page in urlpatterns})
        for person in office | {"boss"}:
            self.sign_in(person)
            for page in urlpatterns:
                with self.subTest(person=person, page=page.name):
                    answer = self.client.get(address(page, case.pk))
                    refused = answer.status_code == 403
                    self.assertEqual(refused, person not in allowed[page.name])

    def test_back_to_an_address_of_a_button_opens_a_page(self):
        """Reload and Back open it with GET, also from "open too long"."""
        case = self.make()
        kept = User.objects.get(username="viewer")
        draft = rates.new_draft(User.objects.get(username="boss"))
        password = kept.password
        cases = (
            ("officer", "case_status", case.pk, reverse("case_detail", args=[case.pk])),
            ("officer", "record_status", 1, reverse("records")),
            ("boss", "rate_new", None, reverse("rate_list")),
            ("boss", "rate_discard", draft.pk, reverse("rate_detail", args=[draft.pk])),
            ("boss", "admin_office_status", self.a.pk, office := self.office_page()),
            ("boss", "admin_office_assistant", self.a.pk, office),
            ("boss", "admin_user", kept.pk, office),
            ("boss", "logout", None, reverse("home")),
        )
        for person, name, pk, page in cases:
            with self.subTest(name=name):
                self.sign_in(person)
                url = reverse(name, args=[pk] if pk else [])
                answer = self.client.get(url)
                self.assertRedirects(answer, page, fetch_redirect_response=False)
                if name == "admin_user":
                    words = "shown only once. Reset it again if it was lost."
                    self.assertContains(self.client.get(page), words)
        # What is left without a page is only asked for by a script.
        scripts = {"preview", "sheet_store", "work_list_save", "sheet_read"}
        blank = set()
        for page in urlpatterns:
            self.sign_in("boss" if page.name.startswith(("admin", "rate")) else "officer")
            if self.client.get(address(page, draft.pk)).status_code == 405:
                blank.add(page.name)
        self.assertEqual(blank, scripts)
        kept.refresh_from_db()
        self.assertEqual((kept.password, kept.is_active), (password, True))
        draft.refresh_from_db()
        self.assertIsNone(draft.withdrawn_at)

    def office_page(self):
        return reverse("admin_office", args=[self.a.pk])

    def test_every_change_needs_a_form_of_this_site(self):
        """And no browser keeps a private page for the next person."""
        for person in ("officer", "boss"):
            self.sign_in(person)
            strict = Client(enforce_csrf_checks=True)
            strict.cookies = self.client.cookies
            for page in urlpatterns:
                with self.subTest(person=person, page=page.name):
                    url = address(page)
                    self.assertContains(
                        strict.post(url), "This page was open too long", status_code=403
                    )
                    answer = self.client.get(url)
                    self.assertIn("no-store", answer.headers["Cache-Control"])

    def test_an_administrator_cannot_be_changed_from_the_portal(self):
        self.sign_in("boss")
        boss = User.objects.get(username="boss")
        for action in ("password", "disable"):
            url = reverse("admin_user", args=[boss.pk])
            self.assertEqual(self.client.post(url, {"action": action}).status_code, 404)
        boss.refresh_from_db()
        self.assertTrue(boss.is_active and boss.check_password(PASSWORD))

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


    def test_trying_again_does_not_make_the_lock_longer(self):
        def minutes_later(minutes):
            for attempt in AccessAttempt.objects.all():
                attempt.attempt_time -= timedelta(minutes=minutes)
                attempt.save()

        for _ in range(5):
            self.sign_in("staff", "wrong")
        minutes_later(10)
        self.assertEqual(self.sign_in("staff", "wrong").status_code, 429)
        minutes_later(6)
        self.assertEqual(self.sign_in("staff").status_code, 302)

    def test_a_username_can_be_typed_in_any_way(self):
        for name in ("STAFF", " Staff ", "ｓtaff"):  # the last has a wide letter
            self.assertEqual(self.sign_in(name).status_code, 302, name)

    def test_the_lock_is_for_one_username_on_one_computer(self):
        for _ in range(5):
            self.sign_in("staff", "wrong")
        self.assertEqual(self.sign_in("staff").status_code, 429)
        self.assertEqual(self.sign_in("officer").status_code, 302)
        # Else anybody could lock a colleague out from anywhere.
        right = {"username": "staff", "password": PASSWORD}
        elsewhere = Client(REMOTE_ADDR="192.0.2.7")
        self.assertEqual(elsewhere.post(reverse("login"), right).status_code, 302)

    def test_nobody_learns_which_usernames_exist(self):
        User.objects.filter(username="viewer").update(is_active=False)
        said = {
            str(self.sign_in(*login).context["form"].non_field_errors())
            for login in [("staff", "wrong"), ("nobody", "wrong"), ("viewer", PASSWORD)]
        }
        self.assertEqual(len(said), 1)

    def test_the_lock_counts_every_way_of_typing_a_username(self):
        for name in ("staff", "Staff", "STAFF", " staff ", "stAff"):
            response = self.sign_in(name, "wrong")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(self.sign_in("staff").status_code, 429)

    def test_a_right_password_forgets_the_wrong_ones(self):
        for name in ("Staff", "staff"):
            for _ in range(4):
                self.sign_in(name, "wrong")
            self.assertEqual(self.sign_in(name).status_code, 302)

    def test_old_usernames_with_capitals_can_still_sign_in(self):
        User.objects.filter(username="staff").update(username="Staff")
        User.objects.filter(username="viewer").update(username="OTHER")  # a clash
        lower = import_module("offices.migrations.0009_lower_case_usernames").lower
        lower(apps, None)
        self.assertEqual(self.sign_in("Staff").status_code, 302)
        viewer = User.objects.get(role="viewer")
        self.assertEqual(viewer.username, f"other-{viewer.pk}")
        self.assertEqual(self.sign_in(viewer.username).status_code, 302)
        self.assertEqual(self.sign_in("other").status_code, 302)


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

    def test_the_history_shows_what_the_administrator_did(self):
        def newest():
            entry = HistoryEntry.objects.order_by("-pk")[0]
            return entry.who, entry.action, entry.detail, entry.office

        self.sign_in("boss")
        boss = "boss (boss)"
        self.client.post(reverse("admin_home"), {"name": "Office C"})
        office = Office.objects.get(name="Office C")
        self.assertEqual(newest(), (boss, "Office created", "", office))
        new = {"first_name": "New Person", "username": "newuser", "role": "staff"}
        reply = self.client.post(reverse("admin_office", args=[office.pk]), new)
        self.assertEqual(newest(), (boss, "Login created", "newuser, staff", office))
        person = reverse("admin_user", args=[User.objects.get(username="newuser").pk])
        for action, said in [
            ("disable", "Login disabled"),
            ("enable", "Login enabled"),
            ("password", "Password reset"),
        ]:
            reply = self.client.post(person, {"action": action})
            self.assertEqual(newest(), (boss, said, "newuser", office))
        for active, said in [("0", "Office closed"), ("1", "Office opened")]:
            url = reverse("admin_office_status", args=[office.pk])
            self.client.post(url, {"active": active})
            self.assertEqual(newest(), (boss, said, "", office))
        self.assertEqual(HistoryEntry.objects.exclude(office=None).count(), 7)

        password = reply.context["password"]
        self.sign_in("newuser", password)
        new = {"new_password1": PASSWORD, "new_password2": PASSWORD}
        self.client.post(reverse("password_change"), {"old_password": password} | new)
        who = "New Person (newuser)"
        self.assertEqual(newest(), (who, "Changed own password", "", office))
        # No password is written down.
        self.assertNotIn(password, str(HistoryEntry.objects.values_list()))

    def test_admin_role_cannot_be_given_to_an_office_login(self):
        self.sign_in("boss")
        url = reverse("admin_office", args=[self.a.pk])
        self.client.post(
            url, {"first_name": "X", "username": "sneaky", "role": "admin"}
        )
        self.assertFalse(User.objects.filter(username="sneaky").exists())

    def test_disable_signs_the_person_out(self):
        staff = User.objects.get(username="staff")
        url = reverse("admin_user", args=[staff.pk])
        self.sign_in("staff")
        theirs, self.client = self.client, Client()
        self.sign_in("boss")
        self.client.post(url, {"action": "disable"})
        staff.refresh_from_db()
        self.assertFalse(staff.is_active)
        answer = theirs.get(reverse("case_list"))
        self.assertRedirects(answer, f"{reverse('login')}?next={reverse('case_list')}")
        # Enabling the login again does not bring the old window back to life.
        self.client.post(url, {"action": "enable"})
        self.assertEqual(theirs.get(reverse("case_list")).status_code, 302)
        self.client.post(url, {"action": "disable"})
        refused = self.sign_in("staff")
        self.assertContains(refused, "the login has been disabled")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_administrators_see_their_own_sign_ins_and_locks(self):
        for name in ("staff", "boss", "nobody"):
            for _ in range(7):
                self.sign_in(name, "wrong")
        elsewhere = Client(REMOTE_ADDR="192.0.2.7")
        elsewhere.post(reverse("login"), {"username": "boss", "password": PASSWORD})
        new = {"new_password1": PASSWORD + "2", "new_password2": PASSWORD + "2"}
        elsewhere.post(reverse("password_change"), {"old_password": PASSWORD} | new)
        call_command("create_admin", "boss", stdout=StringIO())
        entries = HistoryEntry.objects.order_by("pk").values_list("who", "action")
        done = ["Sign-in locked", "Signed in", "Changed own password"]
        done += ["Password set on the server"]
        self.assertEqual(
            list(entries),
            [("staff (staff)", done[0])] + [("boss (boss)", text) for text in done],
        )
        self.sign_in("officer")
        page = self.client.get(reverse("history"))
        self.assertContains(page, "staff (staff)")
        self.assertNotContains(page, "boss (boss)")
        User.objects.filter(username="boss").update(must_change_password=False)
        self.client.force_login(
            User.objects.get(username="boss"), "django.contrib.auth.backends.ModelBackend"
        )
        page = self.client.get(reverse("history"))
        for text in done:
            self.assertContains(page, f"<b>{text}</b>", count=1)
        self.assertNotContains(page, "staff (staff)")

    def test_create_admin_command(self):
        out = StringIO()
        call_command("create_admin", "Root", stdout=out)
        password = re.search(r"password: (\S+)", out.getvalue())[1]
        self.assertRedirects(
            self.sign_in("root", password),
            reverse("home"),
            fetch_redirect_response=False,
        )


@skipUnlessDBFeature("has_select_for_update")  # SQLite allows one writer at a time
class SameMomentTests(TransactionTestCase):
    """Something is done to a login while another request about it waits for the row."""

    def setUp(self):
        self.office = Office.objects.create(name="Office A")
        people = [("boss", None, "admin"), ("staff", self.office, "staff")]
        for name, office, role in people:
            user = User(username=name, office=office, role=role)
            user.must_change_password = False
            user.set_password(PASSWORD)
            user.save()
        self.staff = user

    def browser(self, name="staff"):
        client = Client()
        client.force_login(
            User.objects.get(username=name), "django.contrib.auth.backends.ModelBackend"
        )
        return client

    def while_waiting(self, posts, change, row=None):
        """Sends every (client, url, data) and calls `change` when all of them wait."""
        answers, row = [], row or self.staff

        def send(client, url, data):
            answers.append(client.post(url, data))
            connection.close()

        with transaction.atomic():
            type(row).objects.select_for_update(no_key=True).get(pk=row.pk)
            threads = [Thread(target=send, args=post) for post in posts]
            for thread in threads:
                thread.start()
            waiting = "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type='Lock'"
            waiting += " AND datname = current_database()"
            for _ in range(100):
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_stat_clear_snapshot()")
                    if cursor.execute(waiting).fetchone()[0] >= len(posts):
                        break
                sleep(0.05)
            else:
                self.fail("The requests did not wait for the row.")
            change()
        for thread in threads:
            thread.join()
        self.staff.refresh_from_db()
        return answers

    def new_password(self, old=PASSWORD):
        new = {"new_password1": PASSWORD + "2", "new_password2": PASSWORD + "2"}
        return reverse("password_change"), {"old_password": old} | new

    def test_a_new_password_does_not_undo_what_an_administrator_did(self):
        def disable():
            User.objects.filter(pk=self.staff.pk).update(is_active=False)

        def reset():
            self.staff.set_password("Temporary-1234")
            self.staff.save()

        for change in (disable, reset):
            with self.subTest(change.__name__):
                self.staff.is_active = True
                self.staff.set_password(PASSWORD)
                self.staff.save()
                post = (self.browser(), *self.new_password())
                [answer] = self.while_waiting([post], change)
                self.assertRedirects(
                    answer, reverse("login"), fetch_redirect_response=False
                )
                self.assertEqual(self.staff.is_active, change is reset)
                self.assertFalse(self.staff.check_password(PASSWORD + "2"))
        self.assertFalse(HistoryEntry.objects.exists())

    def test_two_administrators_do_not_undo_each_other(self):
        url = reverse("admin_user", args=[self.staff.pk])

        def disable():
            User.objects.filter(pk=self.staff.pk).update(is_active=False)

        post = (self.browser("boss"), url, {"action": "password"})
        [answer] = self.while_waiting([post], disable)
        self.assertFalse(self.staff.is_active)
        self.assertTrue(self.staff.check_password(answer.context["password"]))

    def test_an_office_is_closed_after_a_change_that_came_first(self):
        def rename():
            Office.objects.filter(pk=self.office.pk).update(name="Renamed")

        url = reverse("admin_office_status", args=[self.office.pk])
        self.while_waiting(
            [(self.browser("boss"), url, {"active": "0"})], rename, self.office
        )
        self.office.refresh_from_db()
        self.assertEqual((self.office.name, self.office.active), ("Renamed", False))

    def test_tries_at_the_same_moment_are_all_counted(self):
        one, two = self.browser(), self.browser()
        posts = [(one if i % 2 else two, *self.new_password("wrong")) for i in range(8)]
        answers = self.while_waiting(posts, lambda: None)
        shown = [a for a in answers if a.status_code == 200]
        self.assertEqual(len(shown), 4)
        for browser in (one, two):
            self.assertEqual(browser.get(reverse("home")).url, "/login/?next=/")
        self.assertEqual(self.staff.wrong_passwords, 0)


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
        first = User.objects.get(username="officer")
        record(first, "Edited", case, "By someone else")
        second = FORM | {"lessor": "Second", "pay_amount": ["60000"], "version": 1}
        reply = self.client.post(url, second)
        self.assertContains(reply, "officer (officer) changed", status_code=400)
        for text in ('value="Second"', "Lessor: First → Second", "50,000 → Advance"):
            self.assertContains(reply, text, status_code=400)
        self.assertNotContains(reply, "Total payable</span>", status_code=400)
        # The page asks before leaving: this is not saved. A fresh form has nothing to lose.
        self.assertContains(reply, " data-unsaved>", status_code=400)
        self.assertNotContains(self.client.get(url), "data-unsaved")
        case.refresh_from_db()
        self.assertEqual(case.lessor, "First")
        # A second save is a decision, and only about the version that was shown.
        self.assertContains(reply, 'name="version" value="2"', status_code=400)
        self.assertContains(reply, 'name="replaces" value="2"', status_code=400)
        again = second | {"version": 2, "replaces": 2}
        self.client.post(url, FORM | {"lessor": "Third", "version": 2})
        self.assertEqual(self.client.post(url, again).status_code, 400)
        record(first, "Edited", case, "By someone else")
        self.assertRedirects(
            self.client.post(url, again | {"version": 3, "replaces": 3}),
            reverse("case_detail", args=[case.pk]),
        )
        case.refresh_from_db()
        self.assertEqual((case.lessor, case.version), ("Second", 4))
        detail = HistoryEntry.objects.filter(action="Edited").first().detail
        self.assertIn("Replaced what was saved meanwhile (officer (officer))", detail)
        self.assertIn("Lessor: Third → Second", detail)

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

    def test_going_back_and_saving_other_figures_does_not_lose_them(self):
        self.sign_in("staff")
        url, key = reverse("case_new"), "0b0f7e0c-6b1c-4a52-9d0e-3f2f0d1f7a10"
        self.client.post(url, FORM | {"form_key": key})
        other = FORM | {"monthly_rent": "77000", "form_key": key}
        page = self.client.post(url, other)
        first = LeaseCase.objects.get()
        self.assertContains(page, f"saved already as {first.number}", status_code=400)
        self.assertContains(page, "→ ₹ 77,000", status_code=400)
        self.assertContains(page, 'value="77000"', status_code=400)
        self.client.post(url, other | {"form_key": page.context["form_key"]})
        rents = [c.inputs["monthly_rent"] for c in LeaseCase.objects.order_by("pk")]
        self.assertEqual(rents, [float(FORM["monthly_rent"]), 77000])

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

    # A lease with paise, part of a year, an increase that is rounded, and payments.
    FULL = {
        "start_date": "2026-04-01",
        "end_date": "2032-02-27",
        "extent": "1200.5",
        "monthly_rent": "10000.05",
        "esc_interval": "18",
        "esc_unit": "month",
        "car_count": "2",
        "car_rate": "99.5",
        "maint_rate": "2.75",
        "service_tax": "18",
        "pay_type": ["Advance", "Royalties", "Bank Guarantee Reverse"],
        "pay_amount": ["50000", "2500.4", "100000"],
    }
    HOW = (
        "Monthly rent: ₹ 10,000.05",
        "Rent increase: 5% every 18 month(s)",
        "Lease extent: 1,200.5 sq. ft",
        "The rent goes up at the start of a lease year only, so an increase every 18 "
        "months counts as every 2 years.",
        "Service tax is on the rent and parking.",
        "Amount = monthly rent × months + monthly rent ÷ 30 × days. Amounts are worked "
        "out in full and then shown in whole rupees.",
    )

    def report(self, case):
        reply = self.client.get(reverse("case_report", args=[case.pk]))
        doc = Document(BytesIO(reply.content))
        tables = [[[c.text for c in r.cells] for r in t.rows] for t in doc.tables]
        return [p.text for p in doc.paragraphs], tables

    def test_the_report_does_not_end_with_an_empty_page(self):
        case = self.make(**self.FULL)
        reply = self.client.get(reverse("case_report", args=[case.pk]))
        last = Document(BytesIO(reply.content)).paragraphs[-1]
        self.assertEqual((last.text, last.paragraph_format.line_spacing), ("", Pt(1)))

    def test_every_row_of_the_word_report(self):
        case = self.make(**self.FULL)
        text, tables = self.report(case)
        r = case.result
        items = [
            [["Item", "Amount"], *([x["label"], inr(x["value"])] for x in r[part])]
            for part in ("duty", "summary")
        ]
        rent = [
            [
                f"Year {x['year']}" + (" (partial)" if x["partial"] else ""),
                f"{x['escalation']}%",
                inr(x["monthly"]),
                str(x["months"]),
                str(x["days"]),
                inr(x["amount"]),
            ]
            for x in r["rent"]
        ]
        self.assertEqual(
            tables[0],
            [
                ["Item", "Amount"],
                ["Grand Total", inr(r["grand_total"])],
                [r["duty"][-1]["label"], inr(r["total_payable"])],
            ],
        )
        self.assertEqual(tables[1:3], items)
        self.assertEqual(
            tables[3],
            [
                ["Year", "Increase", "Monthly rent", "Months", "Days", "Amount"],
                *rent,
                ["Total rent", "", "", "", "", inr(r["total_rent"])],
            ],
        )
        # Worked out by hand: 10,000.05 × 1.05 × 1.05 = 11,025.06 for 10 months 27 days.
        self.assertEqual(
            rent[-1], ["Year 6 (partial)", "0%", "₹ 11,025", "10", "27", "₹ 1,20,173"]
        )
        self.assertEqual(
            tables[4],
            [
                ["Item", "Extent / count", "Rate", "Months", "Amount"],
                ["Car Parking (count × rate × months)", "2", "₹ 99.5", "70", "₹ 13,930"],
                ["Two-Wheeler Parking (count × rate × months)", "0", "₹ 0", "70", "₹ 0"],
                [
                    "Maintenance (extent × rate × months)",
                    *("1,200.5", "₹ 2.75", "70", "₹ 2,31,096"),
                ],
            ],
        )
        self.assertEqual(
            tables[5],
            [
                ["Payment", "Amount"],
                ["Advance (Lessee → Lessor)", "₹ 50,000"],
                ["Royalties (Lessee → Lessor)", "₹ 2,500"],
                ["Bank Guarantee (Lessor → Lessee)", "₹ 1,00,000"],
                ["Total (Lessee → Lessor, included in Grand Total)", "₹ 52,500"],
                [
                    "Bank Guarantee (Lessor → Lessee, not included in Grand Total)",
                    "₹ 1,00,000",
                ],
            ],
        )
        self.assertEqual(len(tables), 6)
        for said in (*self.HOW, r["slab"], "Other charges (70 months + 27 days)"):
            self.assertIn(said, text)

    def test_the_word_report_keeps_short_tables_whole_and_numbers_its_pages(self):
        def kept(table):
            """For each row: whether it stays with the next one."""
            rows = [[c.paragraphs[0] for c in row.cells] for row in table.rows]
            return [all(p.paragraph_format.keep_with_next for p in row) for row in rows]

        def read(**changes):
            case = self.make(**self.FULL | changes)
            reply = self.client.get(reverse("case_report", args=[case.pk]))
            return Document(BytesIO(reply.content))

        doc = read()
        for table in doc.tables:
            rows = len(table.rows)
            self.assertEqual(kept(table), [True] * (rows - 1) + [False])
            xml = table._tbl.xml
            self.assertEqual(xml.count("<w:cantSplit/>"), rows)
        # From each heading to its table, every paragraph stays with the next one.
        for block in doc.element.body.iterchildren():
            if block.tag.endswith("}tbl"):
                above = block.getprevious()
                heading = "Heading" in above.xml
                self.assertTrue(heading or "<w:keepNext/>" in above.xml, above.xml[:300])
        footer = doc.sections[0].footer
        self.assertEqual(footer.paragraphs[-1]._p.xml.count("w:fldSimple w:instr"), 2)
        for code in ('"PAGE"', '"NUMPAGES"'):
            self.assertIn(code, footer.paragraphs[-1]._p.xml)
        # The total of a long table is never alone on a page either.
        rent = kept(read(end_date="2055-03-31").tables[3])
        self.assertEqual(rent, [True] * 3 + [False] * 25 + [True] * 2 + [False])

    def test_an_old_increase_of_one_and_a_half_years_is_explained(self):
        case = self.make(**self.FULL)
        case.inputs |= {"esc_interval": 1.5, "esc_unit": "year"}
        case.save()
        said = "an increase every 1.5 years counts as every 2 years."
        self.assertContains(self.client.get(reverse("case_detail", args=[case.pk])), said)
        self.assertIn(said, "\n".join(self.report(case)[0]))

    def test_the_pages_say_how_the_sums_work(self):
        case = self.make(**self.FULL)
        for reply in (
            self.client.get(reverse("case_detail", args=[case.pk])),
            self.client.get(reverse("case_edit", args=[case.pk])),
            self.client.post(reverse("preview"), FORM | self.FULL),
        ):
            for said in self.HOW:
                self.assertContains(reply, said)
            self.assertContains(reply, "Total (Lessee → Lessor, included in Grand Total)")

    def test_a_point_to_check_is_said_only_where_it_applies(self):
        case = self.make(pay_type=[], pay_amount=[])
        text, tables = self.report(case)
        self.assertNotIn("Points to check before using this report", text)
        self.assertNotIn("Service tax is on the rent and parking.", text)
        self.assertIn("No deposits or other payments.", text)
        self.assertEqual(len(tables), 5)
        for changes, said in (
            ({"stamp_paid": "999999"}, "The net stamp duty is below zero, and this lowers"),
            ({"monthly_rent": "0"}, "The monthly rent is 0."),
            ({"maint_fixed": "500"}, "Fixed maintenance (₹ / month) 500 is not used, "),
        ):
            text = "\n".join(self.report(self.make(**changes))[0])
            self.assertIn("Points to check before using this report\n" + said, text)
            page = self.client.post(reverse("preview"), FORM | changes)
            self.assertContains(page, said)
        text, _ = self.report(self.make(esc_interval="24", esc_unit="month"))
        self.assertNotIn("Points to check before using this report", text)


class HeaderTests(Base):
    def test_security_headers(self):
        reply = self.client.get(reverse("login"))
        self.assertIn("default-src 'self'", reply["Content-Security-Policy"])
        self.assertEqual(reply["X-Frame-Options"], "DENY")
        self.sign_in("staff")
        page = self.client.get(reverse("case_list"))
        self.assertEqual(page["Cache-Control"], "no-store")


class ProductionTests(SimpleTestCase):
    """The settings of a real server, read in a new process without APP_DEV."""

    def start(self, code, **env):
        kept = {k: v for k, v in os.environ.items() if not k.startswith("APP_")}
        return subprocess.run(
            [sys.executable, "-c", "import django; django.setup()\n" + code],
            cwd=settings.BASE_DIR,
            env=kept | {"DJANGO_SETTINGS_MODULE": "config.settings"} | env,
            capture_output=True,
            text=True,
        )

    def test_only_https_and_short_sessions(self):
        done = self.start(
            "import json\n"
            "from django.conf import settings as s\n"
            "from django.test import Client\n"
            "host = {'host': 'lease.example.in'}\n"
            "plain = Client().get('/login/', headers=host)\n"
            "safe = Client().get('/login/', headers=host, secure=True)\n"
            "print(json.dumps({\n"
            "    'plain': [plain.status_code, plain['Location']],\n"
            "    'safe': [safe.status_code, safe['Strict-Transport-Security']],\n"
            "    'csrf cookie': bool(safe.cookies['csrftoken']['secure']),\n"
            "    'session cookie': [s.SESSION_COOKIE_SECURE, s.SESSION_COOKIE_HTTPONLY],\n"
            "    'session': [s.SESSION_COOKIE_AGE, s.SESSION_EXPIRE_AT_BROWSER_CLOSE],\n"
            "    'debug': s.DEBUG,\n"
            "}))",
            APP_SECRET_KEY="x",
            APP_HOSTS="lease.example.in",
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(
            json.loads(done.stdout),
            {
                "plain": [301, "https://lease.example.in/login/"],
                "safe": [200, "max-age=31536000"],
                "csrf cookie": True,
                "session cookie": [True, True],
                "session": [3600, True],
                "debug": False,
            },
        )

    def test_no_start_without_a_key(self):
        done = self.start("")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("Set APP_SECRET_KEY", done.stderr)


class SessionTests(Base):
    def test_every_page_starts_the_hour_again(self):
        self.sign_in("staff")
        half = timezone.now() + timedelta(minutes=30)
        Session.objects.update(expire_date=half)
        self.client.get(reverse("case_list"))
        left = Session.objects.get().expire_date - half
        self.assertGreater(left, timedelta(minutes=29))

    def test_the_sign_out_address_opened_as_a_page(self):
        """Only the button signs out, so another site cannot do it with a link."""
        self.sign_in("staff")
        answer = self.client.get(reverse("logout"), follow=True)
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 200)

    def check_signed_out(self, name, *args, **data):
        """The administrator works on another computer, so nobody signs out here."""
        self.sign_in("staff")
        boss = Client()
        boss.post(reverse("login"), {"username": "boss", "password": PASSWORD})
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 200)
        [(field, values)] = data.items()
        for value in values:  # off and on again
            answer = boss.post(reverse(name, args=args), {field: value})
            self.assertEqual(answer.status_code, 302)
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)
        self.assertEqual(boss.get(reverse("admin_home")).status_code, 200)

    def test_a_disabled_login_does_not_come_back_by_itself(self):
        staff = User.objects.get(username="staff")
        self.check_signed_out("admin_user", staff.pk, action=["disable", "enable"])

    def test_a_closed_office_is_signed_out(self):
        self.check_signed_out("admin_office_status", self.a.pk, active=["0", "1"])

    def test_a_new_password_signs_the_person_out(self):
        staff = User.objects.get(username="staff")
        self.sign_in("staff")
        boss = Client()
        boss.post(reverse("login"), {"username": "boss", "password": PASSWORD})
        boss.post(reverse("admin_user", args=[staff.pk]), {"action": "password"})
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)

    def other_window(self, name="staff"):
        client = Client()
        client.post(reverse("login"), {"username": name, "password": PASSWORD})
        self.assertEqual(client.get(reverse("case_list")).status_code, 200)
        return client

    def test_an_own_new_password_ends_the_other_windows(self):
        other = self.other_window()
        self.sign_in("staff")
        new = {"new_password1": PASSWORD + "x", "new_password2": PASSWORD + "x"}
        answer = self.client.post(
            reverse("password_change"), {"old_password": PASSWORD} | new
        )
        self.assertEqual(answer.status_code, 302)
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 200)
        self.assertEqual(other.get(reverse("case_list")).status_code, 302)

    def test_another_role_counts_at_once(self):
        self.sign_in("officer")
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)
        User.objects.filter(username="officer").update(role="viewer")
        for name in ("history", "case_new"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_a_session_from_before_signing_in_is_not_used(self):
        """Nobody can hand out a cookie and then share the session of the other person."""
        old = SessionStore()
        old["planted"] = "x"
        old.save()
        self.client.cookies["sessionid"] = old.session_key
        data = {"username": "staff", "password": PASSWORD}
        self.client.post(reverse("login"), data)
        self.assertNotEqual(self.client.cookies["sessionid"].value, old.session_key)
        self.assertFalse(SessionStore().exists(old.session_key))
        self.client.get(reverse("logout"))  # a link or a picture cannot sign out
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 200)
        key = self.client.cookies["sessionid"].value
        self.client.post(reverse("logout"))
        self.assertFalse(SessionStore().exists(key))

    def test_signing_in_does_not_lead_to_another_site(self):
        right = {"username": "staff", "password": PASSWORD}
        for to in ["https://example.com/", "//example.com", "/\\example.com", "javascript:a"]:
            for sent in ({"next": to}, {}):
                with self.subTest(to=to, sent=sent):
                    url = f"{reverse('login')}?{urlencode({'next': to})}"
                    answer = Client().post(url, right | sent)
                    self.assertRedirects(
                        answer, reverse("home"), fetch_redirect_response=False
                    )
        self.sign_in("staff")  # and also when signed in already
        answer = self.client.get(reverse("login"), {"next": "https://example.com/"})
        self.assertEqual(answer["Location"], reverse("home"))

    def test_the_own_password_cannot_be_guessed(self):
        self.sign_in("staff")
        for _ in range(5):
            form = {"old_password": "wrong", "new_password1": "x", "new_password2": "x"}
            answer = self.client.post(reverse("password_change"), form)
        self.assertRedirects(answer, reverse("login"))
        self.assertEqual(self.client.get(reverse("case_list")).status_code, 302)

    def test_a_second_browser_gives_no_more_tries(self):
        wrong = {"old_password": "wrong", "new_password1": "x", "new_password2": "x"}
        browsers = [Client(), Client()]
        for browser in browsers:
            browser.post(reverse("login"), {"username": "staff", "password": PASSWORD})
        answers = [
            browsers[i % 2].post(reverse("password_change"), wrong) for i in range(5)
        ]
        self.assertEqual([a.status_code for a in answers], [200] * 4 + [302])
        for browser in browsers:  # both are signed out
            self.assertEqual(browser.get(reverse("case_list")).status_code, 302)
        # Then it starts again: one slip is no reason to be signed out.
        self.sign_in("staff")
        answer = self.client.post(reverse("password_change"), wrong)
        self.assertEqual(answer.status_code, 200)

    def test_a_stronger_hash_never_brings_an_old_password_back(self):
        weak = PBKDF2PasswordHasher().encode(PASSWORD, "invented-salt-1", iterations=1000)
        User.objects.filter(username="staff").update(password=weak)
        strong = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
        with override_settings(PASSWORD_HASHERS=strong):
            # Three sign-ins have read the old hash. A reset comes before the last one.
            one, two, late = [User.objects.get(username="staff") for _ in range(3)]
            self.assertTrue(one.check_password(PASSWORD) and two.check_password(PASSWORD))
            staff = User.objects.get(username="staff")
            self.assertNotIn("$1000$", staff.password)
            self.assertEqual({one.password, two.password}, {staff.password})
            self.assertFalse(two.check_password("wrong"))
            staff.set_password("Temporary-1234")
            staff.save()
            self.assertFalse(late.check_password(PASSWORD))
            staff.refresh_from_db()
            self.assertTrue(staff.check_password("Temporary-1234"))

    def test_page_titles_name_nobody(self):
        self.sign_in("boss")
        page = self.client.get(reverse("admin_office", args=[self.a.pk]))
        self.assertContains(page, "<title>Office</title>")

    def test_control_characters_do_not_break_the_report(self):
        case = self.make()
        LeaseCase.objects.update(lessor="A\x0bB")
        answer = self.client.get(reverse("case_report", args=[case.pk]))
        self.assertEqual(answer.status_code, 200)
