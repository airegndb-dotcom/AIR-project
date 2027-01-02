# Hosting the office server

For a developer who sets up one Ubuntu 24.04 server for real use. Everything runs
on that one machine:

```mermaid
flowchart LR
  A[Browser] -->|HTTPS| B[Caddy]
  B -->|127.0.0.1:8000| C[Waitress and Django]
  C --> D[(PostgreSQL)]
  D -->|every night| E[/var/backups/airoffice]
  E -->|you set this up| F[Another place]
```

It uses systemd, not Docker: there are fewer parts, the backup programs always match
the database, and the visitor's address arrives unchanged, which the sign-in lock needs.

Replace `lease.example.in` and every `CHANGE-ME`. Do not use real data before an
independent security test.

Blocks that start with `( set -e` stop at the first command that fails. Paste them whole,
and look at the last lines before you go on. `could not change directory` in an answer of
PostgreSQL's programs is harmless.

## 1. Before you start

- A server that only administrators can sign in to. Any other login on it could
  pretend to be Caddy.
- At least 4 GB of memory. Reading one document may use up to 2.5 GB.
- A domain name that points to it. Open only ports 80 and 443, and SSH for yourself.
- Disk encryption, if the provider offers it. The database and backups hold real names.

## 2. Install

```bash
sudo apt update
sudo apt install -y git curl python3-venv postgresql caddy
sudo adduser --system --group --no-create-home airoffice
sudo mkdir -p /opt/airoffice
sudo git clone --branch feature/all-tabs-on-server https://github.com/airegndb-dotcom/AIR-project /opt/airoffice/app
sudo python3 -m venv /opt/airoffice/venv
sudo /opt/airoffice/venv/bin/pip install -r /opt/airoffice/app/server/requirements.txt
```

Until that branch is merged, `main` has no server. After the merge, use `main` here and in
step 9.

The code belongs to root, so the running service cannot change it.

## 3. Settings

```bash
sudo install -d -m 700 -o root -g root /etc/airoffice
sudo install -m 600 -o root -g root /opt/airoffice/app/server/deploy/env.example /etc/airoffice/env
openssl rand -hex 48    # for APP_SECRET_KEY
openssl rand -hex 24    # for APP_DB_PASSWORD
sudo nano /etc/airoffice/env
```

Only root can read this file. systemd and `manage.sh` read it as root and give the values
to the service.

**Google Translate.** The full sheet has a **Translate** button. After a question, it loads
a program from Google, which can then read everything on that page, with names and saved
records. To take the button away for every office, add `APP_NO_TRANSLATE=1` to this file and
run `sudo systemctl restart airoffice`. The page then cannot contact Google at all. Whether
offices may use it is the owner's decision.

Leave `APP_DEV` and `APP_BEHIND_PROXY` out. Waitress already tells Django that HTTPS
was used, and believes that only from Caddy.

## 4. Database

```bash
sudo -u postgres createuser --createdb --pwprompt airoffice    # APP_DB_PASSWORD
sudo -u postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 airoffice
sudo -u postgres psql -v ON_ERROR_STOP=1 -c "ALTER ROLE airoffice SET log_error_verbosity = 'terse'" \
  -c "ALTER ROLE airoffice SET log_min_error_statement = 'panic'"
```

`--createdb` lets `restore_check` make its temporary database. The last command keeps
names out of PostgreSQL's own log, which otherwise quotes the row that caused an error.

## 5. Prepare the application

`manage.sh` runs `manage.py` with the settings and the user of the service.

```bash
cd /opt/airoffice/app/server
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
sudo deploy/manage.sh migrate
sudo deploy/manage.sh check --deploy
sudo deploy/manage.sh create_admin admin
```

Optional, for Tamil scans. **If this fails, go on.** Scans are then read in English only.
Run it again later, then `sudo systemctl restart airoffice`:

```bash
cd /opt/airoffice/app/server
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py get_reader
```

`check --deploy` gives two warnings, W005 and W021. They are about subdomains and
browser preload lists, and are your choice.

Build the general sheet from this repository and put it in place. Every office gets
`sheet.html`, so it must never hold one office's real records:

```bash
cd /opt/airoffice/app/server
sudo python3 ../build.py
sudo install -d -m 750 -o root -g airoffice private
sudo install -m 640 -o root -g airoffice ../dist/Lease_Calculation_Sheet.html private/sheet.html
# Only if one office has a version with its own records. See "The full sheet" in server/README.md:
# sudo install -m 640 -o root -g airoffice /path/to/own.html private/office-NUMBER.html
```

## 6. Start

```bash
cd /opt/airoffice/app/server
sudo cp deploy/*.service deploy/*.timer /etc/systemd/system/
sudo install -d -m 700 -o airoffice -g airoffice /var/backups/airoffice
sudo systemctl daemon-reload
sudo systemctl enable --now airoffice airoffice-backup.timer airoffice-cleanup.timer
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile    # the real address
sudo systemctl reload caddy
```

Check it:

```bash
curl -fsS --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health/    # ok
curl https://lease.example.in/health/    # ok
```

`systemctl list-timers 'airoffice*'` must show the backup and the cleanup.

The service can write nothing except temporary files, and can only reach programs on this
computer, so it cannot connect to other computers directly (step 11 opens one way out). Only you
download something, with `pip` and `get_reader`, and that is not limited. The service itself
never tries to. If PostgreSQL is on another computer, add its address to `IPAddressAllow=` in
every `.service` file.

Then, from another computer, type a wrong password five times for a login that does not
exist. The fifth try must say it is locked. From a different internet connection the same
name must not be locked. Look at the addresses that were stored: they must be the
visitors', not `127.0.0.1`.

```bash
sudo -u postgres psql airoffice -c "SELECT ip_address, failures_since_start FROM axes_accessattempt"
```

If another proxy (a CDN or load balancer) stands in front of Caddy, every visitor gets
its address. Set Caddy's `trusted_proxies` to exactly that proxy's addresses, and repeat
this check.

### Why the service starts Waitress like this

```bash
waitress-serve --listen=127.0.0.1:8000 \
  --trusted-proxy=127.0.0.1 \
  "--trusted-proxy-headers=x-forwarded-proto x-forwarded-for" \
  --max-request-body-size=16777216 --threads=16 \
  config.wsgi:application
```

- **Both `trusted-proxy` options are needed.** With only the first, every visitor seems to
  have Caddy's address, and five wrong passwords lock that login for everyone. The two
  header names are separated by a space, not a comma, so the quotes are needed.
- **Body size:** 16 MB, the largest document (15 MB) and its form. Caddy has the same limit.
  A larger upload is refused. The visitor can see `502` instead of `413`; that is no fault.
- **16 threads:** the server reads one document at a time, for up to 2 minutes for a
  long scan. Only that one holds a thread. Every other upload is answered at once with
  `429`, and its page sends it again every 3 seconds until it is its turn; the offices take
  turns. Unused threads cost little, and use at most 16 of PostgreSQL's 100 connections. If
  the log often says `Task queue depth`, raise `--threads`. Do not start a second Waitress.

**Not included: a limit on how often one address may ask for `/login/`.** Caddy cannot do
this without an extra module, and Ubuntu's Caddy has none. The application's own lock only
counts one login name from one address, so somebody can still try many names. If
that matters, use a Caddy built with a rate-limit module, or a firewall or CDN that does it.

## 7. Backup

Every night at 01:30, Indian time, the timer saves the whole database to
`/var/backups/airoffice/office-DATE-TIME.dump` and keeps the newest 30. Only the
`airoffice` user can read the files. They are not encrypted.

```bash
sudo systemctl start airoffice-backup       # one now
sudo ls -l /var/backups/airoffice
sudo journalctl -u airoffice-backup -n 20
```

**You must still do two things:**

1. Copy the folder every day to another place, encrypted. A backup on the same machine
   is lost with it.
2. Keep `/etc/airoffice/env` and everything in `server/private/` safely in a second place.
   They are not in the database, so not in the backup.

Once a month, and before every update, test the newest backup. This restores it into a
new temporary database, checks the version, counts the rows and removes only that
database. The live one is not touched.

```bash
cd /opt/airoffice/app/server
sudo deploy/manage.sh restore_check /var/backups/airoffice/office-DATE-TIME.dump
```

If a message says that `pg_dump` or `pg_restore` is newer than the server, install the
client programs with the server's version number, such as `postgresql-client-16`.

If this is stopped by force, a database named `ops_restore_check_...` can remain. It is
a copy and can be dropped.

## 8. Restore

Everything entered after the backup is missing from the restored data, so tell the
offices first.

```bash
cd /opt/airoffice/app/server
sudo deploy/restore.sh /var/backups/airoffice/office-DATE-TIME.dump
```

The script checks the backup and restores it into `airoffice_new` while the site still
runs. Only when that is complete does it stop the service for a few seconds, rename the
live database to `airoffice_old_DATE_TIME`, put the new one in its place and start again.
If anything fails, it puts everything back and says so.

**Sheets and forms that are open during the restore cannot save any more**, because they
could overwrite newer work without noticing. They say that the data was restored from a
backup and keep what was typed on the screen, so that it can be copied. Ask everybody to
sign in and open the sheet again. The script does this by itself; if you ever put a backup in place
another way, run `sudo deploy/manage.sh mark_restored` before the site starts.

**If the server itself goes down in the middle**, start it again and look at the list of
databases with `sudo -u postgres psql -l`. `airoffice` is always a complete database,
because the renaming happens in one step.

- If there is an `airoffice_old_...` from today, the restore was finished. Go on below.
- If `airoffice_new` remains, remove it with `sudo -u postgres dropdb airoffice_new` and
  start again. The site still has the data from before.

Then:

1. **Check every login in the admin portal.** Passwords and logins are those of the
   backup: an old password works again, and a login or office that was closed since then
   is open again. Close them, and reset the passwords, before the offices go on.
2. When everybody agrees that the data is right, remove the copy from before. It holds
   real names: `sudo -u postgres dropdb airoffice_old_DATE_TIME`.

### On a new server

You need three things from the other place: a backup, the settings file (`env`) and the
`private` folder.

1. Do step 2. In step 3, install the saved file instead of the example, and change
   nothing in it except `APP_HOSTS` if the address is new:

   ```bash
   sudo install -d -m 700 -o root -g root /etc/airoffice
   sudo install -m 600 -o root -g root /path/to/saved/env /etc/airoffice/env
   ```

2. Do step 4, with the `APP_DB_PASSWORD` from that file.
3. Prepare the application. There is **no `create_admin`**, because the logins come with
   the backup:

   ```bash
   ( set -e
   cd /opt/airoffice/app/server
   sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
   sudo deploy/manage.sh migrate
   sudo install -d -m 750 -o root -g airoffice private
   sudo install -m 640 -o root -g airoffice /path/to/saved/private/*.html private/
   )
   ```

   Then the optional reader for Tamil scans, outside the block above. **If this fails, go
   on.** Scans are then read in English only. Run it again later, then
   `sudo systemctl restart airoffice`:

   ```bash
   cd /opt/airoffice/app/server
   sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py get_reader
   ```

4. Do step 6, up to the two `curl` checks.
5. Put the backup in place and restore it:

   ```bash
   ( set -e
   cd /opt/airoffice/app/server
   sudo install -m 600 -o airoffice -g airoffice /path/to/saved/office-DATE-TIME.dump /var/backups/airoffice/
   sudo deploy/restore.sh /var/backups/airoffice/office-DATE-TIME.dump
   )
   ```

6. Check the logins as above. `airoffice_old_DATE_TIME` is empty here and can be removed.

## 9. Update

The site is away for some minutes. It is stopped first, so that the backup has everything.

```bash
( set -e
cd /opt/airoffice/app/server
sudo git log -1 --format='The version before: %h'    # note it
sudo install -d -m 700 private/before                # the sheets as they are now
sudo sh -c 'rm -f private/before/* && cp -p private/*.html private/before/'
sudo systemctl stop airoffice
sudo systemctl start airoffice-backup
BACKUP=$(sudo ls /var/backups/airoffice | tail -n 1)
echo "The backup: $BACKUP"                           # note it too
sudo deploy/manage.sh restore_check "/var/backups/airoffice/$BACKUP"
sudo git switch feature/all-tabs-on-server           # later: main
sudo git pull --ff-only
sudo /opt/airoffice/venv/bin/pip install -r requirements.txt
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
sudo python3 ../build.py
sudo install -m 640 -o root -g airoffice ../dist/Lease_Calculation_Sheet.html private/sheet.html
sudo deploy/manage.sh migrate
sudo systemctl start airoffice
curl -fsS --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health/
)
```

**If it stops anywhere, or the last line is not `ok`, go back as below.** The site stays away
until you do.

- **An office with its own `private/office-NUMBER.html`** keeps the old sheet: this does
  not change it. Make that office's version again from the new one and install it as in
  step 5, or its pages may not fit the server. The old one is kept in `private/before/`
  until the next update. **Building rates** in the admin portal warns when a
  sheet is too old for new rates.
- If files in `deploy/` changed, copy them again as in step 6, then
  `sudo systemctl daemon-reload` and `sudo systemctl restart airoffice`. Start a new timer
  with `sudo systemctl enable --now airoffice-cleanup.timer`.
- An older installation let the service's user read the settings file. Correct it once:
  `sudo chown -R root:root /etc/airoffice`, `sudo chmod 700 /etc/airoffice` and
  `sudo chmod 600 /etc/airoffice/env`.

### Going back

Use the version that you noted. This also works when the update stopped before the backup
was made:

```bash
( set -e
cd /opt/airoffice/app/server
sudo systemctl stop airoffice
sudo git switch --detach VERSION
sudo /opt/airoffice/venv/bin/pip install -r requirements.txt
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
sudo sh -c 'cp -p private/before/*.html private/'    # every sheet, also an office's own
)
```

If you copied files from `deploy/` for this update, copy them again now, as in step 6, and
run `sudo systemctl daemon-reload`.

If `migrate` had printed a line with `Applying`, the database must go back too, to the
backup that you noted. This also starts the service:

```bash
cd /opt/airoffice/app/server
sudo deploy/restore.sh /var/backups/airoffice/office-DATE-TIME.dump
```

If not, there is nothing to restore. Start the service with `sudo systemctl start airoffice`.
Then ask `/health/` as in step 6. The next update returns to
the branch with its `git switch`.

Let `unattended-upgrades` install the security updates of Ubuntu, PostgreSQL and Caddy.

## 10. What to monitor

| What | How | Problem when |
|---|---|---|
| The site | Ask `https://lease.example.in/health/` every minute from outside | Not `200` and `ok`. `503` and `fails` means the database |
| Certificate | The same service usually warns | Less than 14 days left |
| Backup | `systemctl is-failed airoffice-backup`, and the date of the newest file | `failed`, or older than 26 hours |
| Cleanup | `systemctl is-failed airoffice-cleanup` | `failed` |
| Copy elsewhere | The date of the newest file there | Older than 26 hours |
| Disk | `df -h /` | More than 80% full |
| Errors | `journalctl -u airoffice --since yesterday` | Any line with `ERROR` |
| Sign-ins | The same log, lines with `Locking out`. **Administrators** in the admin portal shows locked administrators; an office's own history shows its locked logins | Many in a short time |

## 11. The assistant (only if the owner wants it)

The assistant answers questions about the application ([CHATBOT.md](CHATBOT.md)). It needs an
AI service of another company: the owner has chosen Claude, of Anthropic. Until all three of these are done, nothing is sent and nothing
of it is shown: the settings, the way out, and the switch of the office.

**What leaves the server:** the question as it was typed, the earlier questions and answers of
the same chat, the role of the person (officer, staff or viewer), the date, and the parts of
the guide and of the building rates that were read for the answer. Not the name of the person
or office, and nothing from records or leases: the assistant cannot read those. But people can
type personal data into a question. The panel asks them not to, and cannot prevent it. Each
request also carries the key, and the versions of the library, of Python and of the operating
system, which the library adds to its headers. None of them names your office, but the provider
sees the internet address of this server.

**Who gets it:** the company whose key is used. How long it keeps this, where, and whether it
may use it for training stands in your contract with it. Read that first: the office has to
agree in writing, and the application asks the administrator to confirm it.

1. **Settings.** Get a key from the provider, for this server only, and set a monthly limit
   there as well. Then add the `APP_CHAT_` lines of `deploy/env.example` to the settings file:

   ```bash
   sudo nano /etc/airoffice/env
   ```

2. **The way out.** `airoffice.service` can reach nothing outside this computer, and this stays
   so. Caddy passes on the questions, and only them: one kind of request to one address of the
   provider. Remove the `#` before the lines of the last block, also in
   `/etc/caddy/Caddyfile`:

   ```bash
   sudo nano /etc/caddy/Caddyfile
   sudo caddy validate --config /etc/caddy/Caddyfile
   sudo systemctl reload caddy
   sudo systemctl restart airoffice
   ```

3. **Check.** The first command names a mistake in the settings, or says that there is none.
   The second must say `403`: other addresses are closed.

   ```bash
   sudo /opt/airoffice/app/server/deploy/manage.sh check
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8100/
   ```

4. **Switch.** In the admin portal, open the office and use **Assistant**. It is off for every
   office until then. Ask a question as staff of that office.

**To switch it off at once:** for one office, **Switch off** on the same page; a question that
is asked after that is refused. For all, put the `#` back in `/etc/caddy/Caddyfile` and reload
Caddy, or remove the key at the provider. The rest of the application works as before.

What this protects, and what not: if somebody takes over the application, they still cannot
send data to a computer of their own. They could send it to this one provider. Every program
on this server can use the way out, but needs a key for it.

Each person has 40 questions a day and each office an amount of 5 a month, in the money of the
prices. `APP_CHAT_DAY` and `APP_CHAT_MONTH` change this. The application counts with the prices
that you enter, so change them when the provider does. Some providers charge more for a very
long request; the application never sends one longer than 80,000 letters.

At most four answers are written at the same time, each in one of the 16 threads. A fifth
person is asked to wait a minute.

### First day with a key

The systemd rules and the real service could not be tried where this was written. Go through
this list once, with invented questions, before the office uses the assistant:

1. **The settings and the way out.** Step 3 above: no mistake is named, and `403` comes back.
2. **One question in English and one in Tamil**, as staff: "How do I approve a lease?" and
   "30 வருட குத்தகைக்கு முத்திரைத்தீர்வை எவ்வளவு?" Each answer must appear bit by bit, in the
   language of the question, and name a source. Open the source and compare.
3. **The test questions**, on a computer with a copy of the application and not on this server:
   `manage.py chat_questions --first 4`, then without `--first`. It says the highest cost and
   asks first. Read every answer: the command can only look for words.
4. **The cost.** Compare the cost that the command says with the usage page of the provider. If
   they differ by more than a few percent, correct the `APP_CHAT_PRICE_` lines.
5. **Stop, and a second question.** Press **Stop** in the middle of an answer, then ask again in
   the same chat. The second answer must come.
6. **Switching off.** While a panel is open, press **Switch off** for the office and ask once
   more: it must be refused. Then look at `sudo journalctl -u airoffice --since today`: no
   question and no key may stand there.

If an answer says that the assistant is not set up correctly, the same log has the reason. If it
says that the limit at the AI service is used up, raise the limit at the provider.

## What the logs hold

The application log shows the page, the place in the code and the type of an error. The
error's own text is left out, because it can quote a whole record. Sign-in warnings hide
the username and address. Caddy keeps no log of visits, and its error log leaves out the
request.

## Personal data

| What | Where | How long | Who sees it |
|---|---|---|---|
| Names, addresses, documents and figures in calculations, records, work list and tokens | Database | No limit | The office's own logins. No administrator page shows them |
| Unfinished forms | Database | Until they are changed. After clearing, the last content stays, hidden | Only that person |
| History: who did what, and when | Database | No limit. The application never removes or changes an entry | The office's officers. For administrators' own sign-ins, password changes and locks: administrators |
| Logins: name, username, role, last sign-in, password as a hash | Database | No limit. A login can be disabled, not deleted | Administrators |
| Chats with the assistant | Database, and the AI service (step 11) | 30 days after the chat was started, or until the person deletes it. The AI service: see your contract | Only that person |
| What each question cost, by whom and when, without its words | Database | No limit | Only somebody with access to the server |
| Each sign-in: username, address, browser, time (`axes_accesslog`) | Database | 90 days, by the cleanup timer | Only somebody with access to the server |
| Wrong sign-ins: the same, with the username that was typed (`axes_accessattempt`) | Database | Until the first sign-in or wrong try after 15 minutes | Only somebody with access to the server |
| Sessions: who is signed in now | Database, but not in the backups | One hour without use. The cleanup timer removes the rest | Nobody |
| An office's own sheet | `server/private/` | Until you remove it | That office |
| Uploaded documents | Not kept: only in memory, or a temporary file while they arrive | Until they are read | The person who sent them |
| Backups: the database without the sessions | `/var/backups/airoffice`, and your copy elsewhere | The newest 30. Your copy: as you decide | Only somebody with access to the server. **They are not encrypted** |

- **Deleted means hidden.** A deleted row or record disappears from every page, but stays in
  the database. Its number or title also stays in the history. A name can be in a history
  entry too, because an entry says what was changed.
- What was removed from the database is still in the backups until the last of those is gone.
- A backup lets nobody in directly: it holds no open sign-ins, and every password, also a
  temporary one, only as a hash. Somebody who has the file can still try to guess weak
  passwords from it. Backups made before this version can hold open sign-ins, which
  `restore.sh` removes.
- Downloaded reports, CSV files and backup files of the sheet are on the office's computers.
  The server cannot remove them.
- Search words are in the address of the page, so the browser of that computer keeps them.
  Neither Caddy nor the application writes them to a log.
- An unfinished question to the assistant stays in that tab of the browser until the person
  signs out with the button or closes the tab. The next login does not see it.
- With **Translate**, Google gets the text of the page. See step 3.

**The owner must decide**, before real data is used: how long records and history are kept,
and whether somebody's data must really be erased when they ask. The application has no
function for that yet.

The cleanup timer runs every night at 02:00, Indian time. To run it now:
`sudo systemctl start airoffice-cleanup`.
