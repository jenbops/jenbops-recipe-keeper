#!/bin/bash
# Copy the local database backups to an external drive. Safe to run any time:
# if the drive is not plugged in it says so and exits quietly (status 0).
#   ./scripts/backup-offmac.sh
# The drive folder defaults to /Volumes/ESSD_MacbookProBackups/recipe-backups; override with OFFMAC_DIR.
# Copies never delete anything on the drive (old off-Mac backups stay until you remove them).
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

SRC="${BACKUP_DIR:-$HOME/recipe-backups}"
OFFMAC_DIR="${OFFMAC_DIR:-/Volumes/ESSD_MacbookProBackups/recipe-backups}"
VOLUME=$(echo "$OFFMAC_DIR" | cut -d/ -f1-3)       # /Volumes/<drive name>

case "$OFFMAC_DIR" in
  /Volumes/*) [ -d "$VOLUME" ] || { echo "$(date '+%F %T') drive not connected ($VOLUME): skipped"; exit 0; } ;;
esac

mkdir -p "$OFFMAC_DIR" || { echo "Cannot write to $OFFMAC_DIR (macOS may need Full Disk Access for this job)" >&2; exit 1; }
rsync -a --include='recipes-*.sql.gz' --exclude='*' "$SRC"/ "$OFFMAC_DIR"/

# prove the newest copy is intact and matches the original
NEWEST=$(ls -1t "$SRC"/recipes-*.sql.gz | head -1)
COPY="$OFFMAC_DIR/$(basename "$NEWEST")"
gunzip -t "$COPY"
cmp -s "$NEWEST" "$COPY" || { echo "copy differs from the original: $COPY" >&2; exit 1; }
echo "$(date '+%F %T') off-Mac copy ok: $COPY ($(ls -1 "$OFFMAC_DIR"/recipes-*.sql.gz | wc -l | tr -d ' ') files on the drive)"
