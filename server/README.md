# Office server

The whole sheet as a multi-user web application for registrar offices.
Staff sign in with logins that an administrator creates in the admin portal.

## What it does

| Login | Can do |
|---|---|
| Administrator | Creates offices and logins, resets passwords, closes offices, enters building rates, and sees the sign-ins, password changes and locks of administrators. Cannot open calculations |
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
`create_demo` adds the sample version. **After a change in `src/`** your demo site keeps the
old sheet until you run `manage.py create_demo --new-sheet`. It replaces both files of the
demo office with a new build. Two kinds of files can stand in `server/private/`, which Git
ignores:

- `sheet.html`: the general sheet, for every office. Build it from this repository. It
  must hold no real data. Its sample rows are not used, and the office's name is put in.
- `office-<number>.html`: one office's own version, which can hold its real records. Only
  that office gets it. The number is in the address of the office's page in the admin
  portal.

**Google Translate** is the only thing here that contacts another company. The **Translate**
button asks each time the page is opened, with **Cancel** chosen. After a yes, a program from
Google runs in the page and can read everything on it, with names and saved records. Nothing
is loaded before that. `APP_NO_TRANSLATE=1` takes the button away and forbids Google's
addresses. An office's own sheet that is older than this question gets no translation.

### What is saved, and who sees it

Nothing is kept in the browser. Everything is saved to the database while typing:

| Part of the sheet | Who sees it |
|---|---|
| Work list, saved entries, tokens, building inspections, target figures | The office |
| Unfinished forms: lease, legal heirs, new entry, inspection, calculator | Only that person |
| A lease, heir chart or target report kept with **Save to office** | The office |

The **Records** page lists what the office has saved. Officers can approve a record
there, which locks it, and reopen it with a reason. **Heirs and shares** under an heir
chart shows the shares worked out on the server, with the points to check. If two
people change the same thing, the second is asked which version to keep.

**Restore backup** adds what is missing from the shared lists, except the
work list, and never removes or replaces anything in them. **Undo** does not take the
added entries away. Target figures are only filled in when the office has none. A backup
from the offline sheet can be brought in this way.
**Clear this tab** and its undo are only about that one form. The undo copy stays until the
server has everything from it, and only then the sheet says that it is back.

If one of the two saving scripts does not arrive, the sheet says that it did not load
completely and what is not saved (`LOAD_CHECK` in `offices/sheetstore.py`).

Pages from before this version kept entries in the browser; those are not moved.

`static/sheet-store.js` stands in for the browser's storage, so `src/` did not have to
change. `offices/sheetstore.py` has the rules. The newest 500 entries of each list open
with the sheet; older ones open from Records.

### Building rates

The first schedule (16.08.2025 to 15.08.2026) is built in. For a new one, an administrator
opens **Building rates → New rates**. It starts as a copy of the latest rates. Set the
period and the order, type each new rate, and check the change in rupees and percent.
A draft is not used until it is published. There is one draft at a time. A discarded
draft stays in the list and can be copied. A period can be two years at most, and the page warns when it is not one year or
leaves days without rates.

Published rates cannot be changed. To correct a mistake, open them and choose **Withdraw**,
with a reason. They stay in the list with who, when and why, and their days become free.
**Correct in a new draft** then starts from a copy of them. The built-in schedule cannot be
withdrawn. Publishing and withdrawing are written to the history of every office.

- The date of inspection decides which rates are used, on the page, in the Word report
  and when Records checks the figures. Published periods cannot overlap.
- A date that no schedule covers uses the one before it, with a warning.
- Saved figures do not change. An inspection saved with other rates than its date has now
  opens with the rates it was saved with. A button changes it to the new ones. Records
  says when an inspection was made with withdrawn rates.
- `server/private/sheet.html` must be built from this version or a later one. The Building
  rates page warns when it is older.

The rules are in `offices/rates.py`. The offline sheet only has the first schedule.

### Reading documents

Officers and staff also see an **Upload file** column in Present less Document →
Work List. It reads a PDF, photo, scan, Word or text file (15 MB, 30 pages, 200,000
letters; a note says when something was left out) and fills in the empty fields of that
row. A field that already has a different value is never changed without asking, and
neither is a row with another TP No. **Upload to new row** adds a row only when something
was found in the file.

The reading happens on this server with `pypdfium2` and `rapidocr`. No outside
service sees the file and it is not kept. The rules are in `offices/details.py`, and
the words they look for in `offices/patterns.py`.
The village, street, survey numbers and extent come from the schedule of property alone,
without its boundaries, because a deed also names the homes of the parties and the
neighbours. If a file has no schedule, only a value that is the only one of its kind is
used, and a note says so. Other values that were found are named in a note.
An extent of which only a part was understood is left empty, and the note shows the text. The invented
deeds in `offices/tests/deeds.py` show what is expected.
Each file is read by a program of its own, one at a time. Other files wait: their page
shows **Waiting for another file to finish…** with a **Cancel** button and sends them again
by itself, and the offices take turns. The reading is stopped after 2 minutes,
and on Linux also when it needs more than 2.5 GB of memory, so one bad file never holds up
the other pages.
Scans are read in English and Tamil, and every value should be checked by a person.
PDF pages with Tamil text are read as pictures, because PDFs often store Tamil
letters out of order. The Tamil reader is one 8 MB file. `manage.py get_reader`
downloads it once from modelscope.cn; nothing else ever tries to. Without it,
scans are read in English only and a note says so. The server log has the reason.

### The saved work list

If the office has its own version of the sheet, the first officer or staff member to open
it moves its work list rows into the database. After that, every added, changed or deleted row is
saved automatically and is there after a refresh, for everyone in the office. If
two people change one row, the second is asked which version to keep. Deleted rows
are hidden, not erased. The line at the top of the sheet says **Saved** only when the
work list is saved too. A row that the server refuses is named, and the others still go.
What could not be saved is tried again every 30 seconds.

If a row of an office's own sheet cannot be moved (more than 5000 characters in one box,
for example), nothing is moved and nothing in the work list is saved. The line at the top
says so, and the Work List tab names the row. Correct it in the office's file and open the
sheet again. Numbers in place of text are fine.

The list always comes from the server. The sheet's own **Restore backup**, **Undo** and
**Clear this tab** buttons therefore do not change the work list here.

### The assistant

**Ask** opens a panel that answers questions about the application, in English and Tamil. The
requirements are in [docs/CHATBOT.md](../docs/CHATBOT.md), and each file of `offices/chat/` is
named in its `__init__.py`. An administrator switches it on for each office.

It answers from `docs/USER_GUIDE.md`, from two chapters of this file that are of use to
an office, from the constants of the calculations, and from the published rates. All of that is also on the page
`/guide/`, which the sources under an answer open. A heading that is renamed must be renamed
in `offices/chat/guides.py` too; a test says so.

Only `provider.py` knows the AI service. `tools.py` has what the assistant can do; today that is
one search. The tests use a stand-in for the service (`offices/tests/ai_service.py`). To try the
panel without a key, start it in `server/` with
`python -m offices.tests.ai_service 8300`, and the application with `APP_CHAT_KEY=x
APP_CHAT_MODEL=x APP_CHAT_PRICE_IN=1 APP_CHAT_PRICE_OUT=1 APP_CHAT_URL=http://127.0.0.1:8300`.

## How the pages are built

There is no build step. `static/app.css` is the whole look, `static/app.js` the small
helpers, and `static/vendor/` holds the fonts and icons with their licences (`NOTICE`).
Nothing is loaded from elsewhere (except Google Translate, see above), and the pages have no inline script or style.
The full sheet has its own look in `src/` (the block `screenLook`, only for screens, so that
printing and Word files stay the same). On the server `static/sheet-look.css` and
`sheet-look.js` add our letters and the short top line; `sheet-store.js` only saves.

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
first. `data-copy="#id"` on a button copies that text, and `data-filter="#table"` on a
search box finds rows in a list that is all on the page. A long form with `data-session` asks
before typed text is lost, and `data-unsaved` on it says that the text shown is not saved.
A new icon is added to `vendor/tabler-icons/icons.svg` as a `<symbol>`.

## Settings for a real installation

| Variable | Meaning |
|---|---|
| `APP_SECRET_KEY` | Long random text, kept private. Required |
| `APP_HOSTS` | Address of the site, for example `lease.example.in` |
| `APP_DB_NAME`, `APP_DB_USER`, `APP_DB_PASSWORD`, `APP_DB_HOST`, `APP_DB_PORT` | PostgreSQL database |
| `APP_SHEETS` | Folder of the sheets, if it is not `server/private/`. The browser journey uses it |
| `APP_NO_TRANSLATE=1` | Takes Google Translate out of the full sheet, see below |
| `APP_CHAT_KEY` (or `APP_CHAT_KEY_FILE`), `APP_CHAT_MODEL`, `APP_CHAT_PRICE_IN`, `APP_CHAT_PRICE_OUT` | The assistant: key, model name and prices for a million tokens, from the provider's list. Without all of them there is none, and `manage.py check` says why |
| `APP_CHAT_PRICE_CACHED`, `APP_CHAT_PRICE_KEPT` | Prices of input from the cache, and kept in it. Without them: the full price, and a quarter more |
| `APP_CHAT_DAY`, `APP_CHAT_MONTH` | Questions for each person each day (40), and money for each office each month (5) |
| `APP_CHAT_EFFORT`, `APP_CHAT_URL` | How much the model thinks (`low` to `max`), if it can be set. Another address of the service: `https://`, or on this computer |
| `APP_BEHIND_PROXY=1` | Only without Waitress `--trusted-proxy`, when a web server in front handles HTTPS and always sets `X-Forwarded-Proto` itself. Not needed with [HOSTING.md](../docs/HOSTING.md) |

Leave `APP_DEV` unset. [docs/HOSTING.md](../docs/HOSTING.md) has every step for a real
server, with the files in `deploy/`: HTTPS, daily backup, restore, updates and monitoring.
It also explains the Waitress command, which needs every one of its options.

| Command or address | What it does |
|---|---|
| `manage.py backup FOLDER --keep 30` | Saves the whole database as one dated file and removes the oldest ones |
| `manage.py restore_check FILE` | Restores a backup into a new temporary database, checks it and removes it |
| `manage.py chat_cleanup` | Deletes chats with the assistant 30 days after they were started. The cleanup timer runs it |
| `manage.py chat_questions` | Asks the real AI service the questions in `offices/tests/chat_questions.json`. Says what it costs, and asks first |
| `manage.py mark_restored` | After a backup was put in place by hand: pages that were open before cannot save. `restore.sh` does it itself |
| `deploy/restore.sh FILE` | Puts a backup in place of the live database, or changes nothing. `deploy/test_restore.sh` tests it |
| `/health/` | Says `ok`, or `fails` when the database does not answer |

In production the server log shows where an error happened and its type, but not its
text, which can quote a record (`config/logs.py`).

The packages are listed in `requirements.in`. `requirements.txt` is made from it, with the
exact version and checksums of every package, also those that others need. To change one,
edit `requirements.in` and run the command in the first line of `requirements.txt` with
[uv](https://docs.astral.sh/uv/); add `--upgrade-package NAME` for a newer version.

## Tests

In `server/`:

```bash
APP_DEV=1 .venv/bin/python manage.py test offices
```

In the Windows Command Prompt: `set APP_DEV=1`, then `.venv\Scripts\python manage.py test offices`.

Without PostgreSQL some tests are skipped; GitHub runs them. To run them here, name a
PostgreSQL login that may create databases:

```bash
APP_DEV=1 APP_DB_NAME=postgres APP_DB_USER=… APP_DB_PASSWORD=… .venv/bin/python manage.py test offices
```

The browser journey uses the whole application with four logins, a running server and a
temporary database. Run it in the main folder:

```bash
npm run test:server
```

It builds the sheet from `src/` into its own temporary folder, so nothing has to be copied
before. It needs `npm install` and `npx playwright install chromium` once.
With the same settings and `JOURNEY_DB=name-of-an-empty-database` it uses PostgreSQL.

`offices/tests/lease_cases.json` holds results taken from the sheet
(`node tests/make-lease-cases.js`), for `offices/lease.py`.
`inspection_cases.json` holds inspections from the page
(`node tests/make-inspection-cases.js`), for `offices/inspection.py`.
`heir_cases.json` holds heir charts and what the page shows for them
(`node tests/make-heir-cases.js`), for `offices/heirs.py`.
After changing a rule in the sheet, run `npm run build` and the script for that rule in the
main folder (`node tests/make-lease-cases.js` for a lease), then update the file in
`offices/` until the tests pass. For a lease rule, also change `RULES_VERSION` in
`offices/lease.py`: it is kept with each calculation and printed in its report.
`npm run test:cases` fails when the built sheet no longer gives the results in these
three files.

## Not done yet

- Checking the target figures again on the server. Those are worked out by the sheet in
  the browser. Lease pages and heir charts calculate here, and the Records page works out
  each inspection again and warns when the figures differ
- A screen for changing the lease rates (they are in `offices/lease.py`)
- Tamil screens. Only the assistant has them
- The assistant: a usage page, looking up records, calculations and filling in forms
  ([docs/CHATBOT.md](../docs/CHATBOT.md), phases 2 to 5)
- An independent security test, which is needed before real data is used
- Payments and subscriptions

A lease here always needs both dates. The sheet can also work without them.
