#!/bin/sh
set -eu
python manage.py migrate --noinput
python manage.py cleanup_auth_windows
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 2 --timeout 60 --access-logfile - --error-logfile - --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}"
