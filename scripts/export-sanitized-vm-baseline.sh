#!/usr/bin/env bash
set -Eeuo pipefail

# Export only the three reviewed public-safe baseline files, then commit/push main.
HOME_DIR="${HOME:?HOME is required}"
ZC="$HOME_DIR/.zeroclaw"
REPO_URL="https://github.com/dincer552/zeroclawdyssh.git"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/zeroclaw-export.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run as the ZeroClaw service user, not root." >&2
  exit 1
fi
for command_name in git python3 gh; do
  command -v "$command_name" >/dev/null || {
    echo "Missing required command: $command_name" >&2
    exit 1
  }
done
gh auth status >/dev/null
[[ -f "$ZC/config.toml" ]] || { echo "ZeroClaw config not found." >&2; exit 1; }
[[ -f "$ZC/dyssh-zeroclaw-bridge.py" ]] || { echo "VM bridge file not found." >&2; exit 1; }

git clone --depth 1 --branch main "$REPO_URL" "$WORK/repo" >/dev/null
cd "$WORK/repo"
git pull --ff-only origin main >/dev/null

mkdir -p vm-snapshot/config vm-snapshot/bridge

# Parse the live TOML, redact sensitive assignments, and validate the result.
python3 - "$ZC/config.toml" "$WORK/repo/vm-snapshot/config/config.redacted.toml" <<'PY'
import re
import sys
import tomllib
from pathlib import Path

source, target = map(Path, sys.argv[1:])
original = source.read_text(encoding="utf-8")
tomllib.loads(original)

sensitive = re.compile(
    r"(api[_-]?key|token|secret|password|credential|private[_-]?key|bind|uri)",
    re.IGNORECASE,
)
output = []
for line in original.splitlines():
    match = re.match(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$", line)
    if match and sensitive.search(match.group(2)):
        output.append(
            match.group(1) + match.group(2) + match.group(3)
            + '"REDACTED_FOR_PUBLIC_REPOSITORY"'
        )
    else:
        output.append(line)

redacted = "\n".join(output) + "\n"
tomllib.loads(redacted)
target.write_text(
    "# Sanitized template exported from the VM. All secret/private values are placeholders.\n"
    + redacted,
    encoding="utf-8",
)
target.chmod(0o644)
PY

install -m 0644 "$ZC/dyssh-zeroclaw-bridge.py" \
  vm-snapshot/bridge/dyssh-zeroclaw-bridge.py

cat > vm-snapshot/EXPORT-METADATA.md <<EOF
# Sanitized VM export

Exported at: $(date -Is)
ZeroClaw version: $("$HOME_DIR/.cargo/bin/zeroclaw" --version 2>&1 | head -n1)
Source: VM-local ZeroClaw installation

Only the redacted TOML template, bridge source, and this metadata file are
exported. Runtime databases, agent memory, chat/session history, logs, caches,
pairing tokens, API keys, credentials, private keys and agent workspaces are
never copied by this script.
EOF

# Explicit allowlist: never stage the whole snapshot directory or agent metadata.
git add -- \
  vm-snapshot/EXPORT-METADATA.md \
  vm-snapshot/config/config.redacted.toml \
  vm-snapshot/bridge/dyssh-zeroclaw-bridge.py

# Fail on whitespace errors and recognizable credential formats before pushing.
git diff --cached --check
if grep -nE '(nvapi-[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{20,}|Bearer[[:space:]]+[A-Za-z0-9._~-]{24,})' \
  vm-snapshot/EXPORT-METADATA.md \
  vm-snapshot/config/config.redacted.toml \
  vm-snapshot/bridge/dyssh-zeroclaw-bridge.py; then
  echo "Credential-like value detected; nothing committed or pushed." >&2
  exit 1
fi

if git diff --cached --quiet; then
  echo "No public-safe VM baseline changes; main is already up to date."
  exit 0
fi

GH_LOGIN="$(gh api user --jq .login)"
GH_ID="$(gh api user --jq .id)"
git config user.name "$GH_LOGIN"
git config user.email "${GH_ID}+${GH_LOGIN}@users.noreply.github.com"

git commit -m "Refresh sanitized ZeroClaw VM baseline"
git push origin main

echo "Sanitized ZeroClaw VM baseline pushed to main."
echo "Exported paths:"
git show --pretty=format: --name-only HEAD
