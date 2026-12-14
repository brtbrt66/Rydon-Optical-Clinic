"""Runs inside the disposable CI web container, never against a public clinic."""
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

base = 'http://127.0.0.1:8000'
for attempt in range(60):
    try:
        with urllib.request.urlopen(base+'/api/health/', timeout=2) as response:
            assert response.status == 200
            assert json.load(response) == {'status':'ok'}
            break
    except (OSError, AssertionError):
        if attempt == 59:
            raise
        time.sleep(1)

assert Path('/proc/1/status').read_text().split('Uid:')[1].split()[0] == '10001'
health = urllib.request.Request(base+'/api/health/', headers={'Host':'healthcheck.railway.app'})
with urllib.request.urlopen(health, timeout=5) as response:
    assert response.status == 200

for path, marker in [('/', b'Rydon'), ('/static/clinic/design/assets/rydon-logo.webp', b'RIFF'), ('/media/persistence-check.png', b'\x89PNG')]:
    request = urllib.request.Request(base+path, headers={'X-Forwarded-Proto':'https'})
    with urllib.request.urlopen(request, timeout=5) as response:
        assert response.status == 200 and marker in response.read()
        assert response.headers['X-Content-Type-Options'] == 'nosniff'

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

opener = urllib.request.build_opener(NoRedirect)
try:
    opener.open(base+'/', timeout=5)
    raise AssertionError('HTTP homepage must redirect to HTTPS.')
except urllib.error.HTTPError as exc:
    assert exc.code in [301,302] and exc.headers['Location'].startswith('https://')

try:
    opener.open(urllib.request.Request(base+'/clinic/reports/', headers={'X-Forwarded-Proto':'https'}), timeout=5)
    raise AssertionError('Private reports must require authentication.')
except urllib.error.HTTPError as exc:
    assert exc.code == 302 and exc.headers['Location'] == '/clinic/login/'
    assert 'max-age=31536000' in exc.headers['Strict-Transport-Security']
    assert exc.headers['X-Frame-Options'] == 'DENY'

print('Production web probe passed: MySQL readiness, unprivileged server, HTTPS redirect, private-page gate, static assets and persistent catalog image.')
