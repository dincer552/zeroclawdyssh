# ZeroClaw DYSSH VM

VM-side configuration and deployment helpers for the ZeroClaw runtime used by DYSSH.

## Runtime architecture

DYSSH Android chats directly with ZeroClaw's native Gateway WebSocket:

- Public endpoint: `https://zeroclaw.dinceryuksek.com`
- WebSocket path: `/ws/chat?agent=ops&session_id=<uuid>`
- VM origin: `http://127.0.0.1:42617`
- Authentication: ZeroClaw pairing token, stored by DYSSH in Android Keystore
- Initial pairing code: fetched through the existing authenticated SSH connection
- NVIDIA NIM API key: remains only in the VM's ZeroClaw configuration

The Gateway stays bound to loopback. Do not open port 42617 in the Azure NSG. Cloudflare Tunnel publishes the hostname to the loopback service.

## One-time VM migration

Run this only after the new DYSSH APK has successfully connected to the Gateway:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/cleanup/remove-legacy-bridge/scripts/migrate-native-websocket.sh | bash
```

The migration:
- disables the old A2A server and ops A2A publication;
- removes the Python SSH bridge and its old token/history state;
- disables and removes the 60-second bridge release updater;
- removes the updater's obsolete sudoers grant;
- restarts ZeroClaw and verifies loopback port 42617.

It preserves ZeroClaw, NVIDIA NIM configuration/API keys, memory, workspace, SQLite session database, and ops/worker prompts. It does not create backups.

## Task orchestration

The ops/worker task orchestration remains a native ZeroClaw capability. The worker stays bounded and read-only. Apply its reviewed configuration with:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/apply-task-orchestration.sh | bash
```

This script no longer installs an A2A bridge.

## VM status and restart controls

Install the restricted ZeroClaw status/restart helper as the normal SSH user:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/install-agent-controls.sh | bash
```

The helper reports ZeroClaw version and service state. Its sudoers rule permits only the ZeroClaw restart command through the root-owned helper.

## Repository safety

Never commit live VM configuration, memory, workspace contents, chat history, SQLite databases, logs, hostnames/IPs, credentials, API keys, tokens, SSH keys or certificates. The repository contains only reviewed scripts and sanitized templates.

Official upstream: https://github.com/zeroclaw-labs/zeroclaw
