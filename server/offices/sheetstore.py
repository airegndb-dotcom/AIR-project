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
from .models import DataMark, Office, SheetItem, record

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
    "sheetSave.check",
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


# A script can fail to arrive when the connection is bad. The rest of the page then still looks
# right, so this small part, which comes with the page itself, says that it is not. Without
# sheet-store.js nothing may be stored in the browser either, which others may use.
LOAD_CHECK = """<script>
if (!window.__sheetStore) Object.defineProperty(window, 'localStorage', { configurable: true, value: {
  getItem: () => null, removeItem() {}, setItem() { throw new Error('sheet-store.js is missing'); },
} });
document.addEventListener('DOMContentLoaded', () => {
  const store = window.__sheetStore, edit = EDIT;
  if (store && (!edit || window.__workListScript)) return;
  const what = store ? 'Nothing in the Work List' : 'Nothing';
  window.__sheetIncomplete = `The sheet did not load completely. ${what} is saved. Open the sheet again.`;
  addEventListener('beforeunload', event => event.preventDefault());
  if (store) return window.__showSaving();
  const bar = document.getElementById('svBar'), line = document.createElement('p');
  line.id = 'srvState';
  line.style.color = 'var(--red)';
  line.textContent = window.__sheetIncomplete;
  bar.before(line);
  bar.style.display = 'none';
});
</script>"""
UNSTORABLE = re.compile(r"[\x00\ud800-\udfff]")  # PostgreSQL refuses these
TOO_LARGE = "This is too large to save."


class Locked(Exception):
    pass


def storable(value):
    """Leaves out half characters, which stay when an emoji is cut in two, and the like."""
    if isinstance(value, str):
        return UNSTORABLE.sub("", value)
    if isinstance(value, list):
        return [storable(v) for v in value]
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    return value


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
        if not isinstance(rows, list) or not all(isinstance(r, dict | list) for r in rows):
            raise ValueError("This entry could not be understood.")


def _text(row, name):
    value = row.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("This entry could not be understood.")
    return value.strip()


def _clean(area, data):
    """Returns the checked data and the title shown in lists and in the history."""
    data = storable(data)
    if len(json.dumps(data, ensure_ascii=False)) > MAX_SIZE:
        raise ValueError(TOO_LARGE)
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
        # The tab is JSON inside a text, which can hide such characters once more.
        if storable(saved) != saved:
            data["text"] = json.dumps(storable(saved), ensure_ascii=False)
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
        json.dumps(data, allow_nan=False)  # PostgreSQL cannot keep numbers such as NaN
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
    return {"area": area, "key": key, "version": version} | more | {
        "data": data,
        "title": title,
    }


def _log(user, item, action, before=""):
    """before: the number or name the item had until now, if that was another one."""
    if item.owner_id is None:
        detail = f"{item.kind}: {item.title}" + (f", before: {before}" if before else "")
        record(user, action, detail=detail)


def follows(user, item, version, prev, clean):
    """Whether the newer version is one that this same page sent without an answer."""
    if not isinstance(prev, list) or item.updated_by != user or item.version < version:
        return False
    for data in prev[:3]:
        try:
            before = None if data is None else clean(data)
        except (ValueError, RecursionError):
            continue
        if before == (None if item.deleted else item.data):
            return True
    return False


def save(user, area, key, version, data=None, title="", restored=False, prev=None):
    """Saves an item, or deletes it when data is None. Never overwrites newer work.

    restored: it comes from a backup. prev: see follows.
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
        same = _same_name(items, area, title, data)
        if restored:
            for other in items.filter(area=area, title=title, deleted=False):
                if other.data == data or other in same:
                    found = {"version": other.version, "key": str(other.key)}
                    return found | {"data": other.data}, 200
        if same and not (restored and same[0].status == SheetItem.DRAFT):
            return _taken(user, same[0])
        if restored:
            # The deleted entry itself comes back. With a second copy, a colleague whose page
            # still shows the first one would delete that, and wonder why the entry is still there.
            for gone in items.filter(area=area, title=title, deleted=True).order_by("-pk"):
                if gone.data == data:
                    return _bring_back(user, gone), 200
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
    unchanged = data == (None if item.deleted else item.data)
    # An earlier text of the page may still be on its way. A new version keeps that one out.
    if unchanged and (not prev or item.status == item.APPROVED):
        return {"version": item.version}, 200  # a repeated save
    if item.status == item.APPROVED:
        raise Locked(f"{item.title} is approved and locked.")
    # Approving and reopening give a new version, but leave the content as the page has it.
    current = item.content_version <= version <= item.version

    def clean(data):
        return _clean(area, data)[0]

    if not unchanged and not current and not follows(user, item, version, prev, clean):
        return _clash(user, item), 409
    if data is not None and (item.deleted or title != item.title):
        same = _same_name(items.exclude(pk=item.pk), area, title, data)
        if same and item.deleted:
            return _taken(user, same[0])
        if same:
            raise ValueError(f"{title} is in the list already. Use another number.")
    # Typing saves often, so the history gets one line for each spell of editing.
    now = timezone.now()
    recent = (
        item.logged_at
        and item.logged_at > now - QUIET
        and item.updated_by == user
        and not item.deleted
        and title == item.title
    )
    if unchanged:
        pass
    elif data is None:
        _log(user, item, "Deleted in the sheet")
        item.deleted = True
    else:
        if not recent:
            back = "Brought back in the sheet"
            action = back if item.deleted else "Changed in the sheet"
            before = item.title if title != item.title else ""
            item.title, item.logged_at = title, now
            _log(user, item, action, before)
        item.data, item.deleted = data, False
    item.version += 1
    item.content_version = item.version
    item.updated_by = user
    item.save()
    return {"version": item.version}, 200


def _bring_back(user, item):
    item.deleted = False
    item.version += 1
    item.content_version = item.version
    item.updated_by, item.logged_at = user, timezone.now()
    item.save()
    _log(user, item, "Restored from a backup")
    return {"version": item.version, "key": str(item.key), "data": item.data}


def _same_name(items, area, title, data):
    """Other items with this number or name. The page may not show them yet."""
    if area not in (INSPECTION, RECORD) and not (area == TOKEN and data.get("tp")):
        return []
    found = items.filter(area=area, title=title, deleted=False).order_by("status")
    return [i for i in found if i.data.get("tab") == data.get("tab")]


def _taken(user, item):
    if item.status == item.APPROVED:
        raise Locked(f"{item.title} is approved and locked.")
    return _clash(user, item) | {"key": str(item.key)}, 409


def who_changed(user, item):
    if item.updated_by == user:
        return "You, in another window,"
    return item.updated_by.display_name


def _clash(user, item):
    return {
        "error": "Someone else changed this.",
        "who": who_changed(user, item),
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
        "name": user.username,
        "mark": DataMark.current(),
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
    start += LOAD_CHECK.replace("EDIT", "true" if user.can_edit else "false")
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
