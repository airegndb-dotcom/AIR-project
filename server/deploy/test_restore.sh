#!/bin/sh
# Tests restore.sh with a real PostgreSQL and Waitress, and a stand-in for systemctl.
# Run as root from anywhere: unshare -m sh server/deploy/test_restore.sh /path/to/python
# Needs PostgreSQL 16 and a Python with requirements.txt. Uses ports 8000 and 5599. All
# files are in a temporary folder, mounted only for this script.
set -eu
PYTHON=$1
HERE=$(cd "$(dirname "$0")" && pwd)
PG=/usr/lib/postgresql/16/bin
if [ -e /opt/airoffice ] || [ -e /etc/airoffice ]; then
    echo "This computer has the office server. Test on another one." >&2
    exit 2
fi
if "$PYTHON" -c 'import socket; socket.create_connection(("127.0.0.1", 8000), 2)' 2>/dev/null; then
    echo "Port 8000 is in use, so the answers would come from another program." >&2
    exit 2
fi
T=$(mktemp -d /var/tmp/airoffice-test.XXXXXX)
chmod 755 "$T"
mkdir /opt/airoffice /etc/airoffice "$T/opt" "$T/etc" "$T/bin" "$T/pg" "$T/backups"
finish() {
    code=$?
    trap - EXIT
    set +e
    if [ -s "$T/pid" ]; then
        kill -KILL "$(cat "$T/pid")" 2>/dev/null
        for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$(cat "$T/pid")" 2>/dev/null && sleep 1; done
    fi
    [ ! -e "$T/pg/data/postmaster.pid" ] || runuser -u postgres -- $PG/pg_ctl -D "$T/pg/data" -m immediate stop >/dev/null
    cd /
    umount /opt/airoffice /etc/airoffice /etc/passwd /etc/group 2>/dev/null
    rmdir /opt/airoffice /etc/airoffice
    rm -rf "$T"
    [ $code = 0 ] || echo "FAILED"
    exit $code
}
trap finish EXIT
mount --make-rprivate /
mount --bind "$T/opt" /opt/airoffice
mount --bind "$T/etc" /etc/airoffice
cp /etc/passwd /etc/group "$T"
echo 'airoffice:x:64001:64001::/nonexistent:/usr/sbin/nologin' >>"$T/passwd"
echo 'airoffice:x:64001:' >>"$T/group"
mount --bind "$T/passwd" /etc/passwd
mount --bind "$T/group" /etc/group

# ---- The server, as in docs/HOSTING.md ----
export PATH="$T/bin:$PG:$PATH"
"$PYTHON" -m venv --without-pip /opt/airoffice/venv
cp -a "$("$PYTHON" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/." \
    "$(/opt/airoffice/venv/bin/python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
mkdir /opt/airoffice/app
cp -a "$HERE/.." /opt/airoffice/app/server
cat >/etc/airoffice/env <<END
APP_SECRET_KEY=only-for-this-test
APP_HOSTS=lease.example.in
APP_DB_NAME=airoffice
APP_DB_USER=airoffice
APP_DB_PASSWORD=only-for-this-test
APP_DB_HOST=127.0.0.1
APP_DB_PORT=5599
END
chmod 700 /etc/airoffice
chmod 600 /etc/airoffice/env
cat >"$T/bin/systemctl" <<END
#!/bin/sh
exec 9>&-
case "\$1" in
is-active) [ -s "$T/pid" ] ;;
stop)
    [ -s "$T/pid" ] || exit 0
    # KILL, because a program started while restore.sh ignores signals ignores them too.
    # The real systemd starts it afresh.
    kill -KILL "\$(cat "$T/pid")"
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "\$(cat "$T/pid")" 2>/dev/null && sleep 0.5; done
    : >"$T/pid" ;;
start)
    if [ -e "$T/no-start" ]; then rm "$T/no-start"; exit 1; fi
    if [ -e "$T/no-answer" ]; then rm "$T/no-answer"; exit 0; fi
    set -a; . /etc/airoffice/env; set +a
    cd /opt/airoffice/app/server
    setpriv --reuid=airoffice --regid=airoffice --clear-groups \
        /opt/airoffice/venv/bin/python -m waitress --listen=127.0.0.1:8000 config.wsgi:application \
        >>"$T/app.log" 2>&1 &
    echo \$! >"$T/pid" ;;
esac
END
chmod 755 "$T/bin/systemctl"
chown postgres "$T/pg"
chown airoffice "$T/backups"
as_postgres() { (cd / && runuser -u postgres -- env PGPORT=5599 PGHOST="$T/pg" "$@"); }
# restore.sh uses the ordinary socket folder, which may not exist here.
mkdir -p /var/run/postgresql
chown postgres /var/run/postgresql
as_postgres $PG/initdb -D "$T/pg/data" -A trust >/dev/null
as_postgres $PG/pg_ctl -D "$T/pg/data" -l "$T/pg/log" -w start \
    -o "-p 5599 -c listen_addresses=127.0.0.1 -c unix_socket_directories=$T/pg,/var/run/postgresql" >/dev/null
as_postgres createuser --createdb airoffice
as_postgres psql -Xq -d postgres -v ON_ERROR_STOP=1 -c "ALTER ROLE airoffice SET log_error_verbosity = 'terse'" \
    -c "ALTER ROLE airoffice SET log_min_error_statement = 'panic'"
as_postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 airoffice
manage=/opt/airoffice/app/server/deploy/manage.sh
restore=/opt/airoffice/app/server/deploy/restore.sh
$manage migrate -v0
$manage create_admin admin >/dev/null
sql() { as_postgres psql -XAtq -v ON_ERROR_STOP=1 -d "$1" -c "$2"; }
newest() { find "$T/backups" -name 'office-*.dump' | sort | tail -n 1; }
sql airoffice "INSERT INTO offices_office (name, active, chat_on) VALUES ('Before', true, false)"
sql airoffice "INSERT INTO django_session VALUES ('open', '', now() + interval '1 hour')"
$manage backup "$T/backups"
GOOD=$(newest)
sql airoffice "UPDATE offices_office SET name = 'After'"
systemctl start airoffice

# ---- The checks ----
if runuser -u airoffice -- cat /etc/airoffice/env >/dev/null 2>&1; then
    echo "NOT ok: the service's user can read the settings file"; exit 1
fi
names() { sql postgres "SELECT string_agg(datname, ' ' ORDER BY datname) FROM pg_database WHERE datname NOT IN ('postgres', 'template0', 'template1')"; }
expect() { [ "$2" = "$3" ] && echo "ok: $1" || { echo "NOT ok: $1: expected '$3', got '$2'"; cat "$T/out"; exit 1; }; }
healthy() { curl -s --noproxy '*' --retry 15 --retry-delay 1 --retry-all-errors http://127.0.0.1:8000/health/; }
fails() { # WHAT FILE: it must fail and change nothing
    before=$(names) pid=$(cat "$T/pid")
    if $restore "$2" >"$T/out" 2>&1; then expect "$1" "it worked" "a failure"; fi
    expect "$1: same databases" "$(names)" "$before"
    expect "$1: live data" "$(sql airoffice 'SELECT name FROM offices_office')" "$3"
    expect "$1: service" "$(healthy)" ok
    kill -0 "$(cat "$T/pid")" || expect "$1: service" "another program answered" "the service"
}

size=$(stat -c %s "$GOOD")
head -c $((size - 100)) "$GOOD" >"$T/backups/damaged"
fails "a damaged file" "$T/backups/damaged" After
expect "a damaged file does not stop the service" "$(cat "$T/pid")" "$pid"

as_postgres createdb airoffice_new
fails "a remaining airoffice_new" "$GOOD" After
expect "a remaining airoffice_new does not stop the service" "$(cat "$T/pid")" "$pid"
as_postgres dropdb airoffice_new

# Can be restored without an error, but is not complete. Only restore_check notices.
as_postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 empty
as_postgres pg_restore --no-owner --role=airoffice -d empty <"$GOOD"
sql empty "DELETE FROM offices_user"
sleep 1
USE_DB=empty $manage backup "$T/backups"
as_postgres dropdb empty
fails "a backup without logins" "$(newest)" After

# Passes restore_check, but its rows are refused in airoffice_new.
as_postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 odd
as_postgres pg_restore --no-owner --role=airoffice -d odd <"$GOOD"
sql odd "SET ROLE airoffice;
    CREATE FUNCTION public.fits(text) RETURNS boolean LANGUAGE sql AS 'SELECT true';
    UPDATE offices_office SET name = 'Secret Name';
    ALTER TABLE offices_office ADD CHECK (public.fits(name));
    CREATE OR REPLACE FUNCTION public.fits(text) RETURNS boolean LANGUAGE sql
        AS 'SELECT current_database() <> ''airoffice_new'''"
sleep 1
USE_DB=odd $manage backup "$T/backups"
as_postgres dropdb odd
fails "pg_restore stops half way" "$(newest)" After
expect "pg_restore was really reached" "$(grep -c 'pg_restore stopped' "$T/out")" 1
expect "the row is not shown" "$(cat "$T/out" "$T/pg/log" | grep -c 'Secret Name')" 0

(as_postgres psql -d airoffice -c "SELECT pg_sleep(60)" >/dev/null 2>&1 &)
sleep 1
fails "the live database is in use" "$GOOD" After
sql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE '%pg_sleep(60)%' AND pid <> pg_backend_pid()" >/dev/null

# The first of the two renamings works here and the second does not.
(
    until as_postgres psql -d airoffice_new -c "SELECT 1" >/dev/null 2>&1; do sleep 0.2; done
    as_postgres psql -d airoffice_new -c "SELECT pg_sleep(90)" >/dev/null 2>&1
) &
if $restore "$GOOD" >"$T/out" 2>&1; then expect "the new database is in use" "it worked" "a failure"; fi
expect "the new database is in use: the renaming was reached" "$(grep -c '^ERROR:.*airoffice_new" is being accessed' "$T/out")" 1
expect "the new database is in use: databases" "$(names)" "airoffice airoffice_new"
expect "the new database is in use: live data" "$(sql airoffice 'SELECT name FROM offices_office')" After
expect "the new database is in use: service" "$(healthy)" ok
expect "the new database is in use: how to remove it" "$(grep -c 'sudo -u postgres dropdb airoffice_new' "$T/out")" 1
sql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE '%pg_sleep(90)%' AND pid <> pg_backend_pid()" >/dev/null
sleep 1
as_postgres dropdb airoffice_new

touch "$T/no-start"
fails "the service does not start" "$GOOD" After

touch "$T/no-answer"
fails "the service starts but does not answer" "$GOOD" After

# A change of the tables that stops at a record.
last=$(find /opt/airoffice/app/server/offices/migrations -name '0*.py' | sort | tail -n 1)
cat >/opt/airoffice/app/server/offices/migrations/9999_stops.py <<END
from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("offices", "$(basename "$last" .py)")]
    operations = [migrations.RunSQL("INSERT INTO offices_office (name, active, chat_on) VALUES ('Secret Name', NULL, false)")]
END
fails "migrate stops" "$GOOD" After
expect "migrate stops: the kind of error is shown" "$(grep -c '^django.db.utils.IntegrityError$' "$T/out")" 1
expect "migrate stops: the record is not shown" "$(cat "$T/out" "$T/pg/log" | grep -c 'Secret Name\|DETAIL')" 0
rm /opt/airoffice/app/server/offices/migrations/9999_stops.py

# A backup from before the newest change of the tables.
before_last=$(find /opt/airoffice/app/server/offices/migrations -name '0*.py' | sort | tail -n 2 | head -n 1)
as_postgres createdb --owner=airoffice --template=template0 --encoding=UTF8 --locale=C.UTF-8 older
as_postgres pg_restore --no-owner --role=airoffice -d older <"$GOOD"
sql older "DELETE FROM offices_historyentry WHERE office_id IS NULL" # unknown to older versions
USE_DB=older $manage migrate -v0 offices "$(basename "$before_last" .py)"
if USE_DB=older $manage migrate --check >/dev/null; then expect "the older backup" "up to date" "older"; fi
sleep 1
USE_DB=older $manage backup "$T/backups"
as_postgres dropdb older
$restore "$(newest)" >"$T/out" 2>&1 || expect "an older backup" "a failure" "it works"
if $manage migrate --check >>"$T/out" 2>&1; then state=ready; else state="tables of the older version"; fi
expect "an older backup is brought up to date" "$state" ready
expect "an older backup: live data" "$(sql airoffice 'SELECT name FROM offices_office')" Before
sql airoffice "UPDATE offices_office SET name = 'After'"
sleep 1

mark() { sql airoffice 'SELECT value FROM offices_datamark'; }
for time in first second; do
    before=$(mark)
    $restore "$GOOD" >"$T/out" 2>&1 || expect "the $time restore" "a failure" "it works"
    expect "the $time restore: live data" "$(sql airoffice 'SELECT name FROM offices_office')" Before
    expect "the $time restore: open pages cannot save any more" "$(mark | grep -vc "$before")" 1
    expect "the $time restore: nobody is signed in" "$(sql airoffice 'SELECT count(*) FROM django_session')" 0
    expect "the $time restore: service" "$(healthy)" ok
    old=$(sed -n 's/.*from before is \(.*\)\.$/\1/p' "$T/out")
    expect "the $time restore: the data from before is kept" "$(sql "$old" 'SELECT name FROM offices_office')" After
    sql airoffice "UPDATE offices_office SET name = 'After'"
    sleep 1
done
expect "every old database is kept" "$(names | wc -w)" 4
fails "a damaged file later" "$T/backups/damaged" After
echo "All restore checks passed."
