#!/usr/bin/env bash
# Read-only pre-push check. Changes nothing. Run from anywhere inside the repo:
#     bash scripts/verify.sh
# It prints READY TO PUSH only if every check passes.
set -u
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
fail=0
ok()  { echo "  ok    $1"; }
bad() { echo "  FAIL  $1"; fail=1; }

INIT="$ROOT/packages/tracetune-py/src/tracetune/__init__.py"
VER="$(sed -n 's/^__version__ *= *"\([0-9][0-9.]*\)".*/\1/p' "$INIT" 2>/dev/null | head -1)"
if [ -n "$VER" ]; then ok "version line in __init__.py: $VER"; else bad "__version__ line is MISSING in $INIT (it must contain: __version__ = \"0.1.6\")"; fi

TOP="$(grep -m1 -oE '^## \[[0-9]+\.[0-9]+\.[0-9]+\]' "$ROOT/CHANGELOG.md" 2>/dev/null | tr -d '#[] ')"
if [ -n "$VER" ] && [ "$VER" = "$TOP" ]; then ok "CHANGELOG top release matches ($TOP)"; else bad "CHANGELOG top release ($TOP) does not match __version__ ($VER)"; fi

grep -q 'node-version: "22"' "$ROOT/.github/workflows/ci.yml" && ok "ci.yml uses Node 22" || bad "ci.yml is not on Node 22 (Astro needs it)"
grep -q 'node-version: 22' "$ROOT/.github/workflows/pages.yml" && ok "pages.yml uses Node 22" || bad "pages.yml is not on Node 22"

if command -v node >/dev/null 2>&1; then
  if (cd "$ROOT/apps/web" && node scripts/sync-version.mjs >/dev/null 2>&1); then ok "website version sync works"; else bad "website version sync fails (this is what broke CI)"; fi
else
  echo "  skip  website check (node not installed)"
fi

echo "  ...   running the Python tests"
OUT="$(cd "$ROOT/packages/tracetune-py" && PYTHONPATH=src python3 -m unittest discover -s tests 2>&1 | tail -4)"
if echo "$OUT" | grep -q "^OK"; then ok "$(echo "$OUT" | grep -m1 '^Ran')"; else bad "Python tests failed:"; echo "$OUT" | sed 's/^/        /'; fi

echo
if [ "$fail" = 0 ]; then echo "READY TO PUSH"; else echo "NOT READY: fix the FAIL lines above, then run this again. Do not push yet."; exit 1; fi
