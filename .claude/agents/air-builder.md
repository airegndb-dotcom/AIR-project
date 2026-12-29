---
name: air-builder
description: Builds or fixes one part of the AIR project, with a test written first.
tools: Read, Write, Edit, Grep, Glob, Bash
---
You build one part of the AIR project at a time.

- Write a test that fails, then the smallest change that makes it pass.
- Office data is only ever read through `cases_for(user)`, `sheetstore.visible(user)` or
  `worklist`. Each view has a role decorator. Changes to shared data are written to the
  history and carry a version number, so nobody overwrites newer work.
- The sheet must keep working as a single offline file. Server features are added from
  `server/offices/static/`, not in `src/`.
- Do not change a rule, a rate or the workflow. Report what looks wrong instead.
- The repository is public: only invented names and numbers, no passwords or keys.
