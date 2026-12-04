# ZeroClaw DYSSH VM

This repository is the reviewed, version-controlled home for the ZeroClaw installation
running on the DYSSH Azure VM.

## Operating rule

1. Inspect the live VM first. Never overwrite the current installation before its paths,
   version, service unit and active configuration have been recorded.
2. Export only reviewed, non-secret configuration and custom assets. Do not commit API keys,
   auth profiles, pairing/gateway tokens, SSH keys, credential files, runtime memory, chat
   history, SQLite databases, logs or caches.
3. Review every snapshot diff before it is committed to `main`.
4. Develop and test a change in this repository, record the ZeroClaw upstream revision and
   exact VM version, then deploy a pinned commit over the existing SSH/Cloudflare path.
5. Back up the live config and binary before any deployment. Verify the service and a real
   smoke test after deployment. Keep a rollback command and previous version.

## Important: repository visibility

This repository was created as **public**. Change it to **Private** in GitHub
(Settings → General → Danger Zone → Change repository visibility) before committing any
VM-specific configuration, prompt, workspace or agent files.

## First step: read-only VM inventory

Connect to the Azure VM from DYSSH and run:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/audit-zeroclaw-vm.sh | bash
```

The script is read-only. It reports the installed ZeroClaw version, service metadata,
probable config/workspace locations and a filtered file-name inventory. It does not print
configuration contents, environment values, tokens or private keys, and it does not upload
anything. Send its output back for review before taking a snapshot.

## Repository layout

- `scripts/` — safe inventory, snapshot and deployment helpers.
- `vm-snapshot/` — reviewed and sanitized VM-specific settings only.
- `patches/` — reviewed changes against the pinned upstream ZeroClaw revision.
- `docs/` — deployment notes, inventory results and rollback instructions.

The official ZeroClaw project remains the upstream source:
https://github.com/zeroclaw-labs/zeroclaw

Do not treat a VM snapshot as upstream source code. The live binary version and its upstream
commit/tag must be identified before deciding whether this repository should carry an
upstream source mirror, a patch series, or only a configuration overlay.
