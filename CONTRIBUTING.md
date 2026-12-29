# Contributing

Set up your computer with the steps in the [README](README.md) first.

## Making a change

1. Pick or open an issue, and assign it to yourself so nobody doubles up.
2. Start a branch from the latest `main`:

   ```bash
   git switch main
   git pull
   git switch -c feature/short-description
   ```

   Until the program is merged, `main` is almost empty. Then use
   `feature/all-tabs-on-server` instead of `main`, here and in your pull request.

   Use `feature/` for new work, `fix/` for bugs and `docs/` for documentation.
3. Commit in small steps, with messages that say what changed:

   ```bash
   git add path/to/file
   git commit -m "feat: add login page"
   ```

   Start messages with `feat:`, `fix:`, `docs:`, `test:` or `chore:`.
4. Push the branch and open a pull request on GitHub:

   ```bash
   git push -u origin feature/short-description
   ```

5. Ask a teammate for a review. Merge once it is approved and the checks pass,
   then delete the branch.

## If `main` moved on while you were working

```bash
git fetch origin
git merge origin/main
```

If Git reports conflicts, edit the files it lists, then `git add` them and run
`git commit`.

## Keep secrets out

This repository is public. Never commit passwords, API keys or private data.
Keep them in a `.env` file, which Git ignores here. If a secret does get pushed,
revoke it straight away: deleting the file does not remove it from the history.
