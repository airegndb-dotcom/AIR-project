#!/bin/sh
# Runs manage.py with the settings and the user of the service. Use with sudo.
# USE_DB=name works on another database than the live one (restore.sh needs it).
set -eu
set -a
. /etc/airoffice/env
APP_DB_NAME=${USE_DB:-$APP_DB_NAME}
set +a
cd /opt/airoffice/app/server
exec runuser -u airoffice -- /opt/airoffice/venv/bin/python manage.py "$@"
