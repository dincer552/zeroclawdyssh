#!/usr/bin/env bash
set -Eeuo pipefail

# Read-only second-stage inspection. Prints TOML key paths and file metadata only.
HOME_DIR="${HOME:-/home/azureuser}"
CFG="$HOME_DIR/.zeroclaw/config.toml"

printf '\n=== ZEROCLAW STRUCTURE INSPECTION (READ ONLY) ===\n'
printf 'Date: '; date -Is

if [[ -f "$CFG" ]]; then
  printf '\n--- TOML structure: key paths and value types only ---\n'
  python3 - "$CFG" <<'PY'
import sys, tomllib
from pathlib import Path

p = Path(sys.argv[1])
try:
    data = tomllib.loads(p.read_text(encoding="utf-8"))
except Exception as exc:
    print("TOML parse failed:", type(exc).__name__)
    raise SystemExit(0)

def walk(obj, prefix=""):
    if isinstance(obj, dict):
        for key, value in sorted(obj.items()):
            path = f"{prefix}.{key}" if prefix else key
            low = key.lower()
            if any(word in low for word in ("api_key", "token", "secret", "password", "credential", "private_key")):
                print(f"{path}: PRESENT (value withheld)")
            elif isinstance(value, dict):
                print(f"{path}: table")
                walk(value, path)
            elif isinstance(value, list):
                print(f"{path}: array[{len(value)}]")
                for i, item in enumerate(value):
                    if isinstance(item, dict):
                        walk(item, f"{path}[{i}]")
            else:
                print(f"{path}: {type(value).__name__}")
walk(data)
PY
else
  printf 'Config file not found: %s\n' "$CFG"
fi

printf '\n--- Workspace and custom-file inventory (names, sizes, hashes only) ---\n'
for d in "$HOME_DIR/.zeroclaw/agents/ops/workspace" "$HOME_DIR/.zeroclaw/dyssh-android"; do
  [[ -d "$d" ]] || continue
  printf '\nDirectory: %s\n' "$d"
  find "$d" -type f -not -path '*/.git/*' \
    -not -iname '*memory*' -not -iname '*history*' -not -iname '*session*' \
    -not -iname '*token*' -not -iname '*secret*' -not -iname '*credential*' \
    -not -iname '*password*' -not -iname '*.env' -not -iname '*.pem' \
    -not -iname '*.key' -not -iname '*.sqlite*' -not -iname '*.db' \
    -printf '%P | %s bytes\n' 2>/dev/null | sort | head -n 150
done

printf '\n--- Custom bridge metadata (no source printed) ---\n'
for f in "$HOME_DIR/.zeroclaw/dyssh-zeroclaw-bridge.py"; do
  if [[ -f "$f" ]]; then
    stat -c 'File: %n | mode=%a | owner=%U:%G | bytes=%s' "$f"
    sha256sum "$f"
  fi
done

printf '\n=== INSPECTION COMPLETE: no contents exported, no files changed ===\n'
