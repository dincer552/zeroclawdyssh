# ZeroClaw DYSSH VM

Public, reviewed source and deployment repository for the ZeroClaw instance used by DYSSH.

## Public repository safety policy

This repository intentionally remains **public**. Therefore it must contain only:
- upstream source references and reviewed code changes,
- generic installation, audit, test and rollback scripts,
- sanitized example configuration with placeholder values,
- documentation that contains no private infrastructure details.

**Never commit live VM configuration, workspace contents, agent memory, chat history, SQLite databases, logs, runtime state, hostnames/IPs, user data, credentials, API keys, tokens, SSH keys, certificates or private endpoints.** The VM's actual configuration stays on the VM. The repository may hold only a manually reviewed template with placeholders.

## Current VM baseline (from read-only audit, 2026-12-04)

- Installed binary: `/home/azureuser/.cargo/bin/zeroclaw`
- Version: `zeroclaw 0.9.0 (6c78ba5)`
- systemd unit: `/etc/systemd/system/zeroclaw.service`
- Working directory: `/home/azureuser/.zeroclaw`
- Service: loaded and running; unit is currently disabled for boot
- Config file exists at `~/.zeroclaw/config.toml`, mode `600`; contents are intentionally not stored here
- VM memory: approximately 0.9 GiB RAM, 2 GiB swap
- Root disk: approximately 61 GiB total, 30% used

The inventory did not find a source checkout in the usual locations. The installed binary is therefore the current runtime baseline; do not assume it matches the latest upstream source.

## Workflow

1. Inspect the live VM before every change. Do not overwrite its current installation.
2. Keep the live `config.toml`, runtime database, memory and workspace on the VM.
3. Create a sanitized example/template only after reviewing the actual configuration structure. Replace every secret and private value with placeholders.
4. Identify the exact upstream ZeroClaw tag/commit corresponding to the installed binary before building or upgrading.
5. Develop and test changes in this repository, pin the upstream revision, and deploy only a reviewed commit over SSH.
6. Back up the live binary and configuration locally on the VM before deployment.
7. Verify service health and a smoke test; retain a tested rollback path.

## First inventory

Read-only audit:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/audit-zeroclaw-vm.sh | bash
```

The script reports metadata and filtered names only. It does not print config contents or upload anything.

## Layout

- `scripts/` — safe audit, snapshot and deployment helpers
- `vm-snapshot/` — sanitized templates only; never raw VM snapshots
- `patches/` — reviewed changes against a pinned upstream ZeroClaw revision
- `docs/` — deployment notes and rollback instructions

Official upstream: https://github.com/zeroclaw-labs/zeroclaw
