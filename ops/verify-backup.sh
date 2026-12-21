#!/usr/bin/env bash
# Verify on an isolated recovery host with the recovery key. No database writes.
set -euo pipefail
cd "${1:?supply a trusted backup directory}"
sha256sum --check SHA256SUMS
gpg --batch --decrypt database.sql.gz.gpg | gzip -t
gpg --batch --decrypt media.tar.gz.gpg | tar -tzf - >/dev/null
printf 'Checksums and compressed streams verified. Perform the isolated restore drill next.\n'
