---
description: Audits every part of AIR, scores each one, and repeats fixing and scoring until each is above 9 out of 10.
argument-hint: "[part number, or empty for all]"
---

Audit the whole AIR project, down to every small thing. Parts to audit: $ARGUMENTS (empty means all).

`original/Original.html` is the reference for the workflow, fields and formulas, and is never
edited. Work as described in `.claude/agents/air-lead.md`.

## 1. The parts

| No. | Part |
|---|---|
| 1 | Present less Document: new entry, saved entries, work list, tokens |
| 2 | Building Inspection: rates, shares, entries, check worksheet, report |
| 3 | Lease Calculation, and Stamp Duty and Registration Fee |
| 4 | Legal Heir Flow Chart and shares |
| 5 | Target: month and daily figures, report |
| 6 | Guideline Value, Acts, Calculator |
| 7 | Word reports and prints of every tab |
| 8 | Saving and loading: several people at once, lost connection, backup and restore in the sheet |
| 9 | Lease register, records, approval and history |
| 10 | Building rate schedules in the admin portal |
| 11 | Logins, roles and separation of offices |
| 12 | Reading a document on the server |
| 13 | Security and privacy of the whole server |
| 14 | Look and use on laptop and phone, keyboard, contrast, screen reader |
| 15 | Every message and label: plain words, says what to do next |
| 16 | Speed with a full office: many records, large lists |
| 17 | Hosting, updates, backups and restore |
| 18 | Tests and automatic checks |
| 19 | Guides and handover for the next developer |

Add any part that is missing.

## 2. Scoring

Give each part to an `air-reviewer` that did not build it, several at the same time. It scores
out of 10: correct, safe, no work lost, tested, easy to use, looks professional, simple for the
next developer. The part's score is the LOWEST of these. It lists everything that took points
off, however small, with the place, the steps and the change that would bring them back.

## 3. Repeat

A part at 9 or below goes to `air-builder` with that list, and then to a new reviewer. Repeat
until it is above 9. Every fix gets a test that fails without it. After three rounds, or when only the
owner can settle something (a legal rule, a rate), stop that part and say exactly what is
needed. Never make up data and never raise a score to finish.

## 4. At the end

Run everything once more on the finished version: sheet tests, `test:cases`, server tests and
the browser journey on SQLite and on PostgreSQL, several people at once, the restore test, and
the checks on GitHub. Look for private data before anything is uploaded. Open no pull request
and merge nothing into `main` unless the owner asks.

## 5. Report

Start with the result. Then a table: part, first score, final score, what was fixed. Then what
is still open, and why.
