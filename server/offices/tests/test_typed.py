"""Text that PostgreSQL cannot store, sent to every address.

SQLite stores it, so these tests only say something on PostgreSQL. GitHub runs both.
"""

import json
import uuid
from urllib.parse import quote, urlencode

from django.db import transaction
from django.test import Client
from django.urls import reverse

from offices import rates
from offices.models import SheetItem, User
from offices.sheetstore import ENTRY
from offices.urls import urlpatterns

from .test_access import FORM, PASSWORD, Base

IN_ADDRESS = ["q", "action", "from", "status", "kind", "page", "open", "next"]
IN_FORM = [
    *["next", "filter", "version", "reason", "name", "first_name", "username", "role"],
    *["password", "old_password", "new_password1", "action", "active", "copy"],
    *["reference", "start", "rcc-0-0", "form_key", "opened_by"],
    *["document_ref", "lessor", "property_details", "pay_type"],
]
# Otherwise right, so that the bad part gets as far as the database.
RIGHT = {
    **FORM,
    "version": "1",
    "reason": "Wrong area",
    "name": "Office C",
    "first_name": "New Person",
    "username": "newperson",
    "role": "staff",
    "password": PASSWORD,
    "old_password": PASSWORD,
    "start": "2027-08-16",
    "end": "2028-08-15",
    "checked": "1",
}
# A form says in which letters it is written. In UTF-7 it can hold half an emoji.
SIMPLE = "application/x-www-form-urlencoded"
MIXED = "multipart/form-data; boundary=xx; charset=utf-7"
HALF = "a+2D0-b"


def mixed(fields):
    head = '--xx\r\nContent-Disposition: form-data; name="{}"\r\n\r\n{}\r\n'
    values = [(k, v) for k, v in fields.items() if not isinstance(v, list)]
    values += [(k, v) for k, many in fields.items() if isinstance(many, list) for v in many]
    text = "".join(head.format(k, str(v).replace("+", "+-")) for k, v in values)
    return (text.replace("+-2D0-", "+2D0-") + "--xx--\r\n").encode()


class HostileTextTests(Base):
    def setUp(self):
        case = self.make()
        self.sign_in("officer")
        self.status(case)  # approved, because only reopening asks for a reason
        boss, staff = (User.objects.get(username=n) for n in ("boss", "staff"))
        item = SheetItem.objects.create(
            office=self.a,
            area=ENTRY,
            key=uuid.uuid4(),
            data={"tp": "TP/1"},
            title="TP/1",
            status="approved",
            updated_by=staff,
        )
        draft = rates.new_draft(boss)
        self.keys = {
            "case": case.pk,
            "record": item.pk,
            "admin_office": self.a.pk,
            "admin_user": staff.pk,
            "rate": draft.pk,
        }
        self.sessions = {}
        for name in ["officer", "boss"]:
            client = Client()
            client.post(reverse("login"), {"username": name, "password": PASSWORD})
            self.sessions[name] = client.cookies["sessionid"].value

    def url(self, page):
        if "<" not in str(page.pattern):
            return reverse(page.name)
        return reverse(
            page.name,
            args=[next(pk for k, pk in self.keys.items() if page.name.startswith(k))],
        )

    def check(self, person, method, url, *args, **kwargs):
        """Sends it and takes back what it changed, so that every address starts alike."""
        client = Client(raise_request_exception=False)
        client.cookies["sessionid"] = self.sessions[person]
        with transaction.atomic():
            answer = getattr(client, method)(url, *args, **kwargs)
            transaction.set_rollback(True)
        self.assertLess(answer.status_code, 500, url)
        return answer

    def test_addresses_and_forms(self):
        for page in urlpatterns:
            url = self.url(page)
            admin = page.name.startswith(("admin", "rate"))
            who = "boss" if admin else "officer"
            answer = self.check(who, "get", url)
            self.assertNotEqual(answer.status_code, 403)  # it is signed in
            self.assertNotIn("next=", answer.headers.get("Location", ""))
            for name in IN_ADDRESS:
                with self.subTest(page=page.name, address=name):
                    self.check(who, "get", url, {name: "a\0b"})
                with self.subTest(page=page.name, address=name, half=True):
                    half = f"{url}?{name}={quote(HALF)}"
                    self.check(who, "get", half, CONTENT_TYPE=MIXED)
            for name in IN_FORM:
                with self.subTest(page=page.name, form=name):
                    form = urlencode(RIGHT | {name: "a\0b"}, doseq=True)
                    self.check(who, "post", url, form, content_type=SIMPLE)
                with self.subTest(page=page.name, form=name, half=True):
                    form = mixed(RIGHT | {name: HALF})
                    self.check(who, "post", url, form, content_type=MIXED)

    def test_the_sheet(self):
        """Its rows come as JSON, where such text needs no trick."""
        new = str(uuid.uuid4())
        entry = {"tp": "TP/1", "nature": "x", "docs": [], "patta": [], "parties": []}
        for page, right in [
            ("sheet_store", {"area": ENTRY, "key": new, "version": 0, "data": entry}),
            ("work_list_save", {"key": new, "version": 0, "row": {"tp": "TP/1"}}),
        ]:
            for bad in ["a\0b", "a\ud83db"]:
                wrong = [right | {name: bad} for name in right]
                wrong += [right | {"prev": [{"tp": bad}]}]
                wrong += [right | {"data": entry | {"tp": bad, "docs": [{bad: bad}]}}]
                wrong += [right | {"row": {"tp": bad, "remark": bad, "files": [bad]}}]
                for body in map(json.dumps, wrong):
                    self.post_json(page, body)
            self.post_json(page, "[" * 200_000)
            self.post_json(page, json.dumps(right | {"version": 10**30}))

    def post_json(self, page, body):
        with self.subTest(page=page, body=ascii(body)[:200]):
            json_type = "application/json"
            self.check("officer", "post", reverse(page), body, content_type=json_type)

    def test_cookies_and_long_numbers(self):
        for name in ["sessionid", "csrftoken", "messages"]:
            client = Client(raise_request_exception=False)
            cookie = name + '="' + "a" * 32 + '\\000"'
            for page in ["home", "login"]:
                answer = client.get(reverse(page), HTTP_COOKIE=cookie)
                self.assertLess(answer.status_code, 500, name)
        for page in urlpatterns:
            if "<" in str(page.pattern):
                for number in [2**31, 2**63, 10**30]:
                    url = reverse(page.name, args=[number])
                    for who in self.sessions:
                        self.check(who, "get", url)
                        self.check(who, "post", url, {})
