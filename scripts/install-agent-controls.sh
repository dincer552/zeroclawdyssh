#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/dincer552/zeroclawdyssh.git"
SERVICE_NAME="zeroclaw.service"
CONTROL_PATH="/usr/local/libexec/dyssh-zeroclaw-agent-control.py"
MANIFEST_PATH="/usr/local/share/dyssh-zeroclaw/manifest.json"
SUDOERS_PATH="/etc/sudoers.d/dyssh-zeroclaw-agent-restart"
PYTHON="/usr/bin/python3"
SSH_USER="$(id -un)"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-agent-control.XXXXXX")"
BACKUP_DIR="$HOME/.zeroclaw/backups/agent-control.$TIMESTAMP"
CHANGED=0

cleanup() { rm -rf "$WORK_DIR"; }

backup_one() {
  local source="$1" name="$2"
  if sudo test -e "$source"; then
    sudo cp -p "$source" "$BACKUP_DIR/$name"
    sudo chown "$SSH_USER":"$(id -gn)" "$BACKUP_DIR/$name"
  else
    : > "$BACKUP_DIR/$name.absent"
  fi
}

restore_one() {
  local target="$1" name="$2" mode="$3"
  if [[ -f "$BACKUP_DIR/$name.absent" ]]; then
    sudo rm -f "$target"
  elif [[ -f "$BACKUP_DIR/$name" ]]; then
    sudo install -D -o root -g root -m "$mode" "$BACKUP_DIR/$name" "$target"
  fi
}

rollback() {
  local rc=$?
  trap - ERR
  if [[ "$CHANGED" -eq 1 ]]; then
    echo "Kurulum doğrulanamadı; önceki agent-control dosyaları geri yükleniyor." >&2
    restore_one "$CONTROL_PATH" "agent-control.py" 0755 || true
    restore_one "$MANIFEST_PATH" "manifest.json" 0644 || true
    restore_one "$SUDOERS_PATH" "sudoers" 0440 || true
  fi
  exit "$rc"
}

trap cleanup EXIT
trap rollback ERR

[[ "$(id -u)" -ne 0 ]] || { echo "Bu betiği azureuser gibi sudo yetkili normal kullanıcıyla çalıştır; root olarak çalıştırma." >&2; exit 1; }
[[ -x "$PYTHON" ]] || { echo "/usr/bin/python3 bulunamadı." >&2; exit 1; }
command -v git >/dev/null 2>&1 || { echo "git bulunamadı." >&2; exit 1; }
command -v sudo >/dev/null 2>&1 || { echo "sudo bulunamadı." >&2; exit 1; }
command -v visudo >/dev/null 2>&1 || { echo "visudo bulunamadı." >&2; exit 1; }

ZEROCLAW_BIN=""
if [[ -x "$HOME/.cargo/bin/zeroclaw" ]]; then
  ZEROCLAW_BIN="$HOME/.cargo/bin/zeroclaw"
elif command -v zeroclaw >/dev/null 2>&1; then
  ZEROCLAW_BIN="$(command -v zeroclaw)"
fi
[[ -n "$ZEROCLAW_BIN" ]] || { echo "ZeroClaw binary bulunamadı." >&2; exit 1; }
ZEROCLAW_VERSION="$("$ZEROCLAW_BIN" --version 2>&1 | head -n 1)"
[[ -n "$ZEROCLAW_VERSION" ]] || { echo "ZeroClaw sürümü okunamadı." >&2; exit 1; }
LOAD_STATE="$(systemctl show "$SERVICE_NAME" -p LoadState --value 2>/dev/null || true)"
[[ "$LOAD_STATE" == "loaded" ]] || { echo "$SERVICE_NAME systemd altında yüklü değil." >&2; exit 1; }

sudo -v
mkdir -m 0700 -p "$BACKUP_DIR"
git clone --depth 1 --branch main "$REPOSITORY" "$WORK_DIR/repo" >/dev/null
SOURCE_COMMIT="$(git -C "$WORK_DIR/repo" rev-parse HEAD)"
CONTROL_SOURCE="$WORK_DIR/repo/scripts/dyssh_agent_control.py"
[[ -s "$CONTROL_SOURCE" ]] || { echo "Agent control source file is missing." >&2; exit 1; }
"$PYTHON" -m py_compile "$CONTROL_SOURCE"

"$PYTHON" - "$WORK_DIR/manifest.json" "$ZEROCLAW_BIN" "$ZEROCLAW_VERSION" "$SOURCE_COMMIT" "$SSH_USER" <<'PY'
import json, sys, time
path, binary, version, commit, user = sys.argv[1:]
with open(path, "w", encoding="utf-8") as target:
    json.dump({
        "integration_version": "1.0.0",
        "source_commit": commit,
        "installed_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "installed_by": user,
        "zeroclaw_binary": binary,
        "zeroclaw_version_at_install": version,
    }, target, ensure_ascii=False, indent=2)
    target.write("\n")
PY

printf '%s ALL=(root) NOPASSWD: %s %s restart-dyssh-agent\n%s ALL=(root) NOPASSWD: %s %s restart-zeroclaw\n' \
  "$SSH_USER" "$PYTHON" "$CONTROL_PATH" \
  "$SSH_USER" "$PYTHON" "$CONTROL_PATH" > "$WORK_DIR/sudoers"
chmod 0440 "$WORK_DIR/sudoers"
sudo visudo -cf "$WORK_DIR/sudoers"

backup_one "$CONTROL_PATH" "agent-control.py"
backup_one "$MANIFEST_PATH" "manifest.json"
backup_one "$SUDOERS_PATH" "sudoers"
CHANGED=1

sudo install -D -o root -g root -m 0755 "$CONTROL_SOURCE" "$CONTROL_PATH"
sudo install -D -o root -g root -m 0644 "$WORK_DIR/manifest.json" "$MANIFEST_PATH"
sudo install -D -o root -g root -m 0440 "$WORK_DIR/sudoers" "$SUDOERS_PATH"
sudo visudo -cf "$SUDOERS_PATH"

STATUS_JSON="$("$PYTHON" "$CONTROL_PATH" status)"
"$PYTHON" - "$STATUS_JSON" <<'PY'
import json, sys
value = json.loads(sys.argv[1])
if not value.get("ok"):
    raise SystemExit("Agent status smoke test failed: " + str(value.get("error", "unknown error")))
if value.get("dyssh_agent_version") in (None, "", "unknown"):
    raise SystemExit("DYSSH AI Agent version was not detected.")
if not value.get("dyssh_agent_service_loaded"):
    raise SystemExit("dyssh-ai-agent.service is not installed.")
print("DYSSH AI Agent:", value["dyssh_agent_version"])
print("DYSSH service:", value.get("dyssh_agent_service_state", "unknown"))
print("ZeroClaw:", value.get("zeroclaw_version", "not-installed"))
print("ZeroClaw service:", value.get("zeroclaw_service_state", "unknown"))
print("Integration version:", value.get("integration_version", "unknown"))
PY

CHANGED=0
echo "DYSSH AI Agent and ZeroClaw status/restart controls installed."
echo "SSH user: $SSH_USER"
echo "Source commit: $SOURCE_COMMIT"
echo "Backup: $BACKUP_DIR"
echo "No ZeroClaw service restart was performed."
echo "Restart permissions are limited to:"
echo "  $PYTHON $CONTROL_PATH restart-dyssh-agent"
echo "  $PYTHON $CONTROL_PATH restart-zeroclaw"
