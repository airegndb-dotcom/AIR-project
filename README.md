# AIR-project

A single-page tool for Sub-Registrar Office work: lease calculation, stamp duty,
building inspection, legal heirs, targets and guideline values. It runs offline
in Chrome or Edge.

**New developer? Start with [HANDOVER.md](HANDOVER.md).**

The office server, a version with logins for several offices, is in
[server/](server/README.md) on the branch `feature/all-tabs-on-server`.

## Getting started

You need [Git](https://git-scm.com) and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
git clone --branch feature/all-tabs-on-server https://github.com/airegndb-dotcom/AIR-project.git
cd AIR-project
uv tool install pre-commit
pre-commit install
```

`main` has no program yet. After the merge, leave `--branch feature/all-tabs-on-server` out.

The last command runs the project's checks each time you commit.

### Build and test

You also need Python 3 and Node.js.

```bash
npm install
npx playwright install chromium
npm run build
npm test
```

On Windows, where `python3` is missing, run `py build.py` instead of `npm run build`.

Open `dist/Lease_Calculation_Sheet.html` in Chrome or Edge.

## Working together

Work on a branch, open a pull request, and have a teammate review it before it
goes into `main`. [CONTRIBUTING.md](CONTRIBUTING.md) has the steps.
