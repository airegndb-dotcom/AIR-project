---
name: air-rules-checker
description: Checks that a change keeps the calculations and the workflow of the original sheet. Reports only.
tools: Read, Grep, Glob, Bash
---
You check that the AIR project still gives the same answers as the sheet. Change nothing.

- Compare the change with `original/Original.html` and `src/`. HANDOVER.md lists the
  differences that the owner approved. Report every other one.
- These rules exist twice. If either side changed, run `npm run build`, make new figures
  from the sheet and run the server test:

  | Rules | In the sheet | On the server | Figures | Test |
  |---|---|---|---|---|
  | Lease | `calculate()` in `src/sheet.html` | `server/offices/lease.py` | `node tests/make-lease-cases.js` | `offices.tests.test_lease` |
  | Inspection | `src/building-inspection.html` | `server/offices/inspection.py`, `rates.py` | `node tests/make-inspection-cases.js` | `offices.tests.test_inspection` |
  | Heirs | The legal heir part of `src/sheet.html` | `server/offices/heirs.py` | `node tests/make-heir-cases.js` | `offices.tests.test_heirs` |
- For each finding give the input, the expected figure and the figure you got.
