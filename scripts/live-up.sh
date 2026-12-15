#!/bin/bash
# Start or update the LIVE site. Run it from the live checkout (~/recipe-live), never the dev folder.
#   ./scripts/live-up.sh            build and start db, web and the tunnel
# It refuses to run unless this checkout sits exactly on a release tag (v1.x) with no
# local edits, so the live site only ever runs released code.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

cd "$(dirname "$0")/.."
LIVE_PROJECT="${LIVE_PROJECT:-jenbops-recipe-keeper}"   # must match the existing project, or the data volume is not found

TAG=$(git describe --exact-match --tags HEAD 2>/dev/null) || { echo "Not on a release tag. Run: git fetch --tags && git checkout vX.Y" >&2; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "This checkout has local changes; the live site must run clean released code." >&2; exit 1; }
for f in .env .env.prod; do
  [ -f "$f" ] || { echo "Missing $f (see .env.example and .env.prod.example)." >&2; exit 1; }
  [ "$(stat -f%Lp "$f")" = "600" ] || { echo "$f must be mode 600: chmod 600 $f" >&2; exit 1; }
done

echo "Starting live site $TAG as project $LIVE_PROJECT from $PWD"
docker compose -p "$LIVE_PROJECT" --profile prod up -d --build
docker compose -p "$LIVE_PROJECT" --profile prod ps
