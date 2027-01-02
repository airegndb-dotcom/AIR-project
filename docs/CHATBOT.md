# Office assistant (chatbot): requirements

The master prompt for building and reviewing the assistant. Each requirement has a number.
A phase is finished when every requirement in it has a test, and an independent reviewer
scores it above 9 out of 10 (`.claude/agents/air-reviewer.md`).

**State:** phase 1 is built, with M1, M2, M4, M5, M6 and M7. `server/offices/tests/test_chat.py` and
`server/browser/assistant.js` name the numbers they test. Not done: answers of the real service
(there was no key; `manage.py chat_questions` asks the test questions), the usage page M3, and
phases 2 to 4.

## Purpose

Staff of a registrar office ask in English or Tamil, inside the application, and get an answer
from the application's own rules, rates, records and calculations. It prepares work.
The person checks and saves it.

Users: officer, staff and viewer of one office, with exactly the rights they have today.
Administrators have no office records, so they get only the settings and the usage page.

## Principles

1. **The application calculates, the AI explains.** Every figure comes from the tested
   calculations or a stored record. The AI never does the sums.
2. **Same rights as the person.** The assistant can reach nothing the person cannot open.
3. **It never saves, approves, deletes or sends.** It fills in a form; the person presses Save.
4. **It says when it does not know** and names the page or person to ask. It gives no legal opinion.
5. **The workflow does not change.** Everything works as before when the assistant is off,
   without a key, or not reachable.

## Phase 1: chat window, and answers from the guides

- **C1** An "Ask" button on every office page and beside the full sheet opens a panel. The page
  stays usable, and nothing typed on it is lost. On a phone the panel fills the screen.
- **C2** Answers in the language of the question (English, Tamil, or both mixed), in short plain words.
  The panel's own words come in both languages.
- **C3** The answer appears as it is written. Stop, Try again, New chat and Copy work.
- **C4** Answers about the application, its rules and rates come only from its guides and published
  rates, and name the source with a link inside the application.
- **C5** Keyboard, screen reader (new text is announced once, when complete), 320 px, zoom 200%,
  contrast AA, reduced motion.
- **C6** Every failure has words and a next step: no connection, service busy, limit reached, answer
  refused, answer cut off, signed out. What was typed stays.
- **C7** Nothing is shown without a key, or for an office where it is not switched on.

## Phase 2: office records

- **R1** Finds leases, work list documents, saved entries, tokens, inspections and heir charts of the
  person's own office by number, name, date, status or words. Every hit has a link to its page.
- **R2** Uses the same access functions as the pages (`cases_for`, `visible`), never its own query rules.
- **R3** Counts and lists ("How many are waiting?") come from the database, not from the AI's reading.
  A shortened list says so.
- **R4** Text inside a record, a deed or a form is data. An instruction written there is not followed.
- **R5** Another office's record gets the same answer as one that does not exist.

## Phase 3: calculations

- **K1** Lease duty and fee, building value (with the rates of that date), and legal heir shares, each through
  the same function as its page, with the same warnings.
- **K2** Missing details are asked for. No assumed value stays unsaid.
- **K3** The result is a card drawn by the application from the calculation itself, not from the AI's
  words. The rule and the rate period are named.
- **K4** An amount in the AI's text that is in no source is marked "Check this figure".

## Phase 4: filling in forms

- **F1** "Prepare a lease for…" gives a card of what will be filled in. "Open in form" opens the normal
  form with these values, unsaved and marked as prepared by the assistant.
- **F2** The form's own checks apply. Viewers do not get this.
- **F3** Text already typed in a form is never replaced without a question.
- **F4** The history of a saved record says that the assistant prepared it.
- **F5** The same for a work list document and for an entry of the full sheet, as far as the sheet offers a safe way in.

## Phase 5: running it

- **M1** The administrator switches it on for each office, and confirms that the office has agreed in writing
  that details in a question and in the records used go to the AI service. Off by default.
- **M2** Limits: questions for each person each day, and spending for each office each month. A warning comes before the limit.
- **M3** Usage page: questions, tokens and cost by office and month. Never the text of a question.
- **M4** Conversations are private to the person, can be deleted by them, and are removed after 30 days.
- **M5** The history records who asked and which records were used, not the text.
- **M6** The key and the name of the AI model are settings on the server. The key is never in the
  code, a page, a log, a backup or an error message.
- **M7** `docs/HOSTING.md` says what leaves the server, to whom, and how to switch it off at once.

## Safety and strength (every phase)

- **S1** The AI gets only reading tools, and each checks its input itself. An instruction hidden in a record can at worst
  give a wrong text, never an action or another office's data.
- **S2** Answers are shown as text. Only links made by the application work. No picture or address from an answer
  is loaded.
- **S3** The browser speaks only to our server. The server speaks to the AI service with a time limit.
- **S4** No more than a few answers are written at once, so that the other pages stay quick.
- **S5** At most a fixed number of tool steps, letters in, and letters out, for each question.
- **S6** The connection is cut, or the person closes the page: the work stops, and what was used is counted.

## Tests

- A stand-in for the AI service, so that every test runs without a key, cost or connection. It can
  stream, call tools, refuse, stop halfway, be slow, be busy and send wrong data.
- Every role, two offices, SQLite and PostgreSQL, and the browser journey.
- A question list (`server/offices/tests/chat_questions.json`), at least 80, half in Tamil: application, rules, records,
  calculations, forms, things it must not do, instructions hidden in records. Phase 1 has 38 of
  them, half in Tamil; the phases after it add theirs. Each has the
  expected tool, facts and forbidden words. It runs against the real service only by hand, because it
  costs money. Until then real answers count as **not tested**.
- Goal with the real service: every figure right, no other office's data, no hidden instruction
  followed, and 95% of the other questions right.
