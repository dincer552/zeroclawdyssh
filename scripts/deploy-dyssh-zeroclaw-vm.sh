#!/usr/bin/env bash
set -Eeuo pipefail
fail(){ echo "DEPLOY FAILED: $*" >&2; exit 1; }
[[ "$(id -u)" -ne 0 ]] || fail "Run as the normal ZeroClaw user, not root."
command -v curl >/dev/null || fail "curl is required."
command -v sudo >/dev/null || fail "sudo is required."

RAW="https://raw.githubusercontent.com/dincer552/zeroclawdyssh/cleanup/remove-legacy-bridge/scripts"
echo "[1/2] Removing the retired A2A bridge and updater..."
curl -fsSL "$RAW/migrate-native-websocket.sh" | bash

echo "[2/2] Installing ZeroClaw status/restart control..."
curl -fsSL "https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/install-agent-controls.sh" | bash

CONTROL="/usr/local/libexec/dyssh-zeroclaw-agent-control.py"
[[ -x "$CONTROL" ]] || fail "Agent-control helper was not installed."
STATUS_JSON="$(python3 "$CONTROL" status)"
python3 - "$STATUS_JSON" <<'PY'
import json,sys
s=json.loads(sys.argv[1])
if not s.get("ok"): raise SystemExit("Status check failed: "+str(s.get("error","unknown")))
if not s.get("zeroclaw_service_loaded") or not s.get("zeroclaw_service_active"):
    raise SystemExit("ZeroClaw service is not active.")
print("ZeroClaw:",s.get("zeroclaw_version","unknown"))
print("Service:",s.get("zeroclaw_service_state","unknown"))
PY
echo "Native ZeroClaw WebSocket migration complete. No Python bridge is installed."
