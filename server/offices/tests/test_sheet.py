import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings as conf
from django.test import override_settings
from django.urls import reverse

from offices.models import Office, User

from .test_access import Base

SHEET = b"<!doctype html>\r\n<title>Sample</title><body><script>1</script></body>"


class SheetTests(Base):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "sheet.html"
        self.path.write_bytes(SHEET)
        settings = override_settings(SHEET_FILE=self.path)
        settings.enable()
        self.addCleanup(settings.disable)

    def test_office_logins_get_the_sheet(self):
        for name in ["officer", "staff", "viewer"]:
            self.sign_in(name)
            self.assertContains(self.client.get(reverse("sheet")), "<iframe")
            answer = self.client.get(reverse("sheet_file"))
            self.assertEqual(answer["X-Frame-Options"], "SAMEORIGIN")
            page = answer.content
            if name == "viewer":
                self.assertEqual(page, SHEET)
            else:  # only the document reader is added
                start, end = SHEET.split(b"</body>")
                self.assertTrue(page.startswith(start))
                self.assertIn(b"doc-reader.js", page)
                self.assertTrue(page.endswith(b"</body>" + end))
        self.assertEqual(self.path.read_bytes(), SHEET)

    def test_others_are_refused(self):
        for url, status in [(reverse("sheet"), 302), (reverse("sheet_file"), 403)]:
            self.client.logout()
            self.assertEqual(self.client.get(url).status_code, status)
            self.sign_in("boss")
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_the_frame_never_shows_another_page(self):
        """It would stay empty, so the whole window opens the sheet again and says why."""
        staff = User.objects.get(username="staff")
        login, page = reverse("login"), reverse("sheet")

        def boss():
            self.sign_in("boss")

        def temporary():
            User.objects.filter(pk=staff.pk).update(must_change_password=True)

        def disabled():
            User.objects.filter(pk=staff.pk).update(is_active=False)

        def closed():
            Office.objects.filter(pk=staff.office_id).update(active=False)

        for end, says in [
            (self.client.logout, f"{login}?next={page}"),
            (boss, None),
            (temporary, reverse("password_change")),
            (disabled, f"{login}?next={page}"),
            (closed, f"{login}?next={page}"),
            (self.path.unlink, None),
        ]:
            with self.subTest(end=end.__name__):
                User.objects.filter(pk=staff.pk).update(
                    is_active=True, must_change_password=False
                )
                self.sign_in("staff")
                self.assertEqual(
                    self.client.get(reverse("sheet_file")).status_code, 200
                )
                end()
                answer = self.client.get(reverse("sheet_file"))
                self.assertIn(answer.status_code, (403, 404))
                self.assertContains(
                    answer, "leave-frame.js", status_code=answer.status_code
                )
                self.assertContains(
                    answer, f'href="{page}"', status_code=answer.status_code
                )
                self.assertEqual(answer["X-Frame-Options"], "SAMEORIGIN")
                rules = answer["Content-Security-Policy"]
                self.assertIn("frame-ancestors 'self'", rules)
                self.assertNotIn("unsafe", rules)
                top = self.client.get(page)
                if says:
                    self.assertRedirects(top, says, fetch_redirect_response=False)
                else:
                    self.assertNotContains(top, "<iframe", status_code=top.status_code)
                if end == closed:
                    Office.objects.filter(pk=staff.office_id).update(active=True)

    def test_an_error_in_the_frame_can_be_read(self):
        """It does not open the window again: that could go on for ever."""
        self.sign_in("staff")
        self.client.raise_request_exception = False
        with mock.patch("offices.views.worklist.fill", side_effect=RuntimeError):
            answer = self.client.get(reverse("sheet_file"))
        self.assertEqual(answer.status_code, 500)
        self.assertEqual(answer["X-Frame-Options"], "SAMEORIGIN")
        self.assertNotIn(b"leave-frame.js", answer.content)

    def test_only_the_sheet_has_the_looser_policy(self):
        self.sign_in("staff")
        for name, loose in [("sheet_file", True), ("sheet", False)]:
            answer = self.client.get(reverse(name))
            self.assertEqual(
                "unsafe-inline" in answer["Content-Security-Policy"], loose
            )

    def test_the_sheet_may_use_our_look_and_letters(self):
        self.sign_in("staff")
        rules = self.client.get(reverse("sheet_file"))["Content-Security-Policy"]
        for kind in ("style-src", "font-src"):
            self.assertIn(f"{kind} 'self' ", rules)

    def test_google_is_allowed_only_for_a_sheet_that_asks_first(self):
        self.sign_in("staff")

        def answer():
            page = self.client.get(reverse("sheet_file"))
            hidden = b"#trBtn{display:none}" in page.content
            return hidden, "google" in page["Content-Security-Policy"]

        older = b'<head></head><body><script id="saveBackupAddon"></script></body>'
        self.path.write_bytes(older)
        self.assertEqual(answer(), (True, False))
        self.path.write_bytes(older.replace(b"<body>", b'<body><p id="gtAsk"></p>'))
        self.assertEqual(answer(), (False, True))
        rules = self.client.get(reverse("sheet_file"))["Content-Security-Policy"]
        self.assertNotIn("fonts.g", rules)
        self.assertIn("font-src 'self' data:;", rules)
        with override_settings(SHEET_TRANSLATE=False):
            self.assertEqual(answer(), (True, False))

    def test_translation_is_switched_off_with_one_setting(self):
        ask = "from config import settings; print(settings.SHEET_TRANSLATE)"
        for value, on in [("", "True"), ("1", "False")]:
            env = os.environ | {"APP_DEV": "1", "APP_NO_TRANSLATE": value}
            run = [sys.executable, "-c", ask]
            said = subprocess.check_output(run, env=env, cwd=conf.BASE_DIR, text=True)
            self.assertEqual(said.strip(), on)

    def test_first_page_after_sign_in(self):
        for name, first in [("staff", "sheet"), ("boss", "admin_home")]:
            self.sign_in(name)
            self.assertRedirects(self.client.get(reverse("home")), reverse(first))
        self.path.unlink()
        self.sign_in("staff")
        self.assertRedirects(self.client.get(reverse("home")), reverse("case_list"))

    def test_missing_file_is_explained(self):
        self.path.unlink()
        self.sign_in("staff")
        self.assertContains(self.client.get(reverse("sheet")), "not been added")
        self.assertEqual(self.client.get(reverse("sheet_file")).status_code, 404)
