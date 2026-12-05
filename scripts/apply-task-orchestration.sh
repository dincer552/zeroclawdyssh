#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/dincer552/zeroclawdyssh.git"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-task.XXXXXX")"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="$HOME/.zeroclaw/backups/task-orchestration.$TIMESTAMP"
ZEROCLAW="$HOME/.cargo/bin/zeroclaw"
CONFIG="$HOME/.zeroclaw/config.toml"
BRIDGE="$HOME/.zeroclaw/dyssh-zeroclaw-bridge.py"
OPS_PROMPT="$HOME/.zeroclaw/agents/ops/workspace/AGENTS.md"
WORKER_PROMPT="$HOME/.zeroclaw/agents/worker/workspace/AGENTS.md"
APPLIED=0

cleanup() {
  rm -rf "$WORK_DIR"
}
restore_previous() {
  echo "Restoring the previous ZeroClaw files..." >&2
  cp -p "$BACKUP_DIR/config.toml" "$CONFIG"

  if [[ -f "$BACKUP_DIR/bridge.py" ]]; then
    install -m 0600 "$BACKUP_DIR/bridge.py" "$BRIDGE"
  else
    rm -f "$BRIDGE"
  fi
  if [[ -f "$BACKUP_DIR/ops.AGENTS.md" ]]; then
    install -D -m 0600 "$BACKUP_DIR/ops.AGENTS.md" "$OPS_PROMPT"
  else
    rm -f "$OPS_PROMPT"
  fi
  if [[ -f "$BACKUP_DIR/worker.AGENTS.md" ]]; then
    install -D -m 0600 "$BACKUP_DIR/worker.AGENTS.md" "$WORKER_PROMPT"
  else
    rm -f "$WORKER_PROMPT"
  fi
  sudo systemctl restart zeroclaw.service || true
}
on_error() {
  status=$?
  trap - ERR
  if [[ "$APPLIED" -eq 1 ]]; then
    restore_previous || true
  fi
  exit "$status"
}
trap cleanup EXIT
trap on_error ERR

[[ "$(id -u)" -ne 0 ]] || { echo "Run as azureuser, not root." >&2; exit 1; }
[[ -x "$ZEROCLAW" ]] || { echo "ZeroClaw binary not found: $ZEROCLAW" >&2; exit 1; }
[[ -f "$CONFIG" ]] || { echo "ZeroClaw config not found: $CONFIG" >&2; exit 1; }
VERSION="$("$ZEROCLAW" --version 2>&1)"
case "$VERSION" in
  *"0.9.0 (6c78ba5)"*) ;;
  *) echo "Unreviewed ZeroClaw version: $VERSION" >&2; exit 1 ;;
esac
sudo systemctl is-active --quiet zeroclaw.service || {
  echo "zeroclaw.service must be active before applying this update." >&2
  exit 1
}
sudo -v

mkdir -p "$BACKUP_DIR"
chmod 0700 "$BACKUP_DIR"
cp -p "$CONFIG" "$BACKUP_DIR/config.toml"
if [[ -f "$BRIDGE" ]]; then cp -p "$BRIDGE" "$BACKUP_DIR/bridge.py"; fi
if [[ -f "$OPS_PROMPT" ]]; then cp -p "$OPS_PROMPT" "$BACKUP_DIR/ops.AGENTS.md"; fi
if [[ -f "$WORKER_PROMPT" ]]; then cp -p "$WORKER_PROMPT" "$BACKUP_DIR/worker.AGENTS.md"; fi

git clone --depth 1 --branch main "$REPOSITORY" "$WORK_DIR/repo" >/dev/null
REPO_DIR="$WORK_DIR/repo"
python3 -m py_compile \
  "$REPO_DIR/scripts/task_orchestration.py" \
  "$REPO_DIR/scripts/dyssh_agent_control.py" \
  "$REPO_DIR/bridge/zeroclaw_bridge.py"
bash -n "$REPO_DIR/scripts/apply-task-orchestration.sh"
bash -n "$REPO_DIR/scripts/install-agent-controls.sh"
python3 -m unittest discover -s "$REPO_DIR/tests" -v

# From this point every failure restores the original config, bridge, and prompts.
APPLIED=1
python3 "$REPO_DIR/scripts/task_orchestration.py" \
  --config "$CONFIG" \
  --ops-prompt "$REPO_DIR/agent-prompts/ops/AGENTS.md" \
  --worker-prompt "$REPO_DIR/agent-prompts/worker/AGENTS.md"

install -m 0600 "$REPO_DIR/bridge/zeroclaw_bridge.py" "$BRIDGE"

sudo systemctl restart zeroclaw.service
sleep 3
sudo systemctl is-active --quiet zeroclaw.service
APPLIED=0

echo "Task orchestration installed."
echo "ZeroClaw: $VERSION"
echo "Persistent rollback files: $BACKUP_DIR"
echo "Worker: bounded read-only access to the ops workspace."
echo "Service: $(systemctl is-active zeroclaw.service)"
