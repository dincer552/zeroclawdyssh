#!/usr/bin/env bash
set -Eeuo pipefail

REPOSITORY="https://github.com/dincer552/zeroclawdyssh.git"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-task.XXXXXX")"
ZEROCLAW="$HOME/.cargo/bin/zeroclaw"
CONFIG="$HOME/.zeroclaw/config.toml"
cleanup() { rm -rf "$WORK_DIR"; }
trap cleanup EXIT
fail() { echo "TASK ORCHESTRATION FAILED: $*" >&2; exit 1; }

[[ "$(id -u)" -ne 0 ]] || fail "Run as the normal ZeroClaw user, not root."
[[ -x "$ZEROCLAW" ]] || fail "ZeroClaw binary not found: $ZEROCLAW"
[[ -f "$CONFIG" ]] || fail "ZeroClaw config not found: $CONFIG"
sudo systemctl is-active --quiet zeroclaw.service || fail "zeroclaw.service must be active."

VERSION="$("$ZEROCLAW" --version 2>&1)"
case "$VERSION" in
  *"0.9.0 (6c78ba5)"*) ;;
  *) fail "Unreviewed ZeroClaw version: $VERSION" ;;
esac

git clone --depth 1 --branch main "$REPOSITORY" "$WORK_DIR/repo" >/dev/null
REPO_DIR="$WORK_DIR/repo"
python3 -m py_compile "$REPO_DIR/scripts/task_orchestration.py" "$REPO_DIR/scripts/dyssh_agent_control.py"
bash -n "$REPO_DIR/scripts/apply-task-orchestration.sh" "$REPO_DIR/scripts/install-agent-controls.sh"
python3 -m unittest discover -s "$REPO_DIR/tests" -v

python3 "$REPO_DIR/scripts/task_orchestration.py" \
  --config "$CONFIG" \
  --ops-prompt "$REPO_DIR/agent-prompts/ops/AGENTS.md" \
  --worker-prompt "$REPO_DIR/agent-prompts/worker/AGENTS.md"

sudo systemctl restart zeroclaw.service
sleep 2
sudo systemctl is-active --quiet zeroclaw.service || fail "zeroclaw.service did not return to active state."

echo "Task orchestration installed without A2A or a DYSSH bridge."
echo "ZeroClaw: $VERSION"
echo "Worker remains bounded and read-only."
