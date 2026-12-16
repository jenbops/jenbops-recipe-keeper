#!/bin/bash
# Deploy a release tag to the LIVE site. Run from ~/recipe-live (GitHub Actions does this, or by hand):
#   ./scripts/deploy.sh v1.16
# Steps: check the tag -> record counts -> back up -> check out the tag -> migrate -> rebuild ->
# health check and compare counts -> if anything fails, roll back to the previous tag.
# Never runs `down -v`, never touches the data volume. Secrets are never printed.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

# Everything lives in main() and is called on the LAST line: bash reads scripts as it runs, and this
# script switches the checkout to a newer version of itself half way through.
main() {
  cd "$(dirname "$0")/.."
  local TAG="${1:-}"
  local LIVE_PROJECT="${LIVE_PROJECT:-jenbops-recipe-keeper}"
  local PORT="${WEB_PORT:-8000}"
  dc() { docker compose -p "$LIVE_PROJECT" "$@"; }

  # only plain release tags like v1.16; anything else (including shell tricks) is refused
  [[ "$TAG" =~ ^v[0-9]+\.[0-9]+$ ]] || { echo "Usage: deploy.sh vX.Y (got '$TAG')" >&2; exit 2; }
  [ -z "$(git status --porcelain)" ] || { echo "This checkout has local changes; refusing." >&2; exit 1; }

  git fetch --quiet --tags origin main
  git rev-parse -q --verify "refs/tags/$TAG^{commit}" >/dev/null || { echo "No tag $TAG." >&2; exit 1; }
  # the tag must be on main, so an unreviewed branch can never be deployed
  git merge-base --is-ancestor "$TAG" origin/main || { echo "$TAG is not on main; refusing." >&2; exit 1; }

  local PREVIOUS; PREVIOUS=$(git describe --tags --exact-match 2>/dev/null) || { echo "Checkout is not on a tag; refusing." >&2; exit 1; }
  echo "Deploying $TAG (currently $PREVIOUS)"

  # counts: recipes|ingredients|steps|photos|tags
  counts() {
    dc exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT (SELECT count(*) FROM recipes)||chr(124)||(SELECT count(*) FROM ingredients)||chr(124)||(SELECT count(*) FROM recipe_steps)||chr(124)||(SELECT count(*) FROM recipe_photos)||chr(124)||(SELECT count(*) FROM tags)"'
  }
  # fails if any count went DOWN (a user adding a recipe during the deploy is fine)
  not_lower() {
    local IFS='|'; local -a before=($1) after=($2); local i
    for i in 0 1 2 3 4; do [ "${after[$i]:-0}" -ge "${before[$i]}" ] || return 1; done
  }
  healthy() {
    local i
    for i in $(seq 1 30); do
      [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/health")" = "200" ] && return 0
      sleep 2
    done
    return 1
  }

  local BEFORE; BEFORE=$(counts) || { echo "Cannot read the database; refusing to deploy." >&2; exit 1; }
  [ "${BEFORE%%|*}" -gt 0 ] || echo "WARNING: the live database has 0 recipes right now."
  echo "Counts before (recipes|ingredients|steps|photos|tags): $BEFORE"

  # back up first, and prove the file can be read
  local OUT; OUT=$(./scripts/backup-local.sh); echo "$OUT"
  local FILE; FILE=$(printf '%s\n' "$OUT" | sed -n 's/^backup ok: //p' | tail -1)
  [ -n "$FILE" ] && gunzip -t "$FILE" || { echo "Backup failed or unreadable; nothing was changed." >&2; exit 1; }

  rollback() {
    echo "DEPLOY FAILED: going back to $PREVIOUS" >&2
    git checkout --quiet "$PREVIOUS" && ./scripts/live-up.sh >/dev/null && healthy \
      && echo "Rolled back to $PREVIOUS; counts now: $(counts)" >&2 \
      || echo "ROLLBACK ALSO FAILED. Restore by hand from $FILE (see README)." >&2
    echo "If a migration ran, it was NOT undone; check db/migrations before trusting the old code." >&2
    exit 1
  }

  git checkout --quiet "$TAG"
  ./scripts/migrate.sh || rollback
  ./scripts/live-up.sh || rollback
  healthy || { echo "Health check failed." >&2; rollback; }

  local AFTER; AFTER=$(counts) || rollback
  echo "Counts after:  $AFTER"
  not_lower "$BEFORE" "$AFTER" || { echo "Counts went DOWN. Rolling back the code; the data may need a restore from $FILE." >&2; rollback; }

  echo "Deployed $TAG. Backup: $FILE"
}
main "$@"
exit
