#!/usr/bin/env bash
set -Eeuo pipefail
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-deploy.XXXXXX")"
trap 'rm -rf "$WORK_DIR"' EXIT
fail(){ echo "DEPLOY FAILED: $*" >&2; exit 1; }
[[ "$(id -u)" -ne 0 ]] || fail "Run as the normal SSH user, not root."
command -v git >/dev/null || fail "git is required."
command -v gh >/dev/null || fail "GitHub CLI is required."
gh auth status >/dev/null 2>&1 || fail "GitHub CLI is not authenticated."
command -v sudo >/dev/null || fail "sudo is required."
gh repo clone dincer552/zeroclawdyssh "$WORK_DIR/repo" -- --depth 1 --branch main >/dev/null
REPO="$WORK_DIR/repo"
DEPLOY_COMMIT="$(git -C "$REPO" rev-parse HEAD)"
python3 -m py_compile "$REPO/scripts/dyssh_agent_control.py" "$REPO/scripts/task_orchestration.py"
bash -n "$REPO/scripts/apply-task-orchestration.sh" "$REPO/scripts/install-agent-controls.sh"
python3 -m unittest discover -s "$REPO/tests" -v
bash "$REPO/scripts/apply-task-orchestration.sh"
bash "$REPO/scripts/install-agent-controls.sh"
CONTROL="/usr/local/libexec/dyssh-zeroclaw-agent-control.py"
[[ -x "$CONTROL" ]] || fail "Agent-control helper was not installed."
STATUS_JSON="$(python3 "$CONTROL" status)"
python3 - "$STATUS_JSON" "$DEPLOY_COMMIT" <<'PY'
import json,sys
status=json.loads(sys.argv[1])
if not status.get("ok"): raise SystemExit("Status check failed: "+str(status.get("error","unknown")))
if not status.get("zeroclaw_service_loaded"): raise SystemExit("zeroclaw.service is not loaded")
if not status.get("zeroclaw_service_active"): raise SystemExit("zeroclaw.service is not active")
if status.get("zeroclaw_version") in ("","not-installed",None): raise SystemExit("ZeroClaw binary version could not be identified")
print("Deployment source commit:",sys.argv[2])
print("ZeroClaw version:",status["zeroclaw_version"])
print("ZeroClaw service:",status["zeroclaw_service_state"],"/",status["zeroclaw_service_enabled"])
print("Control integration:",status.get("integration_version","unknown"))
PY
echo "DEPLOYMENT CHECKS PASSED. No Python bridge or release updater is installed."
