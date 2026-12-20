#!/usr/bin/env bash
# Generate actual resolver output. Publish only complete locks for each ecosystem.
set -euo pipefail
cd "$(dirname "$0")/.."
mode=${1:-all}
case "$mode" in all|--python|--frontend) ;; *) echo 'Usage: resolve_locks.sh [--python|--frontend]' >&2; exit 2;; esac
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
resolve_python() {
  command -v uv >/dev/null || { echo 'Install uv (CI pins 0.10.0)' >&2; return 2; }
  cp backend/requirements.txt backend/requirements-dev.txt "$work/"
  uv pip compile "$work/requirements.txt" --python-version 3.12 --universal --generate-hashes --no-header -o "$work/requirements.lock.txt" || return
  uv pip compile "$work/requirements-dev.txt" --constraint "$work/requirements.lock.txt" --python-version 3.12 --universal --generate-hashes --no-header -o "$work/requirements-dev.lock.txt" || return
  cp "$work/requirements.lock.txt" backend/requirements.lock.txt
  cp "$work/requirements-dev.lock.txt" backend/requirements-dev.lock.txt
  printf 'Resolved both Python locks.\n'
}
resolve_frontend() {
  command -v npm >/dev/null || return 2
  mkdir "$work/frontend"; cp frontend/package.json "$work/frontend/"
  (cd "$work/frontend" && npm install --package-lock-only --ignore-scripts --no-audit --no-fund --fetch-retries=1 --fetch-timeout=30000) || return
  cp "$work/frontend/package-lock.json" frontend/package-lock.json
  printf 'Resolved npm lock.\n'
}
case "$mode" in
  --python) resolve_python;;
  --frontend) resolve_frontend;;
  all) python_status=0; npm_status=0; resolve_python || python_status=$?; resolve_frontend || npm_status=$?; (( python_status == 0 && npm_status == 0 ));;
esac
