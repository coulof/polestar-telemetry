#!/usr/bin/env bash
# Nightly backup of the telemetry database from the collector container, on the host.
# Uses SQLite's online backup (safe while the collector writes), gzips it and keeps the newest KEEP copies.
# The copies contain the VIN and positions: the folder is 700 and the files 600. Usage: backup.sh [DEST_DIR]
set -euo pipefail
. "$(dirname "$0")/notify.sh"
C="${COLLECTOR:-polestar-telemetry_collector_1}"
DEST="${1:-${BACKUP_DIR:-$HOME/polestar-backups}}"
KEEP="${KEEP:-14}"

trap 'notify "Polestar backup failed" "the nightly database backup failed (exit $?)"' ERR
trap 'podman exec "$C" rm -f /tmp/backup.db >/dev/null 2>&1 || true' EXIT
umask 077
mkdir -p "$DEST"
out="$DEST/telemetry-$(date +%Y%m%d-%H%M).db"
podman exec "$C" python -c "
import os, sqlite3; os.umask(0o077)
s = sqlite3.connect('/data/telemetry.db'); d = sqlite3.connect('/tmp/backup.db'); s.backup(d); d.close(); s.close()"
podman cp "$C:/tmp/backup.db" "$out"
gzip -f "$out"
chmod 600 "$out.gz"        # podman cp keeps the container file mode, so set it explicitly
while IFS= read -r old; do rm -- "$old"; done < <(ls -1t "$DEST"/telemetry-*.db.gz | tail -n +"$((KEEP + 1))")
shopt -s nullglob; kept=("$DEST"/telemetry-*.db.gz)
echo "backup written: $out.gz (${#kept[@]} kept)"
