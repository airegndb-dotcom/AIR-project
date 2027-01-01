"""The work list of the full sheet, kept in the database for each office."""

import json
import re
import uuid
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import Office, WorkItem, record
from .sheetstore import follows, storable, who_changed

NOT_CLEAR = (
    "This row could not be understood. Check what you typed. "
    "If it is right, tell your administrator."
)

# The names are those of the sheet, so that a message can say which box is meant.
FIELDS = {
    "tp": "TP No.",
    "nature": "Nature of document",
    "pr": "PR No.",
    "village": "Village",
    "street": "Street name",
    "street2": "Street name 2 / project",
    "ts": "T.S. No.",
    "sno": "S. No.",
    "extent": "Extent",
    "built": "Built-up area",
    "floor": "Floor / other ref.",
    "ref": "Linked doc ref / apartment name",
    "regno": "Registered no. / draft note",
    "remark": "Schedule / remark",
    "refusal": "Refusal slip no.",
    "statusOv": "Status",
}
START = re.compile(r"\bvar dcRows\s*=\s*(?=\[)")
# The sheet also keeps its rows in the browser and puts them back when it opens. Here the
# server has the right rows, so that copy is dropped first. It could be out of date, or
# belong to another office on a shared computer.
FORGET = ';try{localStorage.removeItem("sheetSave.worklist")}catch(e){}'
MAX_TEXT = 5000
# The sheet prints the status as page code, so nothing else may be stored in it.
STATUSES = {"", "Registered", "Refused", "Present less Document", "Pending", "Returned"}
QUIET = timedelta(minutes=10)


def _clean(row):
    """Only the known fields, so nothing else can get into the page."""
    if not isinstance(row, dict):
        raise ValueError(NOT_CLEAR)
    data = {name: row.get(name) or "" for name in FIELDS}
    files = row.get("files") or []
    if not isinstance(files, list) or len(files) > 100:
        raise ValueError("This row has too many files. Remove one first.")
    if not all(isinstance(v, str) for v in [*data.values(), *files]):
        raise ValueError(NOT_CLEAR)
    data, files = storable(data), storable(files)
    for name, value in [*data.items(), *(("", name) for name in files)]:
        if len(value) > MAX_TEXT:
            what = f"“{FIELDS[name]}”" if name else "A file name"
            raise ValueError(f"{what} is longer than {MAX_TEXT} characters. Shorten it.")
    if data["statusOv"] not in STATUSES:
        data["statusOv"] = ""
    return data | {"files": files}


# Where the general sheet prints the name of the office it was first made for.
NAMES = [
    ("Sub Registrar Office, Villivakkam", "{}"),
    ("Villivakkam SRO", "{}"),
    ('id="targetSroName" placeholder="Enter SRO name" value="Villivakkam"',)
    + ('id="targetSroName" placeholder="Enter SRO name" value="{}"',),
]


def sheet_path(office):
    """The office's own version of the sheet if it has one, else the general one.

    An own version can hold real rows and figures, so no other office may get it.
    """
    own = settings.SHEET_FILE.with_name(f"office-{office.pk}.html")
    return own if own.is_file() else settings.SHEET_FILE


def _as_text(value):
    """A list copied from a spreadsheet can hold numbers."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value) if type(value) in (int, float) else value


def _import(user, rows):
    """The first time an office opens the sheet, its rows move to the database."""
    # Locking the office stops two people from importing the rows twice.
    office = Office.objects.select_for_update().get(pk=user.office_id)
    if not rows or WorkItem.objects.filter(office=office).exists():
        return
    items = []
    for number, row in enumerate(rows, 1):
        if isinstance(row, dict):
            row = {name: _as_text(value) for name, value in row.items()}
        try:
            data = _clean(row)
        except ValueError as error:
            name = f" ({_number(row)})" if isinstance(row, dict) else ""
            raise ValueError(f"Row {number}{name}: {error}") from None
        items.append(WorkItem(office=office, key=uuid.uuid4(), data=data, updated_by=user))
    WorkItem.objects.bulk_create(items)
    record(user, "Imported work list", detail=f"{len(rows)} rows from the sheet")


def fill(page, user):
    """Puts the office's saved rows into the page. Also returns why it could not, or ""."""
    text = page.decode("utf-8")
    own = sheet_path(user.office) != settings.SHEET_FILE
    if not own:
        # The name also lands inside scripts, so only harmless characters are kept.
        name = re.sub(r"[^\w .,()/-]", " ", user.office.name)
        for old, new in NAMES:
            text = text.replace(old, new.format(name))
    start = START.search(text)
    try:
        rows, end = json.JSONDecoder().raw_decode(text, start.end())
        if not text[end:].lstrip().startswith(";"):
            raise AttributeError
        items = WorkItem.objects.filter(office_id=user.office_id)
        if not own:
            rows = []  # sample rows, which are nobody's work
        elif user.can_edit and not items.exists():
            _import(user, rows)
    except (AttributeError, json.JSONDecodeError):
        # Leave it alone. doc-reader.js only says this if the page has a work list.
        return text.encode(), "This version of the sheet is not known."
    except ValueError as error:
        return text.encode(), str(error)
    if items.exists():
        rows = [
            _clean(i.data) | {"_key": str(i.key), "_version": i.version}
            for i in items.filter(deleted=False)
        ]
    # "<" could otherwise end the script early.
    saved = json.dumps(rows).replace("<", "\\u003c")
    return (text[: start.end()] + saved + FORGET + text[end:]).encode(), ""


def parse(body):
    try:
        sent = json.loads(body)
        key, version = uuid.UUID(sent["key"]), int(sent["version"])
        delete = sent.get("delete") is True
        row, prev = sent.get("row"), sent.get("prev")
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        raise ValueError(NOT_CLEAR) from None
    return key, version, None if delete else _clean(row), prev


def _number(data):
    return str(data.get("tp") or "").strip()[:200] or "No number"


def _log(user, item, action, before=None):
    """before: the number the row had until now, if that was another one."""
    number = _number(item.data)
    record(user, action, detail=f"{number}, before: {before}" if before else number)
    item.logged_at = timezone.now()


def save(user, key, version, data, prev=None):
    """Saves a row, or deletes it when data is None. Never overwrites newer work.

    prev: see sheetstore.follows.
    """
    Office.objects.select_for_update().get(pk=user.office_id)
    item = WorkItem.objects.filter(office_id=user.office_id, key=key).first()
    if item is None:
        if data is None:
            return {"version": 0}, 200
        item = WorkItem.objects.create(
            office_id=user.office_id,
            key=key,
            data=data,
            updated_by=user,
            logged_at=timezone.now(),
        )
        _log(user, item, "Added work list row")
        return {"version": item.version}, 200
    unchanged = data == (None if item.deleted else item.data)
    if unchanged and not prev:
        return {"version": item.version}, 200  # a repeated save
    if (
        not unchanged
        and version != item.version
        and not follows(user, item, version, prev, _clean)
    ):
        return {
            "error": "Someone else changed this row.",
            "who": who_changed(user, item),
            "version": item.version,
            "row": None if item.deleted else item.data,
        }, 409
    # Typing saves often, so the history gets one line for each spell of editing. A new
    # number is always written down, because the first one saved is often half typed.
    recent = (
        item.logged_at
        and item.logged_at > timezone.now() - QUIET
        and item.updated_by == user
    )
    if unchanged:
        pass  # only a new version, which keeps out an earlier text that is still on its way
    elif data is None:
        _log(user, item, "Deleted work list row")
        item.deleted = True
    else:
        before = _number(item.data)
        action = "Brought back work list row" if item.deleted else "Changed work list row"
        renumbered = _number(data) != before
        log = item.deleted or renumbered or not recent
        item.data, item.deleted = data, False
        if log:
            _log(user, item, action, before if renumbered else None)
    item.version += 1
    item.updated_by = user
    item.save()
    return {"version": item.version}, 200
