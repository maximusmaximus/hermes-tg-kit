#!/usr/bin/env bash
# Generic settings-preserving safe restart & deferred-restart script for Hermes agents.
# Never kills actively running jobs unless --force is passed; writes restart_pending.json instead.
set -euo pipefail

STATE_DIR="${HERMES_TG_KIT_HOME:-$HOME/.hermes-tg-kit}"
SERVICE_NAME="${HERMES_GATEWAY_SERVICE:-hermes-gateway.service}"
APP_NAME="${HERMES_APP_NAME:-agent}"
PREFIX="${HERMES_CB_PREFIX:-htk}"
SCRIPT_DIR="${HERMES_SCRIPT_DIR:-}"
PY_BIN="${HERMES_PYTHON:-$(command -v python3)}"
PENDING_FILE="$STATE_DIR/restart_pending.json"
LOCK_FILE="$STATE_DIR/.restart.lock"

DRY_RUN=0
FORCE=0
REASON="manual_or_update"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --force) FORCE=1; shift ;;
    --reason) REASON="$2"; shift 2 ;;
    --state-dir) STATE_DIR="$2"; PENDING_FILE="$STATE_DIR/restart_pending.json"; LOCK_FILE="$STATE_DIR/.restart.lock"; shift 2 ;;
    --service) SERVICE_NAME="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 1 ;;
  esac
done

mkdir -p "$STATE_DIR"
chmod 700 "$STATE_DIR" 2>/dev/null || true

exec 9>"$LOCK_FILE"
if ! flock -w 10 9; then
  echo '{"ok": false, "error": "Another safe restart is already running."}'
  exit 1
fi

ACTIVE_COUNT="$("$PY_BIN" -m hermes_tg_kit --app "$APP_NAME" --prefix "$PREFIX" --state-dir "$STATE_DIR" jobs is-busy 2>/dev/null || echo 0)"
case "$ACTIVE_COUNT" in ''|*[!0-9]*) ACTIVE_COUNT=0 ;; esac

if [ "$DRY_RUN" -eq 1 ]; then
  "$PY_BIN" -c 'import json,sys; print(json.dumps({"ok":True,"dry_run":True,"active_count":int(sys.argv[1]),"would_defer":int(sys.argv[1])>0 and sys.argv[2]!="1","reason":sys.argv[3]}, indent=2))' "$ACTIVE_COUNT" "$FORCE" "$REASON"
  exit 0
fi

if [ "$ACTIVE_COUNT" -gt 0 ] && [ "$FORCE" -eq 0 ]; then
  "$PY_BIN" - "$PENDING_FILE" "$REASON" "$ACTIVE_COUNT" << 'PYEOF'
import json, pathlib, sys, time
rec = {"requested_at": int(time.time()), "reason": sys.argv[2], "active_count": int(sys.argv[3])}
pathlib.Path(sys.argv[1]).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"ok": True, "deferred": True, **rec}, indent=2))
PYEOF
  exit 0
fi

systemctl --user restart "$SERVICE_NAME"
STATE="unknown"
ACTIVE_OK=0
for _ in 1 2 3 4 5 6 7 8 9 10; do
  STATE="$(systemctl --user is-active "$SERVICE_NAME" 2>/dev/null || true)"
  if [ "$STATE" = "active" ]; then
    ACTIVE_OK=1
    break
  fi
  sleep 2
done

if [ "$ACTIVE_OK" -ne 1 ]; then
  "$PY_BIN" -c 'import json,sys; print(json.dumps({"ok":False,"restarted":True,"service_state":sys.argv[1],"error":"Service failed to reach active state"}, indent=2))' "$STATE" >&2
  exit 2
fi

rm -f "$PENDING_FILE"

RESUME_JSON='{"ok": true, "resumed_count": 0}'
if [ -n "$SCRIPT_DIR" ] && [ -d "$SCRIPT_DIR" ]; then
  RESUME_JSON="$("$PY_BIN" -m hermes_tg_kit --app "$APP_NAME" --prefix "$PREFIX" --state-dir "$STATE_DIR" resume run --script-dir "$SCRIPT_DIR")"
fi

"$PY_BIN" -c 'import json,sys; print(json.dumps({"ok":sys.argv[1]=="active","restarted":True,"service_state":sys.argv[1],"resume":json.loads(sys.argv[2])}, indent=2))' "$STATE" "$RESUME_JSON"
