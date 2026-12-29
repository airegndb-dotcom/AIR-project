# Office server

The whole sheet as a multi-user web application for registrar offices.
Staff sign in with logins that an administrator creates in the admin portal.

## What it does

| Login | Can do |
|---|---|
| Administrator | Creates offices and logins, resets passwords, closes offices. Cannot open calculations |
| Officer | Everything staff can do; also approves and reopens, and sees the office history |
| Staff | Uses every tab of the sheet, and creates and edits draft calculations |
| Viewer | Reads everything and downloads reports. Nothing they type is saved |

- Each office sees only its own records.
- An approved calculation or record is locked. An officer can reopen it with a reason.
- The history shows who did what, and is only ever added to by the application.
- A saved calculation keeps its figures even if the rates change later.

## Try it on one computer

On Windows, download `OfficeServer.bat` and double-click it. That one file
downloads the program and Python into `%LOCALAPPDATA%\AirOfficeServer`, or uses
the folder it is in when `manage.py` is beside it. By hand, on any computer:

You need Python 3.12 or newer. On Windows type `py` instead of `python3`, and
`.venv\Scripts\python` instead of `.venv/bin/python`.

```bash
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Development mode has no HTTPS. Use it only with sample data on your own computer:

```bash
export APP_DEV=1            # Windows Command Prompt: set APP_DEV=1
.venv/bin/python manage.py migrate
.venv/bin/python manage.py create_admin admin
.venv/bin/python manage.py runserver
```

Open <http://localhost:8000> and sign in with the temporary password it printed.

For demo logins instead, run `manage.py create_demo`. It creates `admin`, `officer`,
`staff` and `viewer`, each with the password `demo-` plus the username. It refuses
to run outside development mode. `OfficeServer.bat` does this for you.

Running `create_admin admin` again resets a forgotten administrator password.

## The full sheet

Office logins also get a **Full sheet** page, which shows the original one-file
sheet. It opens first after signing in. **Overview** in the menu shows what is open.
`create_demo` adds the sample version. For a real office, save its own version as
`server/private/sheet.html`. That folder is ignored by Git, because the office version
can hold real records.

### What is saved, and who sees it

Nothing is kept in the browser. Everything is saved to the database while typing:

| Part of the sheet | Who sees it |
|---|---|
| Work list, saved entries, tokens, building inspections, target figures | The office |
| Unfinished forms: lease, legal heirs, new entry, inspection, calculator | Only that person |
| A lease, heir chart or target report kept with **Save to office** | The office |

The **Records** page lists what the office has saved. Officers can approve a record
there, which locks it, and reopen it with a reason. If two people change the same
thing, the second is asked which version to keep.

**Restore backup** adds what is missing from the shared lists and never removes or
replaces anything in them, and **Undo** does not take the added entries away. Target
figures are only filled in when the office has none. A backup from the offline sheet can be brought in this way.
Pages from before this version kept entries in the browser; those are not moved.

`static/sheet-store.js` stands in for the browser's storage, so `src/` did not have to
change. `offices/sheetstore.py` has the rules. The newest 500 entries of each list open
with the sheet; older ones open from Records.

### Reading documents

Officers and staff also see an **Upload file** column in Present less Document →
Work List. It reads a PDF, photo, scan, Word or text file (15 MB, 30 pages) and
fills in the empty fields of that row. A field that already has a different value
is never changed without asking, and neither is a row with another TP No.

The reading happens on this server with `pypdfium2` and `rapidocr`. No outside
service sees the file and it is not kept. The rules are in `offices/reader.py`.
Scans are read in English and Tamil, and every value should be checked by a person.
PDF pages with Tamil text are read as pictures, because PDFs often store Tamil
letters out of order. The Tamil reader is one 8 MB file. `manage.py get_reader`
downloads it once from modelscope.cn; after that no internet is needed. Without it,
scans are read in English only and a note says so. The server log has the reason.

### The saved work list

The first officer or staff member to open the sheet moves its work list rows into
the database for their office. After that, every added, changed or deleted row is
saved automatically and is there after a refresh, for everyone in the office. If
two people change one row, the second is asked which version to keep. Deleted rows
are hidden, not erased.

The list always comes from the server. The sheet's own **Restore backup**, **Undo** and
**Clear this tab** buttons therefore do not change the work list here.

## How the pages are built

There is no build step. `static/app.css` is the whole look, `static/app.js` the small
helpers, and `static/vendor/` holds the fonts and icons with their licences (`NOTICE`).
Nothing is loaded from elsewhere, and the pages have no inline script or style.
A new page extends `base.html` (blocks `title`, `width`, `content`) and uses these parts:

| Part | Use |
|---|---|
| `.bar` | Heading with its buttons. `.title` holds an `h1` and one line of explanation |
| `.card`, `.card.scroll` | White box; with `.scroll` a wide table scrolls inside it |
| `.btn`, `.plain`, `.danger` | Main, ordinary and harmful buttons |
| `.tag` + `draft`, `approved`, `closed` | Status |
| `.msg` + `error`, `warn`, `info` | Message. Django messages get it by themselves |
| `.empty`, `.notice` | Nothing here yet, with the next step; a page with one message |
| `table.list` | On a phone each row becomes a block. Give every `td` a `data-label`, the first `class="lead"` |
| `.num`, `.nowrap`, `tr.total` | Amounts, text kept on one line, ruled-off totals |
| `.grid`, `.split`, `.halves` | Fields side by side; form and result; two equal boxes |
| `_field.html`, `_errors.html` | One field with its help and errors; all errors at the top of a form |
| `_pages.html`, `_status_filter.html` | Page links and the status filter. Both keep the other filters |
| `{% load ui %}` | `{% icon "name" %}`, and `{% navlink "url_name" "icon" "Text" "family_" %}` for the menu |

`data-confirm="Question?"` and `data-confirm-text="What happens"` on a submit button ask
first. `data-copy="#id"` on a button copies that text. A new icon is added to
`vendor/tabler-icons/icons.svg` as a `<symbol>`.

## Settings for a real installation

| Variable | Meaning |
|---|---|
| `APP_SECRET_KEY` | Long random text, kept private. Required |
| `APP_HOSTS` | Address of the site, for example `lease.example.in` |
| `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD`, `APP_DB_HOST`, `APP_DB_PORT` | PostgreSQL database |
| `APP_BEHIND_PROXY=1` | Only when a web server in front handles HTTPS and always sets `X-Forwarded-Proto` itself |

Leave `APP_DEV` unset. Run `migrate` and `collectstatic`, then serve
`config.wsgi:application` with Waitress behind a web server that provides HTTPS.
Pass the real client address through (Waitress `--trusted-proxy`), because the
sign-in lock counts wrong passwords by username and address. Back up the
database daily.

## Tests

```bash
APP_DEV=1 .venv/bin/python manage.py test offices
```

The browser journey uses the whole application with four logins, a running server and a
temporary database. Run it in the main folder:

```bash
npm run test:server
```

`offices/tests/lease_cases.json` holds 300 results taken from the original sheet.
`inspection_cases.json` holds 500 inspections from the page
(`node tests/make-inspection-cases.js`), for `offices/inspection.py`.
After changing a rule in the sheet, run `npm run build` and
`node tests/make-lease-cases.js` in the main folder, then update `offices/lease.py`
until the tests pass, and change `RULES_VERSION`.

## Not done yet

- Checking the heir and target figures again on the server. Those are worked out by the
  sheet in the browser. Lease pages calculate here, and the Records page works out each
  inspection again and warns when the figures differ
- A screen for changing rates (they are in `offices/lease.py`)
- Tamil screens
- An independent security test, which is needed before real data is used
- Payments and subscriptions

A lease here always needs both dates. The sheet can also work without them.
