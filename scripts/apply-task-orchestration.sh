#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/dincer552/zeroclawdyssh.git"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-task.XXXXXX")"
BACKUP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-backup.XXXXXX")"
cleanup() { rm -rf "$WORK_DIR" "$BACKUP_DIR"; }
trap cleanup EXIT

ZEROCLAW="$HOME/.cargo/bin/zeroclaw"
CONFIG="$HOME/.zeroclaw/config.toml"
BRIDGE="$HOME/.zeroclaw/dyssh-zeroclaw-bridge.py"
OPS_PROMPT="$HOME/.zeroclaw/agents/ops/workspace/AGENTS.md"
WORKER_PROMPT="$HOME/.zeroclaw/agents/worker/workspace/AGENTS.md"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
CONFIG_BACKUP="$HOME/.zeroclaw/config.toml.bak.task-orchestration.$TIMESTAMP"

[[ -x "$ZEROCLAW" ]] || { echo "ZeroClaw binary not found: $ZEROCLAW" >&2; exit 1; }
[[ -f "$CONFIG" ]] || { echo "ZeroClaw config not found: $CONFIG" >&2; exit 1; }
VERSION="$("$ZEROCLAW" --version 2>&1)"
case "$VERSION" in
  *"0.9.0 (6c78ba5)"*) ;;
  *) echo "Unreviewed ZeroClaw version: $VERSION" >&2; exit 1 ;;
esac
systemctl is-active --quiet zeroclaw.service || {
  echo "zeroclaw.service must be active before applying this update." >&2
  exit 1
}

git clone --depth 1 --branch main "$REPOSITORY" "$WORK_DIR/repo" >/dev/null
REPO_DIR="$WORK_DIR/repo"
python3 -m py_compile "$REPO_DIR/scripts/task_orchestration.py" "$REPO_DIR/bridge/zeroclaw_bridge.py"

cp -p "$CONFIG" "$CONFIG_BACKUP"
cp -p "$CONFIG" "$BACKUP_DIR/config.toml"
if [[ -f "$BRIDGE" ]]; then cp -p "$BRIDGE" "$BACKUP_DIR/bridge.py"; else touch "$BACKUP_DIR/bridge.absent"; fi
if [[ -f "$OPS_PROMPT" ]]; then cp -p "$OPS_PROMPT" "$BACKUP_DIR/ops.AGENTS.md"; else touch "$BACKUP_DIR/ops.absent"; fi
if [[ -f "$WORKER_PROMPT" ]]; then cp -p "$WORKER_PROMPT" "$BACKUP_DIR/worker.AGENTS.md"; else touch "$BACKUP_DIR/worker.absent"; fi

restore_previous() {
  cp -p "$BACKUP_DIR/config.toml" "$CONFIG"
  if [[ -f "$BACKUP_DIR/bridge.py" ]]; then
    cp -p "$BACKUP_DIR/bridge.py" "$BRIDGE"
  else
    rm -f "$BRIDGE"
  fi
  if [[ -f "$BACKUP_DIR/ops.AGENTS.md" ]]; then
    cp -p "$BACKUP_DIR/ops.AGENTS.md" "$OPS_PROMPT"
  else
    rm -f "$OPS_PROMPT"
  fi
  if [[ -f "$BACKUP_DIR/worker.AGENTS.md" ]]; then
    cp -p "$BACKUP_DIR/worker.AGENTS.md" "$WORKER_PROMPT"
  else
    rm -f "$WORKER_PROMPT"
  fi
  sudo systemctl restart zeroclaw.service || true
}

python3 "$REPO_DIR/scripts/task_orchestration.py" \
  --config "$CONFIG" \
  --ops-prompt "$REPO_DIR/agent-prompts/ops/AGENTS.md" \
  --worker-prompt "$REPO_DIR/agent-prompts/worker/AGENTS.md"

install -m 0600 "$REPO_DIR/bridge/zeroclaw_bridge.py" "$BRIDGE"

if ! sudo systemctl restart zeroclaw.service; then
  echo "Service restart failed; restoring the previous files." >&2
  restore_previous
  exit 1
fi
sleep 2
if ! sudo systemctl is-active --quiet zeroclaw.service; then
  echo "ZeroClaw did not become active; restoring the previous files." >&2
  sudo journalctl -u zeroclaw.service -n 40 --no-pager || true
  restore_previous
  exit 1
fi

echo "Task orchestration installed."
echo "ZeroClaw: $VERSION"
echo "Config backup: $CONFIG_BACKUP"
echo "Worker: read-only access to ops workspace; no shell or write tools."
echo "Service: $(systemctl is-active zeroclaw.service)"
