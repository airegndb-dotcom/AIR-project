#!/bin/sh
# Puts a backup in place of the live database: sudo deploy/restore.sh FILE
# The backup is restored beside the live database, which is only renamed at the end.
# If anything fails, the live database and the service stay as they were.
set -eu

[ $# = 1 ] || { echo "Use: sudo deploy/restore.sh FILE" >&2; exit 2; }
[ "$(id -u)" = 0 ] || { echo "Run this with sudo." >&2; exit 2; }
FILE=$(realpath -e -- "$1")
MANAGE=/opt/airoffice/app/server/deploy/manage.sh
. /etc/airoffice/env # not exported, so the programs below do not get the passwords
LIVE=$APP_DB_NAME
NEW=${LIVE}_new
OLD=${LIVE}_old_$(date +%Y%m%d_%H%M%S)
cd /

exec 9>/run/airoffice-restore.lock
flock -n 9 || { echo "Another restore is running." >&2; exit 1; }

postgres() {
    # Without these options an error would write the text of a record to PostgreSQL's log.
    runuser -u postgres -- env PGPORT="${APP_DB_PORT:-5432}" \
        PGOPTIONS="-c log_error_verbosity=terse -c log_min_error_statement=panic" "$@"
}
exists() {
    # Fails, and so stops the script, when PostgreSQL does not answer.
    found=$(postgres psql -XAtq -d postgres -c "SELECT count(*) FROM pg_database WHERE datname = '$1'")
}
rename() { # FROM TO FROM TO: both or neither
    postgres psql -Xq -d postgres -v ON_ERROR_STOP=1 --single-transaction \
        -c "ALTER DATABASE \"$1\" RENAME TO \"$2\"" -c "ALTER DATABASE \"$3\" RENAME TO \"$4\""
}

made=no
stopped=no
undo() {
    trap - EXIT
    trap '' INT TERM HUP
    set +e
    echo "The restore failed. Putting everything back." >&2
    if [ "$stopped" != no ]; then
        if ! exists "$OLD"; then
            echo "PostgreSQL does not answer, so nothing could be put back. When it runs again, look at" >&2
            echo "the databases with: sudo -u postgres psql -l" >&2
            echo "$LIVE is always a complete database, because the renaming happens in one step." >&2
            echo "If there is $OLD, the restore was finished. If $NEW remains, remove it with" >&2
            echo "  sudo -u postgres dropdb $NEW" >&2
            echo "and start again. Start the site with: sudo systemctl start airoffice" >&2
            exit 1
        fi
        if [ "$found" = 1 ]; then
            systemctl stop airoffice
            if ! rename "$LIVE" "$NEW" "$OLD" "$LIVE"; then
                echo "The databases could not be renamed back. $LIVE has the restored data and is" >&2
                echo "complete. The data from before is in $OLD. The site is stopped. Start it" >&2
                echo "with the restored data: sudo systemctl start airoffice" >&2
                exit 1
            fi
        fi
    fi
    [ "$made" = no ] || postgres dropdb --if-exists "$NEW" ||
        echo "$NEW remains. Remove it with: sudo -u postgres dropdb $NEW" >&2
    if [ "$stopped" = active ]; then
        systemctl start airoffice || echo "The service did not start again." >&2
    fi
    echo "The live database is the same as before." >&2
    exit 1
}
trap undo EXIT
trap 'exit 1' INT TERM HUP

exists "$NEW"
if [ "$found" != 0 ]; then
    echo "$NEW remains from a restore that was stopped. The site does not use it. Remove it with" >&2
    echo "  sudo -u postgres dropdb $NEW" >&2
    echo "and start again." >&2
    exit 1
fi
"$MANAGE" restore_check "$FILE"

echo "Restoring into $NEW. The service still runs."
made=yes
postgres createdb --owner="$APP_DB_USER" --template=template0 --encoding=UTF8 --locale=C.UTF-8 "$NEW"
# Its own message can quote a record, so it is not shown.
if ! postgres pg_restore --exit-on-error --no-owner --no-privileges \
    --role="$APP_DB_USER" --dbname="$NEW" <"$FILE" 2>/dev/null; then
    echo "pg_restore stopped before the end." >&2
    exit 1
fi
USE_DB=$NEW "$MANAGE" migrate --noinput
# A page that is open now must not take newer entries for the ones it knows.
USE_DB=$NEW "$MANAGE" mark_restored

if systemctl is-active --quiet airoffice; then stopped=active; else stopped=inactive; fi
systemctl stop airoffice
rename "$LIVE" "$OLD" "$NEW" "$LIVE"
systemctl start airoffice
curl -fsS --noproxy '*' --max-time 10 --retry 15 --retry-delay 1 --retry-all-errors \
    http://127.0.0.1:8000/health/ >/dev/null

trap - EXIT INT TERM HUP
echo "Done. The site uses the restored data. The database from before is $OLD."
echo "Passwords and closed logins are those of the backup: check them in the admin portal."
