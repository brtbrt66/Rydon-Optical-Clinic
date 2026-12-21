#!/usr/bin/env bash
# Run from a trusted backup host with read-only catalog access and a MySQL client.
set -euo pipefail
umask 077
: "${MYSQL_OPTIONS:?private client options file required}" "${DB_NAME:?schema required}"
: "${MEDIA_ROOT:?catalog root required}" "${BACKUP_ROOT:?private backup destination required}"
: "${RECIPIENT:?trusted GPG fingerprint required}" "${BUILD_SHA:?source commit required}"
[[ "$DB_NAME" =~ ^[a-zA-Z0-9_]+$ && "$RECIPIENT" =~ ^[0-9a-fA-F]{40,64}$ && "$BUILD_SHA" =~ ^[a-fA-F0-9]{7,64}$ ]]
[[ -r "$MYSQL_OPTIONS" && -d "$MEDIA_ROOT" && -d "$BACKUP_ROOT" ]]
media=$(realpath "$MEDIA_ROOT")
dest=$(realpath "$BACKUP_ROOT")
[[ "$media" != / && "$dest/" != "$media/"* && "$dest/" != "$(pwd)/"* ]]
work=$(mktemp -d "$dest/.partial-XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
encrypt() { gpg --batch --no-tty --no-encrypt-to --recipient "$RECIPIENT" --encrypt --output "$work/$1.gpg"; }
mysqldump --defaults-file="$MYSQL_OPTIONS" --single-transaction --quick --routines --triggers \
  --no-tablespaces --set-gtid-purged=OFF "$DB_NAME" | gzip -c | encrypt database.sql.gz
tar -C "$media" -czf - . | encrypt media.tar.gz
date_utc=$(date -u +%Y%m%dT%H%M%SZ)
printf 'UTC=%s\nBUILD_SHA=%s\n' "$date_utc" "$BUILD_SHA" > "$work/metadata"
(cd "$work" && sha256sum database.sql.gz.gpg media.tar.gz.gpg metadata > SHA256SUMS)
mv -T "$work" "$dest/rydon-$date_utc"
trap - EXIT
printf 'Completed %s\n' "$date_utc"
