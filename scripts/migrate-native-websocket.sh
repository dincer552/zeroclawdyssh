#!/usr/bin/env bash
set -Eeuo pipefail

# Run once after the native-WebSocket DYSSH APK has connected successfully.
# Removes only the retired A2A bridge/updater. ZeroClaw config, provider keys,
# memory, workspace, SQLite sessions, ops/worker prompts and systemd service remain.

fail() { echo "MIGRATION FAILED: $*" >&2; exit 1; }
[[ "$(id -u)" -ne 0 ]] || fail "Run as the normal ZeroClaw user (azureuser), not root."
command -v python3 >/dev/null || fail "python3 is required."
command -v systemctl >/dev/null || fail "systemd is required."
command -v sudo >/dev/null || fail "sudo is required."
command -v curl >/dev/null || fail "curl is required."

ZEROCLAW="$HOME/.cargo/bin/zeroclaw"
CONFIG="$HOME/.zeroclaw/config.toml"
[[ -x "$ZEROCLAW" ]] || fail "ZeroClaw binary not found: $ZEROCLAW"
[[ -f "$CONFIG" ]] || fail "ZeroClaw config not found: $CONFIG"
sudo -n systemctl is-active --quiet zeroclaw.service || fail "zeroclaw.service must be active."

# The new public hostname terminates at this same loopback-only Gateway.
python3 - <<'PY'
import socket, sys
sock = socket.socket()
sock.settimeout(3)
try:
    sock.connect(("127.0.0.1", 42617))
finally:
    sock.close()
print("ZeroClaw Gateway loopback port is listening.")
PY

# Disable A2A without rewriting unrelated TOML values or provider credentials.
python3 - "$CONFIG" <<'PY'
import os, re, stat, sys, tomllib
from pathlib import Path
path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
tomllib.loads(text)
table_re = re.compile(r"^\s*\[{1,2}.+\]{1,2}\s*(?:#.*)?$")
def set_value(source, table, key, value):
    lines = source.splitlines()
    header = f"[{table}]"
    matches = [i for i, line in enumerate(lines) if line.strip() == header]
    if len(matches) > 1:
        raise SystemExit(f"Duplicate TOML table: {table}")
    if matches:
        start = matches[0]
        end = next((i for i in range(start + 1, len(lines)) if table_re.match(lines[i])), len(lines))
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append(header)
        start = len(lines) - 1
        end = len(lines)
    assignment = re.compile(rf"^\s*{re.escape(key)}\s*=")
    found = [i for i in range(start + 1, end) if assignment.match(lines[i])]
    if len(found) > 1:
        raise SystemExit(f"Duplicate TOML key: [{table}].{key}")
    if found:
        lines[found[0]] = f"{key} = {value}"
    else:
        lines.insert(end, f"{key} = {value}")
    return "\n".join(lines).rstrip() + "\n"
text = set_value(text, "gateway", "host", '"127.0.0.1"')
text = set_value(text, "gateway", "port", "42617")
text = set_value(text, "gateway", "require_pairing", "true")
text = set_value(text, "gateway", "allow_public_bind", "false")
text = set_value(text, "a2a.server", "enabled", "false")
text = set_value(text, "agents.ops.a2a", "published", "false")
parsed = tomllib.loads(text)
if parsed["gateway"]["host"] != "127.0.0.1" or parsed["gateway"]["port"] != 42617:
    raise SystemExit("Gateway must stay bound to 127.0.0.1:42617.")
if parsed["gateway"]["require_pairing"] is not True or parsed["gateway"]["allow_public_bind"] is not False:
    raise SystemExit("Gateway pairing/public-bind security settings are invalid.")
if parsed["a2a"]["server"]["enabled"] is not False:
    raise SystemExit("A2A server did not validate as disabled.")
if parsed["agents"]["ops"]["a2a"]["published"] is not False:
    raise SystemExit("ops A2A publication did not validate as disabled.")
mode = stat.S_IMODE(path.stat().st_mode)
tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
with tmp.open("w", encoding="utf-8") as stream:
    stream.write(text)
    stream.flush()
    os.fsync(stream.fileno())
os.chmod(tmp, mode)
os.replace(tmp, path)
print("A2A server and ops publication disabled; all other ZeroClaw settings preserved.")
PY

# Stop and remove the old 60-second bridge release updater.
systemctl --user disable --now zeroclawdyssh-updater.timer >/dev/null 2>&1 || true
systemctl --user stop zeroclawdyssh-updater.service >/dev/null 2>&1 || true
rm -f "$HOME/.config/systemd/user/zeroclawdyssh-updater.timer" "$HOME/.config/systemd/user/zeroclawdyssh-updater.service"
systemctl --user daemon-reload
rm -f "$HOME/.local/bin/zeroclawdyssh-updater.py"
rm -rf "$HOME/.local/state/zeroclawdyssh-updater" "$HOME/.local/share/zeroclawdyssh"

# Remove the retired SSH-side A2A bridge and its private pairing/history file.
rm -f "$HOME/.zeroclaw/dyssh-zeroclaw-bridge.py"
rm -rf "$HOME/.zeroclaw/dyssh-android"

# Remove only the updater's old ZeroClaw restart grant; keep DYSSH's
# ZeroClaw status/restart helper and its separate sudoers rule intact.
sudo -n rm -f /etc/sudoers.d/zeroclawdyssh-updater
sudo -n visudo -c >/dev/null

sudo -n systemctl restart zeroclaw.service
sleep 2
sudo -n systemctl is-active --quiet zeroclaw.service || fail "zeroclaw.service did not return to active state."
python3 - <<'PY'
import socket
with socket.create_connection(("127.0.0.1", 42617), timeout=3):
    pass
print("ZeroClaw Gateway is listening on 127.0.0.1:42617.")
PY

echo "NATIVE WEBSOCKET MIGRATION COMPLETE."
echo "Removed: Python A2A bridge, bridge state/history, 60-second updater and its restart grant."
echo "Preserved: ZeroClaw, NVIDIA NIM config, API keys, memory, workspace, SQLite sessions and ops/worker prompts."
echo "Public endpoint: https://zeroclaw.dinceryuksek.com"
