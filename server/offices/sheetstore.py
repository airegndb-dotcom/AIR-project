"""Everything typed in the full sheet, kept in the database instead of the browser.

The sheet reads and writes the browser's storage. static/sheet-store.js stands in for
that storage and sends each change here. The work list has its own table (worklist.py).

There are three kinds of storage area:
- LISTS are shared by the office. Each entry is one row here.
- SHARED areas are one value for the whole office.
- PERSONAL areas are one value for each person, such as unfinished forms.
"""

import base64
import json
import re
import uuid
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from . import rates
from .models import Office, SheetItem, record

ENTRY, TOKEN = "villivakkamSavedEntries", "todayTokens"
INSPECTION, RECORD = "building-inspection-entries", "record"
TARGET = "sheetSave.target"
LISTS = {
    ENTRY: "Saved entry",
    TOKEN: "Token",
    INSPECTION: "Building inspection",
    RECORD: "Saved tab",
}
SHARED = {TARGET: "Target figures"}
PERSONAL = {
    "sheetSave.lease",
    "sheetSave.heir",
    "sheetSave.entry",
    "sheetSave.calc",
    "sheetSave.inspection",
    "sheetSave.undo",
    "sheetSave.lastBackup",
    "a11yZoom",
}
# The tabs that can be saved under a name, as often as needed.
TABS = {
    "lease": "Lease calculation",
    "heir": "Legal heirs",
    "target": "Target report",
}
MAX_SIZE = 1_000_000
NEWEST = 500  # entries of each list sent with the page; older ones open from Records
QUIET = timedelta(minutes=10)
FRAME = re.compile(r'(<script type="text/plain" id="biB64">)([^<]*)(</script>)')
# The inspection page sits in a frame, which has a storage of its own.
FRAME_STORE = (
    "<script>Object.defineProperty(window,'localStorage',"
    "{value:parent.localStorage,configurable:true})</script>"
)


class Locked(Exception):
    pass


def visible(user):
    """The only way items are read: the person's own, and those of their office."""
    return SheetItem.objects.filter(office_id=user.office_id).filter(
        Q(owner=None) | Q(owner=user)
    )


def single_key(user, area):
    who = f"office {user.office_id}" if area in SHARED else f"user {user.pk}"
    return uuid.uuid5(uuid.NAMESPACE_OID, f"{who} {area}")


def _plain(value):
    """The inspection page prints text as page code, so such characters are swapped."""
    if isinstance(value, str):
        return value.replace("<", "‹").replace(">", "›").replace('"', "”")
    if isinstance(value, list):
        return [_plain(v) for v in value]
    if isinstance(value, dict):
        return {_plain(k): _plain(v) for k, v in value.items()}
    return value


# A text box turns codes such as &lt; into the character, which the sheet then prints.
CODE = re.compile(r"&(?=#|[a-z][a-z0-9]*;|lt|gt|quot|amp)", re.IGNORECASE)


def _rows(data, *names):
    """The sheet stops working if one of these is missing or of another kind."""
    for name in names:
        rows = data.get(name)
        if not isinstance(rows, list) or not all(
            isinstance(r, dict | list) for r in rows
        ):
            raise ValueError("This entry could not be understood.")


def _text(row, name):
    value = row.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("This entry could not be understood.")
    return value.strip()


def _clean(area, data):
    """Returns the checked data and the title shown in lists and in the history."""
    if len(json.dumps(data, ensure_ascii=False)) > MAX_SIZE:
        raise ValueError("This is too large to save.")
    if area not in LISTS:
        if not isinstance(data, str):
            raise ValueError("This entry could not be understood.")
        return CODE.sub("＆", data), SHARED.get(area, "")
    if not isinstance(data, dict):
        raise ValueError("This entry could not be understood.")
    if area == INSPECTION:
        data = _plain(data)
        title = _text(data, "docFull")
        _rows(data, "rows")
        texts = [data.get(n) or "" for n in ("date", "village", "street", "doc", "cls")]
        if not all(isinstance(v, str) for v in texts):
            raise ValueError("This entry could not be understood.")
    elif area == RECORD:
        title = _text(data, "title")
        if data.get("tab") not in TABS or set(data) != {"tab", "title", "text"}:
            raise ValueError("This entry could not be understood.")
        try:
            saved = json.loads(_text(data, "text"))
        except ValueError:
            raise ValueError("This entry could not be understood.") from None
        if not isinstance(saved, dict) or not isinstance(saved.get("d"), dict):
            raise ValueError("This entry could not be understood.")
        data = data | {"text": CODE.sub("＆", data["text"])}
    else:
        if area == ENTRY:
            more = [k for k in data if k.startswith("parties") and data[k] is not None]
            _rows(data, "docs", "patta", "parties", *more)
        title = str(data.get("tp") or "No number")
    return data, title[:200]


def parse(body):
    try:
        return _parse(body)
    except RecursionError:
        raise ValueError("This entry could not be understood.") from None


def _parse(body):
    try:
        sent = json.loads(body)
        area, key = sent["area"], uuid.UUID(sent["key"])
        version, data = int(sent["version"]), sent["data"]
        if area not in LISTS and area not in SHARED and area not in PERSONAL:
            raise ValueError
        # PostgreSQL cannot keep this character, nor numbers such as NaN.
        if "\\u0000" in json.dumps(data, allow_nan=False):
            raise ValueError
        # A person's own areas have keys that can be worked out (version 5), so no
        # colleague may take one for an entry in a list.
        if area in LISTS and key.version != 4:
            raise ValueError
        more = {"restored": sent.get("restored") is True, "prev": sent.get("prev")}
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
        raise ValueError("This entry could not be understood.") from None
    if data is None:
        return {"area": area, "key": key, "version": version} | more
    data, title = _clean(area, data)
    return (
        {"area": area, "key": key, "version": version}
        | more
        | {
            "data": data,
            "title": title,
        }
    )


def _log(user, item, action):
    if item.owner_id is None:
        record(user, action, detail=f"{item.kind}: {item.title}")


def _follows(user, item, version, prev):
    """Whether the newer version is one that this same page sent without an answer."""
    if not isinstance(prev, list) or item.updated_by != user or item.version < version:
        return False
    for data in prev[:3]:
        try:
            before = None if data is None else _clean(item.area, data)[0]
        except ValueError:
            continue
        if before == (None if item.deleted else item.data):
            return True
    return False


def save(user, area, key, version, data=None, title="", restored=False, prev=None):
    """Saves an item, or deletes it when data is None. Never overwrites newer work.

    restored: it comes from a backup. prev: see _follows.
    """
    # Writing history needs a share of the office row, which this kind of lock allows.
    # The item is locked too, so an approval at the same moment is never undone.
    Office.objects.select_for_update(no_key=True).get(pk=user.office_id)
    if area not in LISTS and key != single_key(user, area):
        raise ValueError("This entry could not be understood.")
    items = SheetItem.objects.select_for_update().filter(office_id=user.office_id)
    item = items.filter(key=key).first()
    if item is None:
        if data is None:
            return {"version": 0}, 200
        # The page may not show it: a colleague has just added it, or it is an old one.
        numbered = area == INSPECTION or (area == TOKEN and data.get("tp"))
        for same in items.filter(area=area, title=title, deleted=False):
            if restored and (numbered or same.data == data):
                found = {"version": same.version, "key": str(same.key)}
                return found | {"data": same.data}, 200
            if numbered and same.status == SheetItem.DRAFT:
                return _clash(same) | {"key": str(same.key)}, 409
        if area in (INSPECTION, RECORD):
            locked = items.filter(area=area, title=title, status=SheetItem.APPROVED)
            if any(i.data.get("tab") == data.get("tab") for i in locked):
                raise Locked(f"{title} is approved and locked.")
        item = SheetItem.objects.create(
            office_id=user.office_id,
            owner=user if area in PERSONAL else None,
            area=area,
            key=key,
            title=title,
            data=data,
            updated_by=user,
            logged_at=timezone.now(),
        )
        _log(user, item, "Saved in the sheet")
        return {"version": item.version}, 200
    if item.area != area or item.owner_id not in (None, user.pk):
        raise ValueError("This entry could not be understood.")
    if data == (None if item.deleted else item.data):
        return {"version": item.version}, 200  # a repeated save
    if item.status == item.APPROVED:
        raise Locked(f"{item.title} is approved and locked.")
    if version != item.version and not _follows(user, item, version, prev):
        return _clash(item), 409
    # Typing saves often, so the history gets one line for each spell of editing.
    now = timezone.now()
    recent = (
        item.logged_at
        and item.logged_at > now - QUIET
        and item.updated_by == user
        and not item.deleted
        and title == item.title
    )
    if data is None:
        _log(user, item, "Deleted in the sheet")
        item.deleted = True
    else:
        if not recent:
            action = "Changed in the sheet"
            if title != item.title:
                action = f"Changed in the sheet, before: {item.title}"[:60]
            item.title, item.logged_at = title, now
            _log(user, item, action)
        item.data, item.deleted = data, False
    item.version += 1
    item.updated_by = user
    item.save()
    return {"version": item.version}, 200


def _clash(item):
    return {
        "error": "Someone else changed this.",
        "who": item.updated_by.display_name,
        "title": item.title,
        "version": item.version,
        "data": None if item.deleted else item.data,
    }


def snapshot(user, wanted=None):
    """What the page starts with. `wanted` is an item opened from the Records page."""
    items = visible(user)
    lists = {}
    for area in LISTS:
        rows = list(items.filter(area=area, deleted=False).order_by("-id")[:NEWEST])
        if wanted and wanted.area == area and wanted not in rows:
            rows.append(wanted)
        lists[area] = [
            {"key": str(i.key), "version": i.version, "data": i.data}
            for i in reversed(rows)
        ]
    singles = {}
    saved = {i.area: i for i in items.exclude(area__in=LISTS)}
    for area in [*SHARED, *PERSONAL]:
        item = saved.get(area)
        singles[area] = {
            "key": str(single_key(user, area)),
            "version": item.version if item else 0,
            "data": item.data if item and not item.deleted else None,
        }
    return {
        "user": user.pk,
        "edit": user.can_edit,
        "lists": lists,
        "singles": singles,
        "open": {"area": wanted.area, "key": str(wanted.key)} if wanted else None,
    }


def _script_json(value):
    # "<" could otherwise end the script early.
    return json.dumps(value).replace("<", "\\u003c")


def uses_rates(page):
    """Whether this copy of the sheet knows about later rates. Older copies do not."""
    found = FRAME.search(page.decode("utf-8", "replace"))
    return bool(found) and rates.HOOK.encode() in base64.b64decode(found[2])


def fill(page, user, script, wanted=None):
    """Adds the saved data and our storage to the page, before the sheet's scripts."""
    if b'id="saveBackupAddon"' not in page or b"<head>" not in page:
        return page  # an older sheet, which has no saving to stand in for
    data = _script_json(snapshot(user, wanted))
    start = f'<head><script type="application/json" id="srvData">{data}</script>{script}'
    text = page.decode("utf-8").replace("<head>", start, 1)

    more = rates.for_page()
    add = FRAME_STORE
    if more:
        add += f"<script>{rates.HOOK}={_script_json(more)}</script>"

    def frame(match):
        inner = base64.b64decode(match[2]).decode("utf-8")
        inner = inner.replace("<head>", "<head>" + add, 1)
        return match[1] + base64.b64encode(inner.encode()).decode() + match[3]

    return FRAME.sub(frame, text, count=1).encode()
