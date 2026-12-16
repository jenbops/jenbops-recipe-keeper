#!/bin/bash
# Local nightly backup: dump the live database to ~/recipe-backups, keep 30 days (never fewer than the newest 5)
set -euo pipefail
# launchd runs with a minimal PATH, so add where Docker's command lives
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# the live Compose project (never the dev folder's own project); same name as the live volume prefix
LIVE_PROJECT="${LIVE_PROJECT:-jenbops-recipe-keeper}"
dc() { docker compose -p "$LIVE_PROJECT" "$@"; }
DEST="${BACKUP_DIR:-$HOME/recipe-backups}"
KEEP_DAYS=30
KEEP_MIN=5

mkdir -p "$DEST"
cd "$REPO"
STAMP=$(date +%Y%m%dT%H%M%S)
OUT="$DEST/recipes-$STAMP.sql.gz"

# dump -> compress into a temporary file first
dc exec -T db pg_dump -U recipes -d recipes | gzip > "$OUT.tmp"

# an empty dump compresses to a tiny file; refuse to keep it
if [ "$(stat -f%z "$OUT.tmp")" -lt 200 ]; then
  rm -f "$OUT.tmp"
  echo "backup too small, discarded" >&2
  exit 1
fi
mv "$OUT.tmp" "$OUT"

# delete backups older than KEEP_DAYS, but always keep the newest KEEP_MIN (so a long gap
# in backups can never empty the folder)
ls -1t "$DEST"/recipes-*.sql.gz | tail -n +$((KEEP_MIN + 1)) | while read -r f; do
  [ -n "$(find "$f" -mtime +$KEEP_DAYS -print)" ] && rm -f "$f"
done || true
echo "backup ok: $OUT"