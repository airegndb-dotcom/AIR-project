# How it works and how to build it

A map of the project for a new developer. [HANDOVER.md](../HANDOVER.md) has the
known issues, and [server/README.md](../server/README.md) has the server settings.

## Two products, one set of rules

| | The sheet | The office server |
|---|---|---|
| For | One person, offline | Several offices, with logins |
| Code | `src/` (plain JavaScript) | `server/` (Python, Django) |
| Data | The browser's `localStorage` | PostgreSQL, or SQLite for a trial |
| Lease rules | `calculate()` in `src/sheet.html` | `server/offices/lease.py` |
| Inspection rules | `src/building-inspection.html` | `server/offices/inspection.py`, `rates.py` |
| Heir rules | The legal heir part of `src/sheet.html` | `server/offices/heirs.py` |

The lease, inspection and heir rules exist twice. Figures taken from the sheet prove that
both give the same answer: `tests/make-lease-cases.js`, `make-inspection-cases.js` and
`make-heir-cases.js` write them to `server/offices/tests/*_cases.json`.
`npm run test:cases` makes them again and fails if they differ from the saved ones.
GitHub runs it for each pull request.

```mermaid
flowchart LR
  A[src/sheet.html] --> C[build.py]
  B[src/building-inspection.html] --> C
  C --> D[dist/Lease_Calculation_Sheet.html]
  D -->|opened as a file| E[One person]
  D -->|saved as server/private/sheet.html| F[Office server]
  F --> G[Offices with logins]
  F <--> H[(Database)]
```

## What happens in the office

```mermaid
flowchart TD
  A[Administrator creates an office and its logins] --> B[Person signs in and sets their own password]
  B --> C[Full sheet: work list, inspection, legal heirs, targets]
  B --> D[Lease calculations]
  C --> E[Upload a document: the server reads it and fills in empty fields]
  E --> F[A person checks the values]
  F --> G[(Everything in the sheet is saved for the office)]
  G --> K{Officer checks the Records page}
  K -->|approves| L[Locked]
  L -->|reopens with a reason| G
  D --> H[Staff save a draft: the server calculates]
  H --> I{Officer checks it}
  I -->|approves| J[Locked. Word report without DRAFT]
  J -->|reopens with a reason| H
```

Lease changes, approvals, work list changes and login changes are written to the
history.

## One request, step by step

1. `config/urls.py` and `offices/urls.py` choose the view.
2. Middleware asks for a login, blocks closed offices and forces the change of a
   temporary password (`offices/middleware.py`).
3. `@member`, `@editor`, `@officer` or `@admin` on the view checks the role.
4. `cases_for(user)` limits calculations to the person's own office. Always read
   them through it.
5. A form checks the input, then `lease.calculate()` works out the figures.
6. The inputs, the result and a version number are saved together. A save based on
   an old version is refused, so nobody overwrites newer work.

## Build and run it

```bash
npm install && npx playwright install chromium
npm run build                    # makes dist/Lease_Calculation_Sheet.html

cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
export APP_DEV=1
.venv/bin/python manage.py migrate
.venv/bin/python manage.py create_demo    # adds the sheet, prints the demo logins
.venv/bin/python manage.py runserver      # http://localhost:8000
```

Optional: `.venv/bin/python manage.py get_reader` once, for Tamil scans. If it fails, scans
are read in English only.

On Windows, use `py` for `python3`, `py build.py` for `npm run build`, `set APP_DEV=1` for
`export APP_DEV=1`, and `.venv\Scripts\python` for `.venv/bin/python`.

## Making a change

1. Branch, then write a test that fails.
2. Change the code until these pass: `npm run build && npm test`, `npm run test:cases`
   (the sheet still gives the results the server is tested with), in `server/`
   `APP_DEV=1 .venv/bin/python manage.py test offices`, and `npm run test:server`.
   The last one stops when `server/private/sheet.html` is an old build, and prints the
   commands that renew it. `create_demo` never replaces a sheet that is there.
3. Open a pull request. GitHub runs the same tests, the server ones with both
   SQLite and PostgreSQL.

| To change | Edit | Remember |
|---|---|---|
| A lease rule or rate | `src/sheet.html`, then `server/offices/lease.py` | Follow "Tests" in `server/README.md`, and change `RULES_VERSION` |
| New building rates | Nothing. An administrator enters them under **Building rates** | The rules for that are in `server/offices/rates.py` |
| The first, built-in rates (normally never) | `src/building-inspection.html`, then `server/offices/inspection.py` | Also the period in `.period` and in the report heading. Run `node tests/make-inspection-cases.js` |
| An heir rule | `src/sheet.html`, then `server/offices/heirs.py` | Run `node tests/make-heir-cases.js` |
| What the sheet saves on the server | `server/offices/sheetstore.py`, `static/sheet-store.js` | Every storage key of the sheet must be listed there |
| What is found in documents | `server/offices/reader.py` | It must never guess |
| Who may do what | The decorators in `server/offices/views.py` | Add a test for each role |
| A database table | `server/offices/models.py` | Run `manage.py makemigrations` |

## What to build next

1. **New building rates.** The current ones ended on 15.08.2026. When the owner has the
   new schedule, an administrator enters it under **Building rates**.
2. **Check target figures** when an officer approves them.
3. **Before real data:** an independent security test, hosting as in
   [HOSTING.md](HOSTING.md), and daily backups that are copied to another place and have
   been restored once as a trial.
