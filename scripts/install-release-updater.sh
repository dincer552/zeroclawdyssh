#!/usr/bin/env bash
set -Eeuo pipefail
[[ "$(id -u)" -ne 0 ]] || { echo "Run as azureuser, not root." >&2; exit 1; }
for cmd in curl python3 systemctl sudo; do command -v "$cmd" >/dev/null; done
sudo -n true || { echo "Passwordless sudo is required." >&2; exit 1; }
sudo -n /bin/systemctl status zeroclaw.service >/dev/null 2>&1 || { echo "zeroclaw.service not found." >&2; exit 1; }
BIN_DIR="$HOME/.local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
mkdir -p "$BIN_DIR" "$UNIT_DIR" "$HOME/.local/state/zeroclawdyssh-updater"
chmod 700 "$HOME/.local/state/zeroclawdyssh-updater"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
curl -fsSL "https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/zeroclawdyssh-updater.py" -o "$TMP"
python3 -m py_compile "$TMP"
install -m 700 "$TMP" "$BIN_DIR/zeroclawdyssh-updater.py"
printf '%s\n' "$USER ALL=(root) NOPASSWD: /bin/systemctl restart zeroclaw.service" | sudo -n tee /etc/sudoers.d/zeroclawdyssh-updater >/dev/null
sudo -n chmod 440 /etc/sudoers.d/zeroclawdyssh-updater
sudo -n visudo -cf /etc/sudoers.d/zeroclawdyssh-updater >/dev/null
cat > "$UNIT_DIR/zeroclawdyssh-updater.service" <<EOF
[Unit]
Description=Check and install ZeroClaw DYSSH integration releases
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
ExecStart=$BIN_DIR/zeroclawdyssh-updater.py
EOF
cat > "$UNIT_DIR/zeroclawdyssh-updater.timer" <<'EOF'
[Unit]
Description=Check ZeroClaw DYSSH releases every 60 seconds
[Timer]
OnBootSec=90s
OnUnitActiveSec=60s
AccuracySec=15s
Persistent=true
Unit=zeroclawdyssh-updater.service
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now zeroclawdyssh-updater.timer
sudo -n loginctl enable-linger "$USER"
echo "Updater timer installed: first check in 90s, then every 60s."
echo "It preserves config, API keys, pairing tokens, memory, workspace, databases and DYSSH AI Agent."
echo "Only the ZeroClaw bridge is replaced; only zeroclaw.service may be restarted."
