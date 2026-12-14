#!/bin/sh
set -eu
if [ "${DJANGO_DEBUG:-}" != "0" ] || [ "${DB_ENGINE:-}" != "mysql" ]; then
  echo "Production startup requires DJANGO_DEBUG=0 and DB_ENGINE=mysql." >&2
  exit 1
fi
python manage.py migrate --noinput
python manage.py cleanup_auth_windows
exec python serve.py
