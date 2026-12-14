"""Prepare the mounted image directory, then run every web process unprivileged."""
import os
from pathlib import Path

root = Path(os.environ.get('MEDIA_ROOT', '/data/media'))
root.mkdir(parents=True, exist_ok=True)
if os.getuid() == 0:
    os.chown(root, 10001, 10001)
    os.setgroups([])
    os.setgid(10001)
    os.setuid(10001)

os.execvp('gunicorn', [
    'gunicorn', 'config.wsgi:application', '--bind', '0.0.0.0:' + os.environ.get('PORT', '8000'),
    '--workers', '2', '--timeout', '60', '--access-logfile', '-', '--error-logfile', '-',
    '--forwarded-allow-ips', os.environ.get('FORWARDED_ALLOW_IPS', '127.0.0.1'),
])
