# Handover

State of the Lease Calculation Sheet (version 0.7) and the office server, for the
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
| `docs/samples/` | Sample Word reports and screenshots, with invented data. The two pictures of the office server show an earlier look |
| `src/sheet.html` | The main sheet: all tabs, styles and scripts |
| `src/building-inspection.html` | The Building Inspection tab, shown in an iframe |
| `src/number-box.js` | How typed amounts are read. `build.py` puts it into both pages. The server has the same rule in `server/offices/amounts.py` |
| `build.py` | Puts both into `dist/Lease_Calculation_Sheet.html` |
| `tests/` | Browser tests of the sheet (Playwright), run side by side by `tests/run.js`, and the scripts that take figures from the sheet for the server tests |
| `server/` | The office server (Django). [server/README.md](server/README.md) explains it |
| `server/deploy/` | Files for a real server. [docs/HOSTING.md](docs/HOSTING.md) uses them |
| `server/browser/journey.js` | The whole office server in a browser, with several logins |
| `server/offices/static/vendor/` | Fonts and icons of the office server, with their licences (`NOTICE`) |
| `.claude/` | The agent team and its front-end guides, see below |

The sheet is plain JavaScript with no libraries. It makes no web requests on
load. **Google Translate** loads only after a yes to a question, each time the page is opened,
because Google's program can then read the whole page with its names and saved records. Whether
it stays is the owner's decision; `APP_NO_TRANSLATE=1` switches it off on the server. The
office server uses its own copies of its fonts.

## What was added to the original sheet

- **0.2** Lease Calculation Word report (`#leaseReportAddon`). It also holds the
  small `.docx` writer the other reports use, as `window.__wordReport`.
- **0.3** Lease dates: start and end dates both count, and part-years are used
  when choosing the stamp duty slab (`termBreakdown`, `stampSlab`).
- **0.4** Automatic saving, backup, restore, clear and undo (`#saveBackupAddon`).
- **0.5** Legal Heir Word report (`#heirReportAddon`).
- **0.6** Building Inspection Word report (last script in `building-inspection.html`).
- **0.7** Target and Daily Feed Word reports (`#targetReportAddon`). A name or status in
  a restored backup can no longer act as page code.
- **Since then** Larger letters, names for all fields, use without a mouse and on a phone
  (`#screenLook`, only for the screen), and the inspection page can take other rates from
  the office server (`window.__rateHistory`).

The reports copy what is on screen and calculate nothing themselves.

Corrected on purpose, so different from the original:

- **New Entry:** the table with old survey numbers stayed on screen after **Save entry** and
  **Clear**, and was then saved with the next document. It now follows the other fields. It also
  counts as something to save, and it is in the printed page and the copied text.
- **New Entry:** the stamp duty and fee percentages of the last entry stayed for a nature that
  has no standard rate. A percentage typed by hand was lost when a saved entry was opened.
- **New Entry:** fees marked "Verified" for one document stayed so for the next with the same amounts.
- **New Entry:** opening a saved entry kept the text of the paste box and the chosen party. **Save
  entry** now stops while the paste box holds text that was not added.
- **New Entry:** boundaries alone could not be saved.
- **New Entry:** the heading of another document ("Step 2 for Deed of … [TP/…]") put its number and
  nature on the entry that was there, with the details of that one. It now asks first, like
  **Action** in Today Token.
- **Today Token:** an edited token could be saved with no number, or with one already in the list.
- **Today Token:** a second **Edit**, or a search, dropped what was typed in the row being edited.
  Every row now stays open until Save or Cancel. When the page closes, the typed text is kept.
- **Calculator:** the Sale Deed result stayed on screen after its sum was gone.
- **New Entry:** the authority stood twice in the copied text.
- **Building Inspection, Check:** its "Location of property" also changed the real inspection. It
  now starts with the place of the inspection and is separate after that. **Clear all** in the
  inspection no longer empties the boxes of Check.
- **Lease Calculation:** "Reset to original values" also empties the names for the report.

## Saving

In the offline sheet, data stays in the browser's `localStorage`: `todayTokens`,
`villivakkamSavedEntries`, `building-inspection-entries`, and one `sheetSave.*`
key per tab. A tab still at its starting values is not stored or backed up.
Backup files are plain, unencrypted JSON.

When you add an input that should be saved, add it to the matching entry in `S`
inside `#saveBackupAddon`.

## Known issues

1. **Building rates have expired.** They cover 16.08.2025 to 15.08.2026. Later
   dates are accepted, with a warning on screen and in the Word report. The owner
   will supply the new schedule. On the office server an administrator can enter it
   under **Building rates**; the date of inspection then decides which rates are used.
   Published rates cannot be changed, but they can be withdrawn with a reason and replaced.
   The offline sheet still has the first schedule only.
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
5. In the offline sheet, two open windows can overwrite each other. It warns, but the
   last change wins. On the office server, the second person is asked.
6. The "Check" worksheet in Building Inspection is kept like the other unfinished forms
   (`sheetSave.check`), but it is never a saved entry or a record.
7. On the office server, the sheet's own figures are worked out in the browser. Lease
   pages calculate on the server, and the Records page works out each inspection again
   (`offices/inspection.py`) and shows a warning when it differs. Heir shares
   are worked out from the saved chart (`offices/heirs.py`), on a page that opens from
   Records. Target figures are stored as they arrive.
8. `OfficeServer.bat` downloads the `feature/all-tabs-on-server` branch. Change `CODE` in
   it to `main` when that branch is merged, or new downloads stop working. The same
   branch name is in `README.md` and `docs/HOSTING.md`.

Rules the owner has not confirmed: exactly 30 years and exactly 99 years both use
the 4% slab; parking and maintenance ignore leftover days; a lease starting on
29 February reaches its anniversary on 28 February.

Questions about the inspection rules, which were copied as they are: a share such as
3/2 counts as the full value, a negative share or extent gives a negative value, and
metal sheet class B1 costs Rs. 10 less than class C at all three places.

Questions about the heir rules, which were copied as they are:

- Every law treats a child who died as having died before the owner (see 2 above).
- A child who died without heirs entered is left out, so the others get more.
- When a child's heir has also died, the branch counts all heirs of the last generation,
  even a spouse, parent or sibling who takes nothing in a branch of one generation.
- Hindu: the widow of a son who died counts in his branch when the owner is a man, but
  not when the owner is a woman. A widow, the mother and each child get one equal share.
- Hindu, woman: her parents inherit with only a note that the husband's heirs come first.
- Muslim: grandchildren count only when no son or daughter is alive, and only through
  sons who died. A grandchild who also died still counts, and all sons' children share
  as one group. Brothers and sisters get one share together, without a share for each.
- Living brothers and sisters count, but never the children of those who died.
- The number of wives is used only for a Muslim man, and may be more than four;
  elsewhere there is one widow.
- "2.7" sons counts as 3, but 2.7 brothers as 2, and 1e1 brothers as 1.
- Opening a saved chart again cuts more than 200 heirs of one kind down to 200. The
  server refuses such a chart, and one with more than 500 children, siblings or wives.
- Rupee amounts are rounded one by one, so they may not add up to the property value.

Tested in Chromium only. Not tested in Firefox, Safari or Microsoft Word.

## Office server

The multi-user version is in `server/`. Every tab of the sheet works there with logins. An assistant answers questions about it, when the server has a key for the AI service ([docs/CHATBOT.md](docs/CHATBOT.md)). See [server/README.md](server/README.md).

## The agent team

`.claude/agents/` has a team for Claude Code: `air-lead` plans and hands out work,
`air-builder` builds, and `air-rules-checker`, `air-security` and `air-tester` check it.
`air-reviewer` scores each finished task; only above 9 out of 10 counts as done.
Start it with `claude --agent air-lead`. The command `/audit` scores every part of the project
and repeats fixing until each is above 9 (`.claude/commands/audit.md`).

`.claude/settings.json` names two plugins for Claude Code: ECC (from `pk7007/ecc`, a copy of
`affaan-m/ECC`) and Superpowers (`obra/superpowers`). Claude Code offers them when you open the
project and trust the folder. If it does not, run these in the project folder:

```bash
claude plugin marketplace add pk7007/ecc --scope project
claude plugin marketplace add obra/superpowers --scope project
claude plugin install ecc@ecc --scope project
claude plugin install superpowers@superpowers-dev --scope project
```

Plugins run their own commands on your computer, so look at what an update changes. The copy
gets the updates of ECC only when its owner presses "Sync fork" on GitHub. The application does
not need either plugin.

`.claude/skills/air-frontend/` has the rules for the look and wording of the pages, and five
guides copied from elsewhere (`SOURCES.md`).

## Start here

1. Clone the newest branch, `feature/all-tabs-on-server`. `main` has no program yet, and
   `feature/office-server` is an older state.

   ```bash
   git clone --branch feature/all-tabs-on-server https://github.com/airegndb-dotcom/AIR-project
   cd AIR-project
   ```

2. Follow [server/README.md](server/README.md) to run it with the demo logins.
3. Run the tests. In the main folder, with Node.js:

   ```bash
   npm install
   npx playwright install chromium
   npm run build
   npm test
   ```

   Then run the server tests as in [server/README.md](server/README.md). Some are skipped: the Tamil ones until `manage.py get_reader` has worked once, and a few that need PostgreSQL. GitHub runs them all.
4. Read [docs/WORKFLOW.md](docs/WORKFLOW.md) for how the parts fit together.
5. Review and merge the work. `feature/all-tabs-on-server` already contains the branches of
   pull requests 1, 3 and 4, but not 2. Start with 1:

   | Pull request | What | Goes into |
   |---|---|---|
   | 1 | The sheet | `main` |
   | 3 | The office server | `main`, after 1 |
   | 4 | More of the office server | `feature/office-server`, the branch of 3. It is a draft: mark it ready first, and merge it before 3 |
   | none yet | `feature/all-tabs-on-server`: open one after these | `main` |
   | 2 | Record Room page | Separate from the others |

Ask the owner privately for the office version of the sheet if you need it.

## Next steps

1. New building rate schedule (waiting for the owner): enter it under **Building
   rates** on the office server, and decide whether the offline sheet needs it too.
2. An independent security test and real hosting ([docs/HOSTING.md](docs/HOSTING.md)),
   before any real data is used.
3. The assistant (waiting for the owner): the AI service is Claude. Get a key for it, then
   [docs/HOSTING.md](docs/HOSTING.md), step 11. A Tamil reader should read
   `server/offices/chat/words.py` first.
