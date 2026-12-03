#!/usr/bin/env bash
# Update links after moving the repository to a GitHub organization.
#
#   bash scripts/rename-org.sh NEW_OWNER            show what would change (changes nothing)
#   bash scripts/rename-org.sh NEW_OWNER --apply    make the changes
#
# It rewrites only two patterns: github.com/OLD/... and OLD.github.io. Anything else that
# mentions the old name is listed at the end so you can review it by hand.
set -eu
OLD="mishraxharshit"
NEW="${1:-}"
MODE="${2:-}"
[ -n "$NEW" ] || { echo "usage: bash scripts/rename-org.sh NEW_OWNER [--apply]"; exit 1; }
case "$NEW" in *[!A-Za-z0-9-]*|-*|*-) echo "STOP: '$NEW' is not a valid GitHub name"; exit 1;; esac
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
EXCL=(--exclude-dir=.git --exclude-dir=node_modules --exclude-dir=.astro --exclude-dir=dist --exclude=package-lock.json)

FILES="$(grep -rIl "${EXCL[@]}" -e "github.com/$OLD" -e "$OLD.github.io" . || true)"
[ -n "$FILES" ] || { echo "nothing to change: no links to $OLD found"; exit 0; }
echo "files with links to change:"; echo "$FILES" | sed 's/^/  /'

if [ "$MODE" != "--apply" ]; then
  echo; echo "dry run only. Re-run with --apply to change them."; exit 0
fi

echo "$FILES" | while IFS= read -r f; do
  sed -i "s#github.com/$OLD#github.com/$NEW#g; s#$OLD\.github\.io#$NEW.github.io#g" "$f"
done
echo; echo "done. Remaining mentions of the old name (review by hand):"
grep -rIn "${EXCL[@]}" -e "$OLD" . | sed 's/^/  /' || echo "  none"
echo; echo "next: bash scripts/verify.sh, then commit on a branch and open a pull request."
