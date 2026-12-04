#!/usr/bin/env bash
set -Eeuo pipefail

# Read-only ZeroClaw inventory. Never prints config contents or environment values.
HOME_DIR="${HOME:-/home/azureuser}"
printf '\n=== DYSSH / ZEROCLAW VM AUDIT (READ ONLY) ===\n'
printf 'Date: '; date -Is
printf 'User: %s\n' "$(id -un)"
printf 'Home: %s\n' "$HOME_DIR"

printf '\n--- Binary ---\n'
BIN=""
if command -v zeroclaw >/dev/null 2>&1; then
  BIN="$(command -v zeroclaw)"
elif [[ -x "$HOME_DIR/.cargo/bin/zeroclaw" ]]; then
  BIN="$HOME_DIR/.cargo/bin/zeroclaw"
fi
if [[ -n "$BIN" ]]; then
  printf 'Binary: %s\n' "$BIN"
  printf 'Resolved: %s\n' "$(readlink -f "$BIN" 2>/dev/null || printf '%s' "$BIN")"
  printf 'Version: '
  "$BIN" --version 2>&1 | head -n 1 || true
else
  printf 'ZeroClaw binary: NOT FOUND in PATH or ~/.cargo/bin\n'
fi

printf '\n--- systemd service metadata (no Environment values) ---\n'
if command -v systemctl >/dev/null 2>&1; then
  systemctl show zeroclaw.service --no-pager \
    -p LoadState -p ActiveState -p SubState -p UnitFileState \
    -p User -p Group -p WorkingDirectory -p FragmentPath -p DropInPaths -p MainPID \
    2>/dev/null || true
else
  printf 'systemctl not available\n'
fi

printf '\n--- Known config locations (existence/permissions only) ---\n'
for f in \
  "$HOME_DIR/.zeroclaw/config.toml" \
  "$HOME_DIR/.config/zeroclaw/config.toml" \
  "/etc/zeroclaw/config.toml"; do
  if [[ -f "$f" ]]; then
    stat -c 'FOUND %n | mode=%a | owner=%U:%G | bytes=%s' "$f"
  else
    printf 'not found: %s\n' "$f"
  fi
done

printf '\n--- ZeroClaw data directories (names only; sensitive/runtime names filtered) ---\n'
for d in "$HOME_DIR/.zeroclaw" "$HOME_DIR/.config/zeroclaw"; do
  [[ -d "$d" ]] || continue
  printf '\nDirectory: %s\n' "$d"
  find "$d" -mindepth 1 -maxdepth 3 \
    \( -name .git -o -name '*secret*' -o -name '*token*' -o -name '*credential*' \
       -o -name '*password*' -o -name '*private*key*' -o -name '*memory*' \
       -o -name '*session*' -o -name '*log*' -o -name '*cache*' \
       -o -name '*.env' -o -name '*.pem' -o -name '*.key' \
       -o -name '*.sqlite*' -o -name '*.db' \) -prune -o \
    -printf '%y %P\n' 2>/dev/null | head -n 100
done

printf '\n--- Possible source checkouts (metadata only) ---\n'
for d in "$HOME_DIR/zeroclaw" "$HOME_DIR/ZeroClaw" "/opt/zeroclaw" "/usr/local/src/zeroclaw"; do
  [[ -d "$d/.git" ]] || continue
  printf '\nCheckout: %s\n' "$d"
  git -C "$d" rev-parse --short HEAD 2>/dev/null || true
  git -C "$d" branch --show-current 2>/dev/null || true
  git -C "$d" status --short 2>/dev/null | head -n 30 || true
done

printf '\n--- VM capacity (summary only) ---\n'
free -h 2>/dev/null || true
df -h "$HOME_DIR" 2>/dev/null | tail -n 1 || true

printf '\n=== AUDIT COMPLETE: nothing was changed or uploaded ===\n'
printf 'Review this output before preparing a sanitized snapshot. Do not send secrets or config contents.\n'
