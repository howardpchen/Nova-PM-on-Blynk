#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"

ENV_FILE="${ENV_FILE:-$PROJECT_DIR/.env}"
LOCK_FILE="${LOCK_FILE:-/tmp/sds011-blynk-update.lock}"
LOG_FILE="${LOG_FILE:-$PROJECT_DIR/logs/sds011-blynk.log}"
PYTHON_BIN="${PYTHON_BIN:-python3}"

mkdir -p "$(dirname -- "$LOG_FILE")"

if [[ -f "$ENV_FILE" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
fi

{
  printf '[%s] ' "$(date --iso-8601=seconds)"
  flock -n 9 || {
    echo "previous update still running; skipped"
    exit 0
  }
  "$PYTHON_BIN" "$PROJECT_DIR/scripts/sds011_read.py" --count 1 --blynk-only --blynk-verbose
} 9>"$LOCK_FILE" >>"$LOG_FILE" 2>&1
