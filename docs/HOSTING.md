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

## 1. Before you start

- A server that only administrators can sign in to. Any other login on it could
  pretend to be Caddy.
- A domain name that points to it. Open only ports 80 and 443, and SSH for yourself.
- Disk encryption, if the provider offers it. The database and backups hold real names.

## 2. Install

```bash
sudo apt update
sudo apt install -y git python3-venv postgresql caddy
sudo adduser --system --group --no-create-home airoffice
sudo mkdir -p /opt/airoffice
sudo git clone https://github.com/OWNER/REPOSITORY.git /opt/airoffice/app
sudo python3 -m venv /opt/airoffice/venv
sudo /opt/airoffice/venv/bin/pip install -r /opt/airoffice/app/server/requirements.txt
```

The code belongs to root, so the running service cannot change it.

## 3. Settings

```bash
sudo install -d -m 750 -o root -g airoffice /etc/airoffice
sudo install -m 640 -o root -g airoffice /opt/airoffice/app/server/deploy/env.example /etc/airoffice/env
openssl rand -hex 48    # for APP_SECRET_KEY
openssl rand -hex 24    # for APP_DB_PASSWORD
sudo nano /etc/airoffice/env
```

Leave `APP_DEV` and `APP_BEHIND_PROXY` out. Waitress already tells Django that HTTPS
was used, and believes that only from Caddy.

## 4. Database

```bash
sudo -u postgres createuser --createdb --pwprompt airoffice    # APP_DB_PASSWORD
sudo -u postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 airoffice
sudo -u postgres psql -c "ALTER ROLE airoffice SET log_error_verbosity = 'terse'" \
  -c "ALTER ROLE airoffice SET log_min_error_statement = 'panic'"
```

`--createdb` lets `restore_check` make its temporary database. The last command keeps
names out of PostgreSQL's own log, which otherwise quotes the row that caused an error.

## 5. Prepare the application

`manage.sh` runs `manage.py` with the settings and the user of the service.

```bash
cd /opt/airoffice/app/server
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py get_reader
sudo deploy/manage.sh migrate
sudo deploy/manage.sh check --deploy
sudo deploy/manage.sh create_admin admin
```

`check --deploy` gives two warnings, W005 and W021. They are about subdomains and
browser preload lists, and are your choice.

Build the general sheet from this repository (`python3 build.py`) and put it in place.
Every office gets `sheet.html`, so it must never hold one office's real records:

```bash
sudo install -d -m 750 -o root -g airoffice private
sudo install -m 640 -o root -g airoffice ../dist/Lease_Calculation_Sheet.html private/sheet.html
# Only if one office has a version with its own records. See "The full sheet" in server/README.md:
# sudo install -m 640 -o root -g airoffice /path/to/own.html private/office-NUMBER.html
```

## 6. Start

```bash
sudo cp deploy/airoffice.service deploy/airoffice-backup.service deploy/airoffice-backup.timer /etc/systemd/system/
sudo install -d -m 700 -o airoffice -g airoffice /var/backups/airoffice
sudo systemctl daemon-reload
sudo systemctl enable --now airoffice airoffice-backup.timer
sudo cp deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile    # the real address
sudo systemctl reload caddy
```

Check it:

```bash
curl http://127.0.0.1:8000/health/       # ok
curl https://lease.example.in/health/    # ok
```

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
- **16 threads:** the server reads one document at a time, which can take minutes for a
  long scan. Every other upload waits its turn and holds a thread meanwhile. With the
  default of 4, four uploads would stop the whole site; with 16 it takes sixteen. Waiting
  threads cost little, and use at most 16 of PostgreSQL's 100 connections. If the log
  often says `Task queue depth`, raise `--threads`. Do not start a second Waitress.

**Not included: a limit on how often one address may ask for `/login/`.** Caddy cannot do
this without an extra module, and Ubuntu's Caddy has none. The application's own lock only
counts one login name from one address, so somebody can still try many names. If
that matters, use a Caddy built with a rate-limit module, or a firewall or CDN that does it.

## 7. Backup

Every night at 01:30 (server time) the timer saves the whole database to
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
sudo deploy/manage.sh restore_check /var/backups/airoffice/office-DATE-TIME.dump
```

If this is stopped by force, a database named `ops_restore_check_...` can remain. It is
a copy and can be dropped.

## 8. Restore

The present database is renamed, not deleted. Everything after the backup is missing
from the restored one, so tell the offices.

```bash
cd /opt/airoffice/app/server
FILE=/var/backups/airoffice/office-DATE-TIME.dump
sudo deploy/manage.sh restore_check "$FILE"
sudo systemctl stop airoffice airoffice-backup.timer
sudo -u postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 airoffice_new
sudo cat "$FILE" | sudo -u postgres pg_restore --exit-on-error --no-owner --role=airoffice -d airoffice_new
sudo -u postgres psql -c "ALTER DATABASE airoffice RENAME TO airoffice_old" \
  -c "ALTER DATABASE airoffice_new RENAME TO airoffice"
sudo deploy/manage.sh migrate
sudo systemctl start airoffice airoffice-backup.timer
```

Stop if any command fails: the renaming must only follow a complete restore. Drop
`airoffice_old` once everybody agrees that the restored data is right.

On a new server, do steps 2 to 4 with the saved settings file, restore as above
(without renaming: restore straight into the empty `airoffice`), then steps 5 and 6.

## 9. Update

```bash
cd /opt/airoffice/app/server
sudo systemctl start airoffice-backup       # must not fail
sudo git log -1 --format=%h                 # note this version
sudo systemctl stop airoffice
sudo git pull --ff-only
sudo /opt/airoffice/venv/bin/pip install -r requirements.txt
sudo env APP_SECRET_KEY=unused /opt/airoffice/venv/bin/python manage.py collectstatic --noinput
sudo deploy/manage.sh migrate
sudo systemctl start airoffice
curl http://127.0.0.1:8000/health/
```

If files in `deploy/` changed, copy them again as in step 6. To go back, check out the
noted version, install its requirements, run `collectstatic`, and restore the backup made
before the update if `migrate` changed anything. Let `unattended-upgrades` install the
security updates of Ubuntu, PostgreSQL and Caddy.

## 10. What to monitor

| What | How | Problem when |
|---|---|---|
| The site | Ask `https://lease.example.in/health/` every minute from outside | Not `200` and `ok`. `503` and `fails` means the database |
| Certificate | The same service usually warns | Less than 14 days left |
| Backup | `systemctl is-failed airoffice-backup`, and the date of the newest file | `failed`, or older than 26 hours |
| Copy elsewhere | The date of the newest file there | Older than 26 hours |
| Disk | `df -h /` | More than 80% full |
| Errors | `journalctl -u airoffice --since yesterday` | Any line with `ERROR` |
| Sign-ins | The same log, lines with `Locking out` | Many in a short time |

## What the logs hold

The application log shows the page, the place in the code and the type of an error. The
error's own text is left out, because it can quote a whole record. Sign-in warnings hide
the username and address. Caddy keeps no log of visits, and its error log leaves out the
request.

Personal data that is stored on purpose is in the database: the `axes` tables hold the
username, address and browser of each sign-in.
`sudo deploy/manage.sh axes_reset_logs --age 90` removes those older than 90 days.
