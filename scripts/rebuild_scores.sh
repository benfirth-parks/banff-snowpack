#!/usr/bin/env bash
# One command from the raw files to the main model's scores, checked against the stored ones (ADR-760).
#   bash scripts/rebuild_scores.sh                    # in a fresh clone
#   bash scripts/rebuild_scores.sh --into DIR         # from a clone already in use: makes a fresh copy of this commit in
#                                                     # DIR and rebuilds there, so nothing built earlier is reused
#   ... --era5-from-mirror | --workers N              # passed on to `snowagent lab rebuild-scores`
# Exit 0 only when every score is exactly the same. The report is data/rebuild/report.md in the rebuilt folder.
# Needs Python 3.11+ and a C compiler (optional: without one the model runs slower, same numbers). The pit files come
# from the private store (SNOWAGENT_PITS_STORE) or, without it, from the clone's own history. SNOWPACK is not needed.
# Research and decision support only, not an avalanche forecast.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "${1:-}" = --into ]; then
  DIR=${2:?usage: $0 [--into DIR] [options]}
  shift 2
  [ ! -e "$DIR" ] || { echo "error: $DIR exists; give a new folder" >&2; exit 2; }
  [ -z "$(git status --porcelain --untracked-files=no)" ] || echo "note: uncommitted changes here are not in the copy"
  git clone --quiet --no-checkout . "$DIR"
  URL=$(git remote get-url origin 2>/dev/null || true)
  [ -z "$URL" ] || git -C "$DIR" remote set-url origin "$URL"
  git -C "$DIR" checkout --quiet --detach "$(git rev-parse HEAD)"
  exec bash "$DIR/scripts/rebuild_scores.sh" "$@"
fi
PY=${PYTHON:-}
if [ -z "$PY" ]; then
  for c in python3.13 python3.12 python3.11 python3; do
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
      PY=$c; break
    fi
  done
fi
[ -n "$PY" ] || { echo "error: Python 3.11 or newer not found" >&2; exit 2; }
echo "0/4 Python packages, the versions the stored scores were made with"
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q -e ".[lab]" -c config/rebuild_requirements.txt
exec .venv/bin/snowagent lab rebuild-scores "$@"
