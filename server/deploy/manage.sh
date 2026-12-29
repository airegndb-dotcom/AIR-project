#!/bin/sh
# Runs manage.py with the settings and the user of the service. Use with sudo.
set -eu
set -a
. /etc/airoffice/env
set +a
cd /opt/airoffice/app/server
exec runuser -u airoffice -- /opt/airoffice/venv/bin/python manage.py "$@"
