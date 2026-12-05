#!/usr/bin/env bash
set -Eeuo pipefail

# One-command, reviewed deployment for the existing DYSSH + ZeroClaw VM.
# Run as the normal SSH user (usually azureuser), never as root.
REPOSITORY="https://github.com/dincer552/zeroclawdyssh.git"
CONTROL="/usr/local/libexec/dyssh-zeroclaw-agent-control.py"
WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/dyssh-zero-deploy.XXXXXX")"

cleanup() { rm -rf "$WORK_DIR"; }
trap cleanup EXIT

fail() { echo "DEPLOY FAILED: $*" >&2; exit 1; }

[[ "$(id -u)" -ne 0 ]] || fail "Run as azureuser (a sudo-enabled SSH user), not root."
command -v git >/dev/null 2>&1 || fail "git is required."
command -v gh >/dev/null 2>&1 || fail "GitHub CLI (gh) is required for this private repository."
gh auth status >/dev/null 2>&1 || fail "GitHub CLI is not authenticated. Run: gh auth login"
command -v sudo >/dev/null 2>&1 || fail "sudo is required."
command -v python3 >/dev/null 2>&1 || fail "python3 is required."
command -v systemctl >/dev/null 2>&1 || fail "systemd is required."
sudo -v

echo "==> Fetching reviewed zeroclawdyssh main"
gh repo clone dincer552/zeroclawdyssh "$WORK_DIR/repo" -- --depth 1 --branch main >/dev/null
REPO="$WORK_DIR/repo"
DEPLOY_COMMIT="$(git -C "$REPO" rev-parse HEAD)"
echo "Repository commit: $DEPLOY_COMMIT"

echo "==> Static validation"
bash -n "$REPO/scripts/apply-task-orchestration.sh"
bash -n "$REPO/scripts/install-agent-controls.sh"
bash -n "$REPO/scripts/deploy-dyssh-zeroclaw-vm.sh"
python3 -m py_compile \
  "$REPO/scripts/task_orchestration.py" \
  "$REPO/scripts/dyssh_agent_control.py" \
  "$REPO/bridge/zeroclaw_bridge.py"
python3 -m unittest discover -s "$REPO/tests" -v

echo "==> Applying the reviewed ZeroClaw 0.9.0 task-orchestration config and A2A bridge"
bash "$REPO/scripts/apply-task-orchestration.sh"

echo "==> Installing read-only version/status endpoint and restricted restart permissions"
bash "$REPO/scripts/install-agent-controls.sh"

[[ -x "$CONTROL" ]] || fail "Agent-control helper was not installed."
STATUS_JSON="$(python3 "$CONTROL" status)"
python3 - "$STATUS_JSON" "$DEPLOY_COMMIT" <<'PY'
import json, sys
status = json.loads(sys.argv[1])
deploy_commit = sys.argv[2]
if not status.get("ok"):
    raise SystemExit("Status check failed: " + str(status.get("error", "unknown")))
if not status.get("dyssh_agent_service_loaded"):
    raise SystemExit("dyssh-ai-agent.service is not loaded; refusing to report deployment healthy")
if status.get("dyssh_agent_version") in ("", "unknown", None):
    raise SystemExit("DYSSH AI Agent version could not be identified")
if not status.get("zeroclaw_service_loaded"):
    raise SystemExit("zeroclaw.service is not loaded")
if status.get("zeroclaw_version") in ("", "not-installed", None):
    raise SystemExit("ZeroClaw binary version could not be identified")
print("")
print("=== VERIFIED RUNTIME STATUS ===")
print("Deployment source commit :", deploy_commit)
print("DYSSH AI Agent version   :", status["dyssh_agent_version"])
print("DYSSH agent service      :", status.get("dyssh_agent_service_state"), "/", status.get("dyssh_agent_service_enabled"))
print("DYSSH agent source ref   :", status.get("dyssh_agent_source_ref", "unknown"))
print("DYSSH agent source commit:", status.get("dyssh_agent_source_commit", "unknown"))
print("DYSSH agent file SHA-256 :", status.get("dyssh_agent_fingerprint", ""))
print("ZeroClaw version         :", status["zeroclaw_version"])
print("ZeroClaw service         :", status.get("zeroclaw_service_state"), "/", status.get("zeroclaw_service_enabled"))
print("ZeroClaw source commit   :", status.get("zeroclaw_source_commit", "unknown"))
print("Control integration      :", status.get("integration_version", "unknown"))
print("")
print("The DYSSH AI Agent and ZeroClaw are separate services.")
print("No DYSSH AI Agent restart was performed by this installer.")
print("DYSSH's in-app restart button targets dyssh-ai-agent.service.")
print("The ZeroClaw restart permission is installed separately and is not triggered here.")
PY

echo ""
echo "DEPLOYMENT CHECKS PASSED."
echo "ZeroClaw was restarted by the orchestration installer; DYSSH AI Agent was not restarted."
echo "Use DYSSH > AI chat > Agent status to refresh versions and service states."
