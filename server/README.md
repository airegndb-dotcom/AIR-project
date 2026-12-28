# Office server (first version)

The lease calculation as a multi-user web application for registrar offices.
Staff sign in with logins that an administrator creates in the admin portal.

## What it does

| Login | Can do |
|---|---|
| Administrator | Creates offices and logins, resets passwords, closes offices. Cannot open calculations |
| Officer | Creates, edits, approves and reopens calculations; sees the office history |
| Staff | Creates and edits draft calculations |
| Viewer | Reads calculations and downloads reports |

- Each office sees only its own records.
- An approved calculation is locked. An officer can reopen it with a reason.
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
sheet. It opens first after signing in. Save it as `server/private/sheet.html`.
That folder is ignored by Git, because the office version can hold real records.

Apart from the work list, what people type stays in their own browser.
It is shared by everyone who uses that browser, whichever login they use.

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
are hidden, not erased. The rest of the sheet is not saved on the server.

The list always comes from the server. The sheet's own **Restore backup**, **Undo** and
**Clear this tab** buttons therefore do not change the work list here.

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

`offices/tests/lease_cases.json` holds 300 results taken from the original sheet.
After changing a rule in the sheet, run `npm run build` and
`node tests/make-lease-cases.js` in the main folder, then update `offices/lease.py`
until the tests pass, and change `RULES_VERSION`.

## Not done yet

- Building inspection, legal heirs and targets as server pages
- A screen for changing rates (they are in `offices/lease.py`)
- Tamil screens
- An independent security test, which is needed before real data is used
- Payments and subscriptions

A lease here always needs both dates. The sheet can also work without them.
