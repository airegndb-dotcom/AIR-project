# Handover

State of the Lease Calculation Sheet (version 0.6) and the office server, for the
next developer. Read "Start here" near the end first.

## This copy has no real data

This repository is public. These parts of the office version were replaced:

| Part | In this copy |
|---|---|
| Work List (Present less Document) | 3 invented rows |
| Legal Heir starting family | Invented names and dates |
| Target figures and September 2026 archive | Zero |
| Officer name in the inspection report (`SIGNED`) | `Officer Name` |
| Building Inspection password | `change-me` |
| Registration Act text (Acts tab) | Removed: it came from a printed manual |

Never commit the office version, a backup file or a real report.

## Layout

| Path | What it is |
|---|---|
| `original/Original.html` | The owner's first version (0.1), cleaned, for comparison only |
| `docs/samples/` | Sample Word reports and screenshots, with invented data |
| `src/sheet.html` | The main sheet: all tabs, styles and scripts |
| `src/building-inspection.html` | The Building Inspection tab, shown in an iframe |
| `build.py` | Puts both into `dist/Lease_Calculation_Sheet.html` |
| `tests/` | Browser tests (Playwright), run side by side by `tests/run.js` |

Plain JavaScript with no libraries. The main sheet makes no web requests on
load; Google Translate loads on click, and the inspection page loads Google Fonts.

## What was added to the original sheet

- **0.2** Lease Calculation Word report (`#leaseReportAddon`). It also holds the
  small `.docx` writer the other reports use, as `window.__wordReport`.
- **0.3** Lease dates: start and end dates both count, and part-years are used
  when choosing the stamp duty slab (`termBreakdown`, `stampSlab`).
- **0.4** Automatic saving, backup, restore, clear and undo (`#saveBackupAddon`).
- **0.5** Legal Heir Word report (`#heirReportAddon`).
- **0.6** Building Inspection Word report (last script in `building-inspection.html`).

The reports copy what is on screen and calculate nothing themselves.

## Saving

Data stays in the browser's `localStorage`: `todayTokens`,
`villivakkamSavedEntries`, `building-inspection-entries`, and one `sheetSave.*`
key per tab. A tab still at its starting values is not stored or backed up.
Backup files are plain, unencrypted JSON.

When you add an input that should be saved, add it to the matching entry in `S`
inside `#saveBackupAddon`.

## Known issues

1. **Building rates have expired.** They cover 16.08.2025 to 15.08.2026. Later
   dates are accepted, with a warning on screen and in the Word report. The owner
   will supply the new schedule. Plan: choose rates by inspection date and keep the
   old ones for earlier inspections.
2. **Heirs who died after the owner.** The share table assumes a deceased child
   died before the owner. The owner chose to keep a warning in the report and
   leave the rule unchanged. Do not change it without their confirmation.
3. A spouse or parent marked both "Surviving" and deceased still gets a share.
   The report warns about it.
4. **The sheet has no login.** The inspection page skips its password when it is
   opened inside the sheet, so the password never appears there. It only shows if
   the page is opened by itself, and it is readable in the page source. Anyone
   who can open the file can see everything in it. Online use needs a real login
   on a server.
5. Two open windows can overwrite each other. The sheet warns, but the last
   change wins.
6. The "Check" worksheet in Building Inspection is not saved.
7. On the office server, everything in the sheet except the work list still stays in
   the browser (tokens, saved entries, inspections). People who share a computer see
   each other's, even from another office.
8. `OfficeServer.bat` downloads the `feature/office-server` branch. Change `CODE` in
   it to `main` when that branch is merged, or new downloads stop working.

Rules the owner has not confirmed: exactly 30 years and exactly 99 years both use
the 4% slab; parking and maintenance ignore leftover days; a lease starting on
29 February reaches its anniversary on 28 February.

Tested in Chromium only. Not tested in Firefox, Safari or Microsoft Word.

## Office server

The multi-user version has begun in `server/`. See [server/README.md](server/README.md).

## Start here

1. Clone the `feature/office-server` branch. It holds everything.
2. Follow [server/README.md](server/README.md) to run it with the demo logins.
3. Run `manage.py get_reader` once, then the server tests, then `npm test`.
4. Read [docs/WORKFLOW.md](docs/WORKFLOW.md) for how the parts fit together.
5. Review pull request 1 (the sheet), then 3 (the office server). Merge them in
   that order. Pull request 2 (Record Room page) is separate.

Ask the owner privately for the office version of the sheet if you need it.

## Next steps

1. New building rate schedule (waiting for the owner), with a screen where the
   administrator can change rates.
2. Building inspection and legal heirs as server pages, like lease calculation.
3. Target and daily Word reports.
4. An independent security test and real hosting, before any real data is used.
