import tempfile
from pathlib import Path

from django.test import override_settings
from django.urls import reverse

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
        for url in [reverse("sheet"), reverse("sheet_file")]:
            self.client.logout()
            self.assertEqual(self.client.get(url).status_code, 302)
            self.sign_in("boss")
            self.assertEqual(self.client.get(url).status_code, 403)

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
