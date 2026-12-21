#!/usr/bin/env bash
# Called in the backend working directory on a disposable GitHub runner.
set -euo pipefail
[[ "$GITHUB_ACTIONS" == true && "$DB_NAME" == rydon && "$DB_HOST" == 127.0.0.1 ]]
umask 077
temp=$(mktemp -d "$RUNNER_TEMP/restore-XXXXXXXX")
trap 'gpgconf --kill gpg-agent || true; rm -rf -- "$temp"' EXIT
export MEDIA_ROOT="$temp/source-media" BACKUP_ROOT="$temp/backups" MYSQL_OPTIONS="$temp/client.cnf"
export GNUPGHOME="$temp/gnupg" BUILD_SHA="$GITHUB_SHA"
mkdir "$GNUPGHOME" "$BACKUP_ROOT" "$MEDIA_ROOT" "$temp/restored-media"
printf '[client]\nhost=127.0.0.1\nport=3306\nuser=root\npassword=%s\n' "$DB_PASSWORD" > "$MYSQL_OPTIONS"
gpg --batch --pinentry-mode loopback --passphrase '' --quick-generate-key 'Restore fixture <ci@example.invalid>' default default 1d
RECIPIENT=$(gpg --list-keys --with-colons | awk -F: '/^fpr:/ && !first {print $10; first=1}')
export RECIPIENT
RYDON_CI_RECOVERY=seed python manage.py shell < ../.ci/recovery_fixture.py
bash ../ops/backup.sh
snapshot=$(find "$BACKUP_ROOT" -maxdepth 1 -name 'rydon-*' -type d)
bash ../ops/verify-backup.sh "$snapshot"
mysql --defaults-file="$MYSQL_OPTIONS" -e 'CREATE DATABASE rydon_restore_check CHARACTER SET utf8mb4;'
gpg --batch --decrypt "$snapshot/database.sql.gz.gpg" | gzip -dc | mysql --defaults-file="$MYSQL_OPTIONS" rydon_restore_check
gpg --batch --decrypt "$snapshot/media.tar.gz.gpg" | tar -C "$temp/restored-media" -xzf -
diff -r "$MEDIA_ROOT" "$temp/restored-media"
MEDIA_ROOT="$temp/restored-media" DB_NAME=rydon_restore_check RYDON_CI_RECOVERY=verify python manage.py shell < ../.ci/recovery_fixture.py
echo 'corruption test' >> "$snapshot/media.tar.gz.gpg"
if bash ../ops/verify-backup.sh "$snapshot" >/dev/null 2>&1; then
    echo 'Corruption was missed' >&2
    exit 1
fi
echo 'Corrupt backup rejected.'
