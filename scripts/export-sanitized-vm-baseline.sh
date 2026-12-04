#!/usr/bin/env bash
set -Eeuo pipefail

# Export reviewed ZeroClaw baseline files to the public repository.
# Never copies runtime state, databases, logs, memories, tokens or raw config.
HOME_DIR="${HOME:-$HOME}"
ZC="$HOME_DIR/.zeroclaw"
REPO_URL="https://github.com/dincer552/zeroclawdyssh.git"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [[ "$(id -u)" -eq 0 ]]; then
  echo "Run as the ZeroClaw service user, not root."
  exit 1
fi
command -v git >/dev/null
command -v python3 >/dev/null
command -v gh >/dev/null || {
  echo "GitHub CLI (gh) is required for authenticated push. Install/login first: gh auth login"
  exit 1
}
gh auth status >/dev/null

git clone --depth 1 "$REPO_URL" "$WORK/repo"
cd "$WORK/repo"
git switch main
mkdir -p vm-snapshot/config vm-snapshot/agent-metadata vm-snapshot/bridge

# Export a redacted TOML template. Sensitive assignments and local bind values are replaced.
python3 - "$ZC/config.toml" "$WORK/repo/vm-snapshot/config/config.redacted.toml" <<'PY'
import re, sys, tomllib
from pathlib import Path

src, dst = map(Path, sys.argv[1:])
text = src.read_text(encoding="utf-8")
# Parse the live source first; abort on malformed TOML.
tomllib.loads(text)
sensitive = re.compile(r"(api[_-]?key|token|secret|password|credential|private[_-]?key|bind|uri)", re.I)
out=[]
for line in text.splitlines():
    m=re.match(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$", line)
    if m and sensitive.search(m.group(2)):
        out.append(m.group(1)+m.group(2)+m.group(3)+'"REDACTED_FOR_PUBLIC_REPOSITORY"')
    else:
        out.append(line)
redacted="\n".join(out)+"\n"
# Ensure resulting template remains valid TOML.
tomllib.loads(redacted)
dst.write_text(
    "# Sanitized template exported from the VM. All secret/private values are placeholders.\n"+redacted,
    encoding="utf-8"
)
dst.chmod(0o644)
PY

# Export the exact custom bridge used by the running VM.
if [[ -f "$ZC/dyssh-zeroclaw-bridge.py" ]]; then
  install -m 644 "$ZC/dyssh-zeroclaw-bridge.py" vm-snapshot/bridge/dyssh-zeroclaw-bridge.py
fi

# Export only static, non-runtime agent metadata files outside the app checkout.
# Memory, history, sessions, databases, logs, caches, credentials and workspace are excluded.
if [[ -d "$ZC/agents/ops" ]]; then
  find "$ZC/agents/ops" -maxdepth 3 -type f \
    -not -path "$ZC/agents/ops/workspace/*" \
    -not -path '*/memory/*' -not -path '*/history/*' -not -path '*/sessions/*' \
    -not -path '*/logs/*' -not -path '*/cache/*' \
    -not -iname '*token*' -not -iname '*secret*' -not -iname '*credential*' \
    -not -iname '*password*' -not -iname '*private*key*' \
    -not -iname '*.sqlite*' -not -iname '*.db' -not -iname '*.pem' -not -iname '*.key' \
    \( -iname '*.md' -o -iname '*.toml' -o -iname '*.yaml' -o -iname '*.yml' \) \
    -print0 | while IFS= read -r -d '' f; do
      rel="${f#"$ZC/agents/ops/"}"
      dest="vm-snapshot/agent-metadata/$rel"
      mkdir -p "$(dirname "$dest")"
      install -m 644 "$f" "$dest"
    done
fi

cat > vm-snapshot/EXPORT-METADATA.md <<EOF
# Sanitized VM export

Exported at: $(date -Is)
ZeroClaw version: $("$HOME_DIR/.cargo/bin/zeroclaw" --version 2>&1 | head -n1)
Source: VM-local ZeroClaw installation

This snapshot excludes runtime databases, agent memory, chat/session history,
logs, caches, pairing tokens, API keys, credentials, private keys and the DYSSH
application checkout. The config template replaces secret and private endpoint
values with placeholders. Review all files before treating this snapshot as a
deployable configuration.
EOF

echo
echo "=== REVIEW BEFORE PUSH ==="
git status --short
echo
echo "Potential secret scan:"
if git grep -n -I -E '(sk-[A-Za-z0-9_-]{12,}|nvapi-[A-Za-z0-9_-]{12,}|Bearer [A-Za-z0-9._-]{16,}|gh[pousr]_[A-Za-z0-9]{20,})' -- vm-snapshot; then
  echo "Possible credential found. Nothing committed or pushed."
  exit 1
fi

echo
echo "Files staged for review (not yet committed):"
git add vm-snapshot
git diff --cached --stat
echo
echo "Review the staged diff now:"
git diff --cached
echo
echo "If every file is safe, commit and push with:"
echo "  git commit -m 'Add sanitized ZeroClaw VM baseline'"
echo "  git push origin main"
echo
echo "No live service was restarted or modified."
