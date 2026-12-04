#!/usr/bin/env bash
set -Eeuo pipefail

# Read-only discovery of source checkouts inside ZeroClaw workspaces.
HOME_DIR="${HOME:-/home/azureuser}"
ROOT="$HOME_DIR/.zeroclaw/agents/ops/workspace"

printf '\n=== ZEROCLAW WORKSPACE CHECKOUT INSPECTION (READ ONLY) ===\n'
printf 'Date: '; date -Is

if [[ ! -d "$ROOT" ]]; then
  printf 'Workspace not found.\n'
  exit 0
fi

mapfile -t GIT_DIRS < <(find "$ROOT" -mindepth 2 -maxdepth 6 -type d -name .git -print 2>/dev/null | sort)
if [[ ${#GIT_DIRS[@]} -eq 0 ]]; then
  printf 'No Git checkout found under the ZeroClaw workspace.\n'
else
  for gd in "${GIT_DIRS[@]}"; do
    d="${gd%/.git}"
    printf '\n--- Checkout: %s ---\n' "${d#"$ROOT"/}"
    printf 'Branch: '; git -C "$d" branch --show-current 2>/dev/null || true
    printf 'Commit: '; git -C "$d" rev-parse --short HEAD 2>/dev/null || true
    printf 'Last commit: '; git -C "$d" log -1 --format='%s' 2>/dev/null | cut -c1-120 || true
    printf 'Working tree: '
    if [[ -z "$(git -C "$d" status --porcelain 2>/dev/null)" ]]; then
      printf 'clean\n'
    else
      printf 'has local changes (file names withheld)\n'
    fi
    printf 'Remotes (credentials stripped):\n'
    git -C "$d" remote -v 2>/dev/null | awk '
      {
        url=$2
        sub(/^https:\/\/[^@]+@/, "https://[credentials]@", url)
        sub(/^http:\/\/[^@]+@/, "http://[credentials]@", url)
        print "  " $1 " " url
      }' | sort -u
  done
fi

printf '\n--- Bridge file identity ---\n'
A="$HOME_DIR/.zeroclaw/dyssh-zeroclaw-bridge.py"
B="$ROOT/dyssh/vm-agent/zeroclaw_bridge.py"
for f in "$A" "$B"; do
  if [[ -f "$f" ]]; then
    printf '%s  ' "$(sha256sum "$f" | awk '{print $1}')"
    printf '%s (%s bytes)\n' "${f#"$HOME_DIR"/}" "$(stat -c %s "$f")"
  else
    printf 'Not found: %s\n' "${f#"$HOME_DIR"/}"
  fi
done

printf '\n--- ZeroClaw custom workspace files (names only) ---\n'
find "$ROOT" -maxdepth 4 -type f \
  -not -path '*/.git/*' \
  -not -iname '*memory*' -not -iname '*history*' -not -iname '*session*' \
  -not -iname '*token*' -not -iname '*secret*' -not -iname '*credential*' \
  -not -iname '*password*' -not -iname '*.env' -not -iname '*.pem' \
  -not -iname '*.key' -not -iname '*.sqlite*' -not -iname '*.db' \
  -printf '%P\n' 2>/dev/null | sort | head -n 150

printf '\n=== INSPECTION COMPLETE: no files changed or uploaded ===\n'
