import json
import re
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path
from threading import Barrier, Thread

from django.conf import settings
from django.db import connection
from django.test import Client, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone

from offices import sheetstore
from offices.models import DataMark, HistoryEntry, Office, SheetItem, User

from .page_client import PageClient
from .test_access import Base

PAGE = (
    '<html><head><title>x</title></head><body><script id="saveBackupAddon"></script>'
    '<script type="text/plain" id="biB64">PGhlYWQ+PC9oZWFkPg==</script></body></html>'
)
ENTRY = {"tp": "TP/100000001/2026", "nature": "Sale"} | {
    name: [] for name in ["docs", "patta", "parties"]
}
CHECK = {"docFull": "Doc 7/2026", "rows": []}
HEIR = {"tab": "heir", "title": "Sample family", "text": '{"v":1,"d":{}}'}


class SheetStoreTests(Base):
    client_class = PageClient

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "sheet.html"
        path.write_text(PAGE, encoding="utf-8")
        settings = override_settings(SHEET_FILE=path)
        settings.enable()
        self.addCleanup(settings.disable)

    def save(self, area, data, version=0, key=None, **headers):
        body = {"area": area, "key": str(key), "version": version, "data": data}
        return self.client.post(
            reverse("sheet_store"),
            json.dumps(body),
            content_type="application/json",
            headers=headers,
        )

    def start(self, name, **query):
        self.sign_in(name)
        page = self.client.get(reverse("sheet_file"), query).content.decode()
        return json.loads(page.split('id="srvData">')[1].split("</script>")[0])

    def add(self, area=sheetstore.ENTRY, data=ENTRY, name="staff"):
        self.sign_in(name)
        key = uuid.uuid4()
        self.assertEqual(self.save(area, data, key=key).json(), {"version": 1})
        return SheetItem.objects.get(key=key)

    def status(self, item, **more):
        item.refresh_from_db()
        url = reverse("record_status", args=[item.pk])
        return self.client.post(url, {"version": item.version} | more)

    def test_lists_are_shared_by_the_office_only(self):
        for area, data in [
            (sheetstore.ENTRY, ENTRY),
            (sheetstore.TOKEN, {"tp": "TP/2/2026"}),
            (sheetstore.INSPECTION, CHECK),
            (sheetstore.RECORD, HEIR),
        ]:
            with self.subTest(area=area):
                self.add(area, data)
                for name in ["staff", "officer", "viewer"]:
                    seen = self.start(name)["lists"][area]
                    self.assertEqual([x["data"] for x in seen], [data])
                self.assertEqual(self.start("other")["lists"][area], [])

    def test_unfinished_forms_are_personal_and_targets_are_shared(self):
        staff = User.objects.get(username="staff")
        self.sign_in("staff")
        for area in ["sheetSave.lease", sheetstore.TARGET]:
            key = sheetstore.single_key(staff, area)
            self.assertEqual(self.save(area, "text", key=key).status_code, 200)
        mine, theirs = self.start("staff")["singles"], self.start("officer")["singles"]
        self.assertEqual(mine["sheetSave.lease"]["data"], "text")
        self.assertIsNone(theirs["sheetSave.lease"]["data"])
        self.assertEqual(theirs[sheetstore.TARGET]["data"], "text")
        self.assertIsNone(self.start("other")["singles"][sheetstore.TARGET]["data"])
        # Nobody can write into a colleague's unfinished form.
        self.sign_in("officer")
        key = sheetstore.single_key(staff, "sheetSave.lease")
        self.assertEqual(self.save("sheetSave.lease", "x", 1, key).status_code, 400)
        self.assertEqual(self.save(sheetstore.ENTRY, ENTRY, 0, key).status_code, 400)

    def test_an_older_page_never_overwrites_newer_work(self):
        item = self.add()
        self.sign_in("officer")
        new = ENTRY | {"nature": "Gift"}
        self.assertEqual(self.save(item.area, new, 1, item.key).json(), {"version": 2})
        self.assertEqual(self.save(item.area, new, 1, item.key).json(), {"version": 2})
        self.sign_in("staff")
        answer = self.save(item.area, ENTRY | {"nature": "Will"}, 1, item.key)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()["data"], new)
        self.assertEqual(self.save(item.area, None, 1, item.key).status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.data, new)

    def test_deleted_entries_are_hidden_but_kept(self):
        item = self.add()
        self.assertEqual(self.save(item.area, None, 1, item.key).status_code, 200)
        self.assertEqual(self.start("staff")["lists"][item.area], [])
        self.assertNotContains(self.client.get(reverse("records")), ENTRY["tp"])
        item.refresh_from_db()
        self.assertEqual((item.deleted, item.data), (True, ENTRY))

    def test_another_office_cannot_reach_an_item(self):
        item = self.add()
        self.sign_in("other")
        self.assertEqual(self.status(item).status_code, 404)
        for name in ["sheet", "sheet_file"]:
            answer = self.client.get(reverse(name), {"open": item.pk})
            self.assertEqual(answer.status_code, 404)
        self.assertNotContains(self.client.get(reverse("records")), ENTRY["tp"])
        self.save(item.area, ENTRY | {"nature": "Gift"}, 1, item.key)  # their own copy
        item.refresh_from_db()
        self.assertEqual(item.data, ENTRY)

    def test_roles(self):
        item = self.add()
        for name, code in [("viewer", 403), ("boss", 403)]:
            self.sign_in(name)
            answer = self.save(item.area, ENTRY, key=uuid.uuid4())
            self.assertEqual(answer.status_code, code)
            self.assertEqual(self.status(item).status_code, 403)
        self.sign_in("staff")
        self.assertEqual(self.status(item).status_code, 403)
        self.client.logout()
        for name in ["sheet_store", "records"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 302)

    def test_approving_locks_and_reopening_needs_a_reason(self):
        item = self.add(sheetstore.INSPECTION, CHECK)
        self.sign_in("officer")
        old = item.version
        self.status(item)
        item.refresh_from_db()
        self.assertEqual(item.status, item.APPROVED)
        changed = CHECK | {"village": "New"}
        for data in [changed, None]:
            answer = self.save(item.area, data, item.version, item.key)
            self.assertEqual(answer.status_code, 423)
        # Nor can a second one with the same number be put beside it.
        answer = self.save(item.area, changed, key=uuid.uuid4())
        self.assertEqual(answer.status_code, 423)
        self.status(item)  # no reason
        item.refresh_from_db()
        self.assertEqual(item.status, item.APPROVED)
        self.client.post(
            reverse("record_status", args=[item.pk]), {"version": old, "reason": "x"}
        )
        item.refresh_from_db()
        self.assertEqual(item.status, item.APPROVED)
        self.status(item, reason="Wrong area")
        item.refresh_from_db()
        self.assertEqual((item.status, item.approved_by), (item.DRAFT, None))
        answer = self.save(item.area, changed, item.version, item.key)
        self.assertEqual(answer.status_code, 200)
        details = list(HistoryEntry.objects.values_list("action", "detail"))
        name = "Building inspection: Doc 7/2026"
        self.assertIn(("Approved", name), details)
        self.assertIn(("Reopened", f"{name}. Wrong area"), details)

    def test_history_gets_one_line_for_each_spell_of_editing(self):
        item = self.add()
        version = 1
        for word in ["Gift", "Will", "Lease"]:
            data = ENTRY | {"nature": word}
            version = self.save(item.area, data, version, item.key).json()["version"]
        first = HistoryEntry.objects.get(action="Saved in the sheet")
        self.assertEqual(first.detail, f"Saved entry: {ENTRY['tp']}")
        entries = HistoryEntry.objects.filter(action="Changed in the sheet")
        self.assertEqual(entries.count(), 0)  # still the spell that created it
        long_ago = timezone.now() - timedelta(hours=1)
        SheetItem.objects.update(logged_at=long_ago)
        self.save(item.area, ENTRY, version, item.key)
        self.assertEqual(entries.count(), 1)
        # A new number is always written down, and so is the first edit after reopening.
        self.save(item.area, ENTRY | {"tp": "TP/9/2026"}, version + 1, item.key)
        last = HistoryEntry.objects.first()
        self.assertEqual(last.action, "Changed in the sheet")
        self.assertIn(f"before: {ENTRY['tp']}", last.detail)
        self.assertIn("TP/9/2026", last.detail)
        self.sign_in("officer")
        self.save(item.area, ENTRY, version + 2, item.key)
        self.status(item)
        self.status(item, reason="x")
        item.refresh_from_db()
        self.save(item.area, ENTRY | {"nature": "Gift"}, item.version, item.key)
        self.assertEqual(HistoryEntry.objects.first().action, "Changed in the sheet")

    def test_history_names_a_colleague_and_an_entry_brought_back(self):
        item = self.add()
        self.sign_in("officer")  # a moment later
        self.save(item.area, ENTRY | {"nature": "Gift"}, 1, item.key)
        self.save(item.area, None, 2, item.key)
        self.save(item.area, ENTRY, 3, item.key)  # "Keep mine"
        self.save(item.area, None, 4, item.key)
        self.save(item.area, ENTRY | {"tp": "TP/9"}, 5, item.key)
        lines = HistoryEntry.objects.exclude(action="Signed in").order_by("pk")
        name = f"Saved entry: {ENTRY['tp']}"
        self.assertEqual(
            list(lines.values_list("action", "detail"))[1:],
            [
                ("Changed in the sheet", name),
                ("Deleted in the sheet", name),
                ("Brought back in the sheet", name),
                ("Deleted in the sheet", name),
                (
                    "Brought back in the sheet",
                    f"Saved entry: TP/9, before: {ENTRY['tp']}",
                ),
            ],
        )

    def test_a_wrong_page_cannot_change_an_entry(self):
        item = self.add()
        answer = self.save(sheetstore.TOKEN, {"tp": "TP/5"}, 1, item.key)
        self.assertEqual(answer.status_code, 400)
        # A version that the server never gave out, also with the right earlier text.
        body = {"area": item.area, "key": str(item.key), "version": 9}
        body |= {"data": ENTRY | {"nature": "Gift"}, "prev": [ENTRY]}
        answer = self.client.post(
            reverse("sheet_store"), json.dumps(body), content_type="application/json"
        )
        self.assertEqual(answer.status_code, 409)
        item.refresh_from_db()
        self.assertEqual((item.version, item.data), (1, ENTRY))

    def test_a_key_that_can_be_worked_out_is_refused(self):
        # A colleague's unfinished form would otherwise be blocked by an entry of a list.
        officer = User.objects.get(username="officer")
        key = sheetstore.single_key(officer, "sheetSave.lease")
        self.sign_in("staff")
        self.assertEqual(self.save(sheetstore.ENTRY, ENTRY, key=key).status_code, 400)
        self.assertFalse(SheetItem.objects.exists())

    def test_a_page_from_before_a_restore_cannot_save(self):
        item, old = self.add(), DataMark.current()
        self.assertEqual(self.start("staff")["mark"], old)
        DataMark.renew()
        answer = self.save(item.area, None, 1, item.key, **{"X-Sheet-Mark": old})
        self.assertEqual(answer.status_code, 412)
        self.assertIn("restored from a backup", answer.json()["error"])
        item.refresh_from_db()
        self.assertFalse(item.deleted)
        # An open page asks this address for it, which needs no login.
        answer = Client().get("/health/")
        self.assertEqual(answer["X-Sheet-Mark"], DataMark.current())
        self.assertFalse(answer.cookies)

    def test_two_people_cannot_add_the_same_number(self):
        for area, data in [
            (sheetstore.INSPECTION, CHECK),
            (sheetstore.TOKEN, {"tp": "TP/2/2026"}),
        ]:
            item = self.add(area, data)
            self.sign_in("officer")
            answer = self.save(area, data | {"x": "1"}, key=uuid.uuid4())
            self.assertEqual(answer.status_code, 409)
            self.assertEqual(answer.json()["key"], str(item.key))

    def test_a_save_that_overtakes_the_answer_to_the_last_one(self):
        item = self.add()  # its answer, version 1, has not reached the page yet
        body = {"area": item.area, "key": str(item.key), "version": 0}
        new = ENTRY | {"nature": "Gift"}

        def send(prev):
            return self.client.post(
                reverse("sheet_store"),
                json.dumps(body | {"data": new, "prev": prev}),
                content_type="application/json",
            ).status_code

        for wrong in [None, [None], [new], ["x"], "x"]:
            self.assertEqual(send(wrong), 409)
        self.sign_in("officer")
        self.assertEqual(send([ENTRY]), 409)
        self.sign_in("staff")
        self.assertEqual(send([ENTRY]), 200)

    def test_restoring_a_backup_adds_no_copy(self):
        item = self.add()
        body = {"area": item.area, "version": 0, "data": ENTRY, "restored": True}
        body["key"] = str(uuid.uuid4())
        answer = self.client.post(
            reverse("sheet_store"), json.dumps(body), content_type="application/json"
        )
        self.assertEqual(answer.json(), {"version": 1, "key": str(item.key), "data": ENTRY})
        self.assertEqual(SheetItem.objects.count(), 1)

    def test_restoring_a_backup_brings_back_the_deleted_entry_itself(self):
        item = self.add()
        where = {"area": item.area, "key": str(item.key)}

        def send(body):
            return self.client.post(
                reverse("sheet_store"), json.dumps(body), content_type="application/json"
            )

        gone = where | {"version": 1, "data": None}
        self.assertEqual(send(gone).json(), {"version": 2})
        new = {"area": item.area, "version": 0, "data": ENTRY, "restored": True}
        answer = send(new | {"key": str(uuid.uuid4())})
        self.assertEqual(answer.json(), {"version": 3, "key": str(item.key), "data": ENTRY})
        item.refresh_from_db()
        self.assertFalse(item.deleted)
        self.assertEqual(SheetItem.objects.count(), 1)
        last = HistoryEntry.objects.order_by("-pk").first()
        self.assertEqual(last.action, "Restored from a backup")
        # A page that still shows the entry from before is asked, not told that it is gone.
        self.assertEqual(send(gone).status_code, 409)
        # A changed copy in the backup is an entry of its own.
        self.assertEqual(send(gone | {"version": 3}).status_code, 200)
        send(new | {"key": str(uuid.uuid4()), "data": ENTRY | {"nature": "Other"}})
        self.assertEqual(SheetItem.objects.count(), 2)

    def test_bad_requests_are_refused(self):
        self.sign_in("staff")
        key = uuid.uuid4()
        bad = [
            ("nothing", ENTRY),
            (sheetstore.ENTRY, "text"),
            (sheetstore.ENTRY, {}),
            (sheetstore.ENTRY, ENTRY | {"docs": [None]}),
            (sheetstore.INSPECTION, CHECK | {"date": 5}),
            (sheetstore.INSPECTION, CHECK | {"rows": ["x"]}),
            (sheetstore.ENTRY, ["x"]),
            (sheetstore.ENTRY, {"tp": "a", "x": float("nan")}),
            (sheetstore.ENTRY, {"tp": "x" * sheetstore.MAX_SIZE}),
            (sheetstore.INSPECTION, {"docFull": "1"}),
            (sheetstore.INSPECTION, {"docFull": " ", "rows": []}),
            (sheetstore.RECORD, HEIR | {"tab": "calc"}),
            (sheetstore.RECORD, HEIR | {"title": " "}),
            (sheetstore.RECORD, HEIR | {"text": "{"}),
            (sheetstore.RECORD, HEIR | {"text": "[]"}),
            (sheetstore.RECORD, HEIR | {"more": 1}),
            ("sheetSave.lease", "x"),  # not this person's key
        ]
        for area, data in bad:
            with self.subTest(area=area, data=str(data)[:40]):
                answer = self.save(area, data, key=key)
                self.assertEqual(answer.status_code, 400)
        deep = '{"area":"%s","key":"%s","version":0,"data":{"a":%s}}'
        nested = "[" * 5000 + "]" * 5000
        for body in ["", "[]", "{}", deep % (sheetstore.INSPECTION, key, nested)]:
            answer = self.client.post(
                reverse("sheet_store"), body, content_type="application/json"
            )
            self.assertEqual(answer.status_code, 400)
        self.assertFalse(SheetItem.objects.exists())

    def test_characters_the_database_refuses_are_left_out(self):
        me = User.objects.get(username="staff")
        lease = sheetstore.single_key(me, "sheetSave.lease")
        self.sign_in("staff")
        for half in ["a\ud83d", "a\0"]:
            chart = {"v": 1, "d": {"f": {"heirPurchaserName": half}}}
            for area, sent, key, kept in [
                (sheetstore.ENTRY, ENTRY | {half: [half], "tp": half}, None)
                + (ENTRY | {"a": ["a"], "tp": "a"},),
                ("sheetSave.lease", half, lease, "a"),
                (sheetstore.RECORD, HEIR | {"title": ascii(half)}, None)
                + ({"v": 1, "d": {"f": {"heirPurchaserName": "a"}}},),
            ]:
                with self.subTest(area=area, half=ascii(half)):
                    if area == sheetstore.RECORD:
                        sent["text"] = json.dumps(chart)
                    key = key or uuid.uuid4()
                    self.assertEqual(self.save(area, sent, key=key).status_code, 200)
                    # The same again is a repeated save, not a change.
                    self.assertEqual(self.save(area, sent, 1, key).json(), {"version": 1})
                    item = SheetItem.objects.get(key=key)
                    if area == sheetstore.RECORD:
                        self.assertEqual(json.loads(item.data["text"]), kept)
                        url = reverse("record_heirs", args=[item.pk])
                        self.assertEqual(self.client.get(url).status_code, 200)
                    else:
                        self.assertEqual(item.data, kept)

    def test_large_tamil_text_is_refused_in_words(self):
        # A million of these letters are three million bytes, which Django itself refuses.
        self.sign_in("staff")
        for size in [900_000, sheetstore.MAX_SIZE + 1]:
            body = {"area": sheetstore.ENTRY, "key": str(uuid.uuid4()), "version": 0}
            body["data"] = ENTRY | {"remark": "அ" * size}
            answer = self.client.post(
                reverse("sheet_store"),
                json.dumps(body, ensure_ascii=False).encode(),
                content_type="application/json",
            )
            self.assertEqual(answer.status_code, 400)
            self.assertEqual(answer.json()["error"], "This is too large to save. Shorten it.")

    def test_page_code_in_an_entry_cannot_run(self):
        self.add(data=ENTRY | {"tp": "</script><script>alert(1)</script>"})
        page = self.client.get(reverse("sheet_file")).content.decode()
        self.assertNotIn("<script>alert", page)
        item = self.add(
            sheetstore.INSPECTION, {"docFull": '<img src="x">', "rows": [{"<b>": "<"}]}
        )
        self.assertEqual(item.data, {"docFull": "‹img src=”x”›", "rows": [{"‹b›": "‹"}]})
        text = '{"v":1,"d":{"a":"R&D &lt;img&gt;"}}'
        item = self.add(sheetstore.RECORD, HEIR | {"text": text})
        self.assertIn("R&D ＆lt;img＆gt;", item.data["text"])

    def test_a_page_opened_by_another_login_is_refused(self):
        self.sign_in("staff")
        answer = self.save(
            sheetstore.ENTRY, ENTRY, key=uuid.uuid4(), **{"X-Sheet-User": "0"}
        )
        self.assertEqual(answer.status_code, 403)

    def test_records_can_be_filtered_and_opened(self):
        entry, heir = self.add(), self.add(sheetstore.RECORD, HEIR)
        url = reverse("records")
        self.assertContains(self.client.get(url), ENTRY["tp"])
        page = self.client.get(url, {"kind": "heir"})
        self.assertContains(page, "Sample family")
        self.assertNotContains(page, ENTRY["tp"])
        self.assertContains(self.client.get(url, {"q": "zz"}), "Nothing matches")
        start = self.start("viewer", open=heir.pk)
        self.assertEqual(start["open"], {"area": "record", "key": str(heir.key)})
        target = SheetItem.objects.create(
            office=self.a,
            area=sheetstore.TARGET,
            key=uuid.uuid4(),
            data="x",
            updated_by=entry.updated_by,
        )
        for bad in ["x", "²", "9" * 30, "0", target.pk]:
            answer = self.client.get(reverse("sheet"), {"open": bad})
            self.assertEqual(answer.status_code, 404)
        self.assertIsNone(self.start("viewer")["open"])
        self.assertEqual(entry.kind, "Saved entry")

    def test_inspection_figures_are_checked_again(self):
        path = Path(__file__).with_name("inspection_cases.json")
        case = json.loads(path.read_text(encoding="utf-8"))
        while not (isinstance(case, dict) and "docFull" in case):
            case = next(iter(case.values() if isinstance(case, dict) else case))
        item = self.add(sheetstore.INSPECTION, case)
        url = reverse("records")
        self.assertContains(self.client.get(url), "Figures checked")
        item.data["total"] += 1
        item.save()
        self.assertContains(self.client.get(url), "differ from the rules: total")
        item.data = CHECK
        item.save()
        self.assertContains(self.client.get(url), "could not be checked")

    def test_a_lease_with_wrong_dates_is_marked(self):
        order = "The end date is before the start date, so the figures are wrong."
        missing = "The {} date is missing, so the figures do not follow the dates."
        kept = "The figures do not follow the dates."
        year = "The year of the {} date cannot be right. " + kept
        long = "The dates give a term of more than 999 years. " + kept
        none = "The start and end dates are not entered. " + kept
        notes = [order, long, none, "The dates cannot be used. " + kept]
        notes += [x.format(n) for x in (missing, year) for n in ("start", "end")]
        first = "2026-04-01"
        for number, (start, end, note) in enumerate(
            [
                (first, "2025-04-01", order),
                (first, "2027-03-31", ""),
                (first, first, ""),
                (first, "", missing.format("end")),
                (first, None, missing.format("end")),
                ("", first, missing.format("start")),
                ("", "", none),
                (first, "20290-03-31", year.format("end")),
                ("20260-04-01", "20290-03-31", year.format("start")),
                ("1899-12-31", "2027-03-31", year.format("start")),
                ("1900-01-01", "2027-03-31", ""),
                (first, "3026-03-30", ""),
                (first, "3026-03-31", long),
                ("9998-01-01", "9999-12-31", ""),
                ("2028-02-29", "2030-03-31", ""),
                (first, "9999-12-31", long),
                (first, "2027-02-30", "The dates cannot be used. " + kept),
                (first, "x", year.format("end")),
            ]
        ):
            fields = {"inStartDate": start, "inEndDate": end}
            text = json.dumps({"v": 1, "d": {"f": fields}})
            data = {"tab": "lease", "title": f"Lease {number}", "text": text}
            self.add(sheetstore.RECORD, data)
            page = self.client.get(reverse("records"), {"q": f"Lease {number}"})
            with self.subTest(start=start, end=end):
                self.assertContains(page, f"Lease {number}")
                for text in notes:
                    self.assertContains(page, text, count=int(text == note))
        SheetItem.objects.update(data=data | {"text": '{"v":1,"d":{"f":[]}}'})
        self.assertEqual(self.client.get(reverse("records")).status_code, 200)

    def test_a_lease_with_example_figures_is_marked(self):
        dates = {"inStartDate": "2026-04-01", "inEndDate": "2027-03-31"}
        # The values that the sheet starts with, taken from the sheet itself.
        sheet = (settings.BASE_DIR.parent / "src/sheet.html").read_text("utf-8")
        original = sheet.split("var ORIGINAL = {")[1].split("};")[0]
        extent, rent, rate = (
            re.search(rf"\b{name}:([0-9.]+)", original)[1]
            for name in ("leaseExtent", "monthlyRent", "maintRate")
        )
        start = {"inLeaseExtent": extent, "inMonthlyRent": rent, "inMaintRate": rate}
        start |= {"inMaintMode": "extent"}
        every = "Lease Extent, Monthly Rent, Maintenance Rate"
        for number, (changes, left) in enumerate(
            [
                ({}, every),
                ({"inMonthlyRent": "25000"}, "Lease Extent, Maintenance Rate"),
                ({"inMaintMode": "fixed"}, "Monthly Rent"),
                (dict.fromkeys(start, "1"), ""),
                (dict.fromkeys(start, ["x"]), ""),
                ({"inEndDate": ""}, every),
            ]
        ):
            text = json.dumps({"v": 1, "d": {"f": dates | start | changes}})
            data = {"tab": "lease", "title": f"Lease {number}", "text": text}
            self.add(sheetstore.RECORD, data)
            page = self.client.get(reverse("records"), {"q": f"Lease {number}"})
            with self.subTest(changes=changes):
                said = re.findall(r"Still example figures: (.*?)\.", page.content.decode())
                self.assertEqual(said, [left] if left else [])
        self.assertContains(page, "The end date is missing, so the figures do not")

    def test_old_entries_are_left_out_unless_opened(self):
        first = self.add()
        SheetItem.objects.bulk_create(
            SheetItem(
                office=self.a,
                area=sheetstore.ENTRY,
                key=uuid.uuid4(),
                data=ENTRY,
                updated_by=first.updated_by,
            )
            for _ in range(sheetstore.NEWEST)
        )
        keys = [x["key"] for x in self.start("staff")["lists"][sheetstore.ENTRY]]
        self.assertEqual(len(keys), sheetstore.NEWEST)
        self.assertNotIn(str(first.key), keys)
        rows = self.start("staff", open=first.pk)["lists"][sheetstore.ENTRY]
        self.assertIn(str(first.key), [x["key"] for x in rows])

    def test_a_late_text_of_the_same_page_is_kept_out(self):
        """A, then B whose answer got lost, then A again. B may still arrive last."""
        item, new = self.add(), ENTRY | {"nature": "Gift"}
        body = {"area": item.area, "key": str(item.key), "version": 1}

        def send(data, prev):
            text = json.dumps(body | {"data": data, "prev": prev})
            return self.client.post(
                reverse("sheet_store"), text, content_type="application/json"
            )

        self.assertEqual(send(ENTRY, [new]).json(), {"version": 2})
        self.assertEqual(send(new, []).status_code, 409)
        item.refresh_from_db()
        self.assertEqual(item.data, ENTRY)
        self.sign_in("officer")
        self.status(item)
        self.sign_in("staff")
        body["version"] = 2  # nothing changes in an approved one
        self.assertEqual(send(ENTRY, [new]).json(), {"version": 3})

    def test_approving_and_reopening_is_no_clash(self):
        item = self.add()
        self.sign_in("officer")
        self.status(item)
        self.sign_in("staff")
        new = ENTRY | {"nature": "Gift"}
        self.assertEqual(self.save(item.area, new, 1, item.key).status_code, 423)
        self.sign_in("officer")
        self.status(item, reason="Typing error")
        self.sign_in("staff")
        self.assertEqual(self.save(item.area, new, 1, item.key).status_code, 200)
        self.assertEqual(self.save(item.area, ENTRY, 1, item.key).status_code, 409)

    def test_the_own_other_window_is_named(self):
        item = self.add()
        self.save(item.area, ENTRY | {"nature": "Gift"}, 1, item.key)
        answer = self.save(item.area, ENTRY | {"nature": "Sale"}, 1, item.key).json()
        self.assertEqual(answer["who"], "You, in another window,")

    def test_a_number_is_in_the_list_only_once(self):
        first, second = {"tp": "TP/2/2026"}, {"tp": "TP/3/2026"}
        kept = self.add(sheetstore.TOKEN, first)
        other = self.add(sheetstore.TOKEN, second)
        # Another token gets a number that is taken.
        answer = self.save(other.area, first, 1, other.key)
        self.assertEqual(answer.status_code, 400)
        self.assertIn("in the list already", answer.json()["error"])
        # A deleted one comes back, but its number was used again.
        self.save(other.area, None, 1, other.key)
        again = self.add(sheetstore.TOKEN, second)
        answer = self.save(other.area, second, 2, other.key)
        self.assertEqual(answer.status_code, 409)
        self.assertEqual(answer.json()["key"], str(again.key))
        # An approved one is not added a second time.
        self.sign_in("officer")
        self.status(kept)
        self.sign_in("staff")
        answer = self.save(kept.area, first, key=uuid.uuid4())
        self.assertEqual(answer.status_code, 423)

    def test_one_name_for_two_tabs_asks_first(self):
        self.add(sheetstore.RECORD, HEIR)
        new = HEIR | {"text": json.dumps({"v": 1, "d": {"other": 1}})}
        answer = self.save(sheetstore.RECORD, new, key=uuid.uuid4())
        self.assertEqual(answer.status_code, 409)
        self.assertIn("key", answer.json())


@skipUnlessDBFeature("has_select_for_update")  # SQLite allows one writer at a time
class SameMomentTests(TransactionTestCase):
    def test_approving_while_a_colleague_saves(self):
        office = Office.objects.create(name="Office A")
        people = {
            role: User.objects.create(
                username=role, office=office, role=role, must_change_password=False
            )
            for role in ["staff", "officer"]
        }
        for round_ in range(15):
            item = SheetItem.objects.create(
                office=office,
                area=sheetstore.ENTRY,
                key=uuid.uuid4(),
                title=ENTRY["tp"],
                data=ENTRY,
                updated_by=people["staff"],
            )
            save = {
                "area": item.area,
                "key": str(item.key),
                "version": 1,
                "data": ENTRY | {"nature": "Gift"},
            }
            calls = {
                "staff": (reverse("sheet_store"), json.dumps(save), "application/json"),
                "officer": (reverse("record_status", args=[item.pk]), "version=1")
                + ("application/x-www-form-urlencoded",),
            }
            codes, start = {}, Barrier(2)

            def run(role, calls=calls, codes=codes, start=start):
                client = PageClient()
                client.force_login(
                    people[role], "django.contrib.auth.backends.ModelBackend"
                )
                url, body, kind = calls[role]
                start.wait()
                codes[role] = client.post(url, body, content_type=kind).status_code
                connection.close()

            threads = [Thread(target=run, args=[role]) for role in calls]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            item.refresh_from_db()
            with self.subTest(round=round_, codes=codes):
                self.assertEqual(codes["officer"], 302)
                approved = item.status == item.APPROVED
                self.assertEqual(codes["staff"], 423 if approved else 200)
                self.assertEqual(item.data == ENTRY, approved)
