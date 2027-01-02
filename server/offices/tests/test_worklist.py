import json
import tempfile
import uuid
from datetime import timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.core.management import call_command
from django.test import Client, override_settings
from django.urls import reverse
from django.utils import timezone

from offices import worklist
from offices.models import DataMark, HistoryEntry, User, WorkItem

from .page_client import PageClient
from .test_access import Base

ROWS = [{"tp": "TP/100000001/2026", "nature": "Sale"}, {"tp": "TP/100000002/2026"}]
START, END = "<body><script>var dcRows = ", ";\n var x;</script></body>"


class WorkListTests(Base):
    client_class = PageClient

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / f"office-{self.a.pk}.html"
        self.path.write_text(START + json.dumps(ROWS) + END, encoding="utf-8")
        general = self.path.with_name("sheet.html")
        general.write_text(START + json.dumps(ROWS) + END, encoding="utf-8")
        settings = override_settings(SHEET_FILE=general)
        settings.enable()
        self.addCleanup(settings.disable)

    def rows(self, name):
        self.sign_in(name)
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertTrue(page.startswith(START))
        return json.JSONDecoder().raw_decode(page, len(START))[0]

    def save(self, key, version, row=None, **more):
        return self.client.post(
            reverse("work_list_save"),
            json.dumps({"key": str(key), "version": version, "row": row, **more}),
            content_type="application/json",
        )

    def test_rows_are_imported_once_for_each_office(self):
        first = self.rows("staff")
        self.assertEqual([r["tp"] for r in first], [r["tp"] for r in ROWS])
        self.assertEqual(self.rows("officer"), first)
        self.assertEqual(WorkItem.objects.count(), 2)

    def own_sheet(self, *rows):
        self.path.write_text(START + json.dumps(rows) + END, encoding="utf-8")
        self.sign_in("staff")
        return self.client.get(reverse("sheet_file")).content.decode()

    def test_numbers_in_an_own_sheet_become_text(self):
        numbers = {"tp": 7, "extent": 1200.0, "built": 0, "sno": 4.5, "pr": None}
        page = self.own_sheet({"tp": "TP/1"}, numbers)
        self.assertNotIn('data-save=""', page)
        self.assertIn('data-problem=""', page)
        row = self.rows("staff")[1]
        self.assertEqual(
            [row[name] for name in numbers], ["7", "1200", "0", "4.5", ""]
        )
        line = HistoryEntry.objects.get(action="Imported work list")
        self.assertEqual(line.detail, "2 rows from the sheet")

    def test_a_row_that_cannot_be_moved_is_named(self):
        for row, name in [
            ({"tp": "TP/2", "remark": "x" * 5001}, "Row 2 (TP/2): “Schedule / remark”"),
            ({"files": ["x"] * 101}, "Row 2 (No number): This row has too many files"),
            ({"tp": ["x"]}, "could not be understood"),
            ({"tp": "TP/3", "built": True}, "Row 2 (TP/3): This row could not be"),
            ("x", "Row 2: This row could not be understood"),
        ]:
            page = self.own_sheet({"tp": "TP/1"}, row)
            self.assertIn('data-save=""', page)
            self.assertIn(name, page)
            self.assertFalse(WorkItem.objects.exists())

    def test_a_page_from_before_a_restore_cannot_save(self):
        row = self.rows("staff")[0]
        old = DataMark.current()
        call_command("mark_restored", stdout=StringIO())
        self.sign_in("staff")
        for headers in [{"X-Sheet-Mark": old}, {"X-Sheet-Mark": ""}]:
            answer = self.client.post(
                reverse("work_list_save"),
                json.dumps({"key": row["_key"], "version": 1, "delete": True}),
                content_type="application/json",
                headers=headers,
            )
            self.assertEqual(answer.status_code, 412)
            self.assertIn("restored from a backup", answer.json()["error"])
        self.assertEqual(len(self.rows("staff")), 2)

    def test_a_viewer_reads_but_does_not_import_or_save(self):
        self.assertEqual(self.rows("viewer"), ROWS)
        self.assertFalse(WorkItem.objects.exists())
        self.assertEqual(self.save(uuid.uuid4(), 0, {"tp": "x"}).status_code, 403)
        self.sign_in("boss")
        self.assertEqual(self.save(uuid.uuid4(), 0, {"tp": "x"}).status_code, 403)

    def test_added_changed_and_deleted_rows_stay_after_a_refresh(self):
        first, second = self.rows("staff")
        key = uuid.uuid4()
        new = {"tp": "TP/100000003/2026", "remark": "தமிழ்", "files": ["a.pdf"]}
        self.assertEqual(self.save(key, 0, new).json(), {"version": 1})
        self.assertEqual(self.save(key, 0, new).json(), {"version": 1})  # repeated
        self.save(first["_key"], 1, first | {"village": "Samplevakkam"})
        self.save(second["_key"], 1, delete=True)
        rows = self.rows("viewer")
        self.assertEqual([r["tp"][-6] for r in rows], ["1", "3"])
        self.assertEqual(rows[0]["village"], "Samplevakkam")
        self.assertEqual(rows[1]["remark"], "தமிழ்")
        self.assertEqual(rows[1]["files"], ["a.pdf"])

    def test_the_copy_kept_in_the_browser_is_dropped(self):
        # The sheet would otherwise put it back over the rows of the server: old rows,
        # or those of another office on a shared computer.
        for name in ["staff", "viewer"]:
            self.rows(name)
            page = self.client.get(reverse("sheet_file")).content.decode()
            after = json.JSONDecoder().raw_decode(page, len(START))[1]
            self.assertTrue(page[after:].startswith(worklist.FORGET + ";\n"))

    def test_deleting_every_row_does_not_import_them_again(self):
        for row in self.rows("staff"):
            self.save(row["_key"], 1, delete=True)
        self.assertEqual(self.rows("staff"), [])

    def test_newer_work_is_never_overwritten(self):
        row = self.rows("officer")[0]
        self.save(row["_key"], 1, row | {"village": "First"})
        self.sign_in("staff")
        answer = self.save(row["_key"], 1, row | {"village": "Second"})
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()["row"]["village"], "First")
        self.assertEqual(self.save(row["_key"], 1, delete=True).status_code, 409)
        self.assertEqual(self.rows("staff")[0]["village"], "First")

    def test_a_lost_answer_is_no_clash(self):
        row = self.rows("staff")[0]
        first, second = row | {"village": "First"}, row | {"village": "Second"}
        self.save(row["_key"], 1, first)  # the page never sees this answer

        def send(data, prev):
            body = {"key": row["_key"], "version": 1, "row": data, "prev": prev}
            return self.client.post(
                reverse("work_list_save"), body, content_type="application/json"
            )

        self.assertEqual(send(second, [row]).status_code, 409)
        self.assertEqual(send(second, [first]).json(), {"version": 3})
        # Put back while an earlier text is still on its way: that one comes too late.
        self.assertEqual(send(second, [first]).json(), {"version": 4})
        self.assertEqual(send(first, []).status_code, 409)
        self.assertEqual(self.rows("staff")[0]["village"], "Second")

    def test_offices_do_not_share_rows(self):
        row = self.rows("staff")[0]
        self.rows("other")
        self.save(row["_key"], 1, row | {"village": "Elsewhere"})
        self.assertNotIn("Elsewhere", json.dumps(self.rows("staff")))

    def test_text_cannot_break_out_of_the_page(self):
        self.rows("staff")
        self.save(uuid.uuid4(), 0, {"tp": "</script><b>", "extra": "x"})
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertNotIn("</script><b>", page)
        row = self.rows("staff")[-1]
        self.assertEqual(row["tp"], "</script><b>")
        self.assertNotIn("extra", row)

    def test_bad_requests_are_refused(self):
        self.sign_in("staff")
        for row in [None, {"tp": 5}, {"tp": "x" * 5001}, {"files": "x"}]:
            self.assertEqual(self.save(uuid.uuid4(), 0, row).status_code, 400)
        self.assertEqual(self.save("no", 0, {}).status_code, 400)
        self.assertEqual(self.save(uuid.uuid4(), float("inf"), {}).status_code, 400)

    def test_characters_the_database_refuses_are_left_out(self):
        self.rows("staff")
        answer = self.save(uuid.uuid4(), 0, {"tp": "T\x00P\ud800", "files": ["a\x00"]})
        self.assertEqual(answer.status_code, 200)
        row = self.rows("staff")[-1]
        self.assertEqual((row["tp"], row["files"]), ("TP", ["a"]))

    def test_a_page_opened_by_another_login_cannot_save(self):
        row = self.rows("staff")[0]
        me = str(User.objects.get(username="staff").pk)
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertIn(f'data-user="{me}"', page)
        body = {"key": row["_key"], "version": 1, "row": row}
        plain = Client()  # does not say who opened the page
        plain.force_login(
            User.objects.get(username="staff"), "django.contrib.auth.backends.ModelBackend"
        )
        answer = plain.post(
            reverse("work_list_save"), body, content_type="application/json"
        )
        self.assertEqual(answer.status_code, 403)
        for name, status in [("other", 403), ("officer", 403), ("staff", 200)]:
            self.sign_in(name)
            answer = self.client.post(
                reverse("work_list_save"),
                json.dumps({"key": row["_key"], "version": 1, "row": row}),
                content_type="application/json",
                headers={"X-Sheet-User": me},
            )
            self.assertEqual(answer.status_code, status)
            self.assertEqual("error" in answer.json(), status == 403)

    def test_history_has_one_line_for_a_spell_of_typing(self):
        row = self.rows("staff")[0]
        for version, village in enumerate(["S", "Sa", "Sam"], 1):
            self.save(row["_key"], version, row | {"village": village})
        changed = HistoryEntry.objects.filter(action="Changed work list row")
        self.assertEqual(changed.count(), 1)

    def history(self):
        lines = HistoryEntry.objects.exclude(action="Signed in").order_by("pk")
        return list(lines.values_list("action", "detail"))

    def test_history_of_a_row_from_adding_to_bringing_it_back(self):
        self.sign_in("staff")
        key, tp = uuid.uuid4(), "TP/100000009/2026"
        # The number is saved while it is being typed.
        for version, text in enumerate(["", "TP/1", tp]):
            self.save(key, version, {"tp": text, "nature": "Sale"})
        self.save(key, 3, delete=True)
        self.save(key, 4, {"tp": tp, "nature": "Sale"})
        self.save(key, 5, delete=True)
        self.save(key, 6, {"tp": "TP/2", "nature": "Sale"})
        self.assertEqual(
            self.history(),
            [
                ("Added work list row", "No number"),
                ("Changed work list row", "TP/1, before: No number"),
                ("Changed work list row", f"{tp}, before: TP/1"),
                ("Deleted work list row", tp),
                ("Brought back work list row", tp),
                ("Deleted work list row", tp),
                ("Brought back work list row", f"TP/2, before: {tp}"),
            ],
        )

    def test_editing_without_a_pause_is_written_down_again(self):
        row = self.rows("staff")[0]
        changed = HistoryEntry.objects.filter(action="Changed work list row")
        start = timezone.now()
        for minute in range(0, 25, 5):
            with patch("django.utils.timezone.now") as now:
                now.return_value = start + timedelta(minutes=minute)
                text = f"minute {minute}"
                self.save(row["_key"], minute // 5 + 1, row | {"remark": text})
        self.assertEqual(changed.count(), 3)  # after 0, 10 and 20 minutes
        # A colleague's change is always written down.
        self.sign_in("officer")
        self.save(row["_key"], 6, row | {"remark": "x"})
        self.assertEqual(changed.count(), 4)

    def test_a_field_that_is_too_long_is_named(self):
        self.sign_in("staff")
        for row, name in [
            ({"remark": "x" * 5001}, "“Schedule / remark” is longer than 5000"),
            ({"files": ["x" * 5001]}, "A file name is longer than 5000"),
        ]:
            answer = self.save(uuid.uuid4(), 0, row)
            self.assertEqual(answer.status_code, 400)
            self.assertIn(name, answer.json()["error"])

    def test_a_very_large_row_is_refused_in_words(self):
        self.sign_in("staff")
        with self.assertLogs("django.request", "WARNING"):
            answer = self.save(uuid.uuid4(), 0, {"remark": "அ" * 1_000_000})
        self.assertEqual(answer.status_code, 400)
        self.assertEqual(answer.json()["error"], "This is too large to save. Shorten it.")

    def test_a_sheet_without_a_work_list_is_left_alone(self):
        self.path.write_text("<body>Hello</body>", encoding="utf-8")
        self.sign_in("staff")
        page = self.client.get(reverse("sheet_file")).content
        self.assertTrue(page.startswith(b"<body>Hello"))
        self.assertIn(b'data-save=""', page)
        # Said by doc-reader.js if the page does have a work list.
        self.assertIn(b'data-problem="This version of the sheet is not known."', page)

    def test_a_list_that_is_worked_out_is_left_alone(self):
        code = START + json.dumps([{"tp": "TP/1"}]) + ".concat(more);</script></body>"
        self.path.write_text(code, encoding="utf-8")
        self.sign_in("staff")
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertTrue(page.startswith(code[:-7]))
        self.assertIn('data-save=""', page)
        self.assertFalse(WorkItem.objects.exists())

    def test_two_people_opening_at_once_do_not_import_twice(self):
        rows = len(self.rows("staff"))
        # The second one saw no rows yet, and then waited for the first.
        worklist._import(User.objects.get(username="officer"), [{"tp": "TP/1"}])
        self.assertEqual(WorkItem.objects.count(), rows)

    def test_page_code_cannot_hide_in_the_status(self):
        first = self.rows("staff")[0]
        code = "<img src=x onerror=alert(1)>"
        self.save(first["_key"], 1, first | {"statusOv": code})
        self.assertEqual(self.rows("officer")[0]["statusOv"], "")
        # Also when it was stored before this was checked.
        WorkItem.objects.update(data=first | {"statusOv": code})
        self.assertEqual(self.rows("officer")[0]["statusOv"], "")
        self.save(first["_key"], 1, first | {"statusOv": "Refused"})

    def test_no_other_office_gets_an_own_sheet(self):
        general = START + json.dumps([{"tp": "SAMPLE"}]) + END
        general += "<p>Sub Registrar Office, Villivakkam</p>"
        self.path.with_name("sheet.html").write_text(general, encoding="utf-8")
        self.assertEqual(len(self.rows("staff")), 2)
        self.b.name = "Office <B> 'x'"
        self.b.save()
        self.assertEqual(self.rows("other"), [])
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertNotIn(ROWS[0]["tp"], page)
        self.assertNotIn("Villivakkam", page)
        self.assertIn("<p>Office  B   x </p>", page)
        self.assertFalse(WorkItem.objects.filter(office=self.b).exists())
