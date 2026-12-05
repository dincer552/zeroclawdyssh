# ZeroClaw DYSSH VM

Public, reviewed source and deployment repository for the ZeroClaw instance used by DYSSH.

## Public repository safety policy

This repository intentionally remains **public**. Therefore it must contain only:
- upstream source references and reviewed code changes,
- generic installation, audit, test and rollback scripts,
- sanitized example configuration with placeholder values,
- documentation that contains no private infrastructure details.

**Never commit live VM configuration, workspace contents, agent memory, chat history, SQLite databases, logs, runtime state, hostnames/IPs, user data, credentials, API keys, tokens, SSH keys, certificates or private endpoints.** The VM's actual configuration stays on the VM. The repository may hold only a sanitized template with placeholders; the export script stages an explicit three-file allowlist and automatically commits/pushes it to main.

## Current VM baseline (from read-only audit, 2026-12-04)

- Installed binary: Cargo user installation
- Version: `zeroclaw 0.9.0 (6c78ba5)`
- systemd unit: system-level ZeroClaw service
- Working directory: user's ZeroClaw data directory
- Service: loaded and running; unit is currently disabled for boot
- Config file exists with owner-only permissions; contents are intentionally not stored here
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

## Task orchestration

Long read-only tasks use ZeroClaw's native background-delegation control plane. `ops` hands these to a bounded `worker` agent, returns the task ID immediately, and stays available for new requests. The worker can read the ops workspace but cannot write files, run shell commands, or use Git. This is task management, not a FIFO message queue. The task control plane records status in SQLite; after a daemon restart, unfinished prior-process tasks are marked lost rather than replayed. See [task orchestration](docs/task-orchestration.md).

Apply the reviewed ZeroClaw 0.9.0 configuration and bridge update from the VM:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/apply-task-orchestration.sh | bash
```

## DYSSH agent status and restart controls

After the task-orchestration configuration has been applied, run this second installer on the VM as the same non-root SSH user that DYSSH uses (normally `azureuser`):

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/install-agent-controls.sh | bash
```

The installer:
- reads both installed runtimes: `dyssh-ai-agent.service` and `zeroclaw.service`;
- reports the DYSSH agent's explicit version, install reference and live source-file SHA-256 fingerprint;
- reports the actual `zeroclaw --version`, service state and source commit;
- installs a read-only status command at `/usr/local/libexec/dyssh-zeroclaw-agent-control.py`;
- adds exact sudoers command rules for restarting only `dyssh-ai-agent.service` or `zeroclaw.service` through that root-owned helper;
- validates sudoers and runs a status smoke test;
- does **not** restart either service or replace either runtime during installation.

The Android screen shows the DYSSH AI Agent version and service state as the primary runtime, and ZeroClaw as a separate service. Its restart button targets `dyssh-ai-agent.service`, which is the service used by the current Android chat/task API. It does not silently restart ZeroClaw.

### Android chat runtime

The Android chat uses the ZeroClaw `ops` agent through the VM-local A2A bridge. Prompts travel over the app's verified SSH/Cloudflare Access connection; the NVIDIA API key and gateway pairing token stay on the VM. The ZeroClaw updater installs and updates the bridge from stable releases.

The legacy `dyssh-ai-agent.service` worker is being retired from the Android chat path. After the updated APK and bridge release are available, the DYSSH deployment removes only that systemd unit and keeps its old source, NVIDIA config, SQLite database and checkpoints for rollback or later migration. New Android chats use per-conversation ZeroClaw history. The A2A request is synchronous; the old DYSSH task queue, cancel and checkpoint-resume controls do not apply.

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

## Conversation history

The private VM-side bridge retains at most 120 messages (60 user/assistant exchanges) or 64,000 characters per conversation. It sends only the latest 12 messages (up to 12,000 characters) to ZeroClaw as prompt context. Android loads 12 messages at a time and requests older pages on demand; the bridge keeps user/assistant pairs together. The CLI remains compatible with `--history`; optional paging flags are `--limit 12` and `--before <cursor>`.

This stored history is on the VM in the existing private bridge state file. No chat history is committed to this public repository or included in release archives.

## Zero AI köprü sağlık durumu

Android uygulaması bridge'in `--status` komutunu mevcut SSH profili üzerinden çalıştırarak köprü sürümünü, dosyanın çalıştırılabilirliğini, updater timer'ını, son updater sonucunu ve ZeroClaw servis durumunu sorgulayabilir. Bu salt okunur sorgu hiçbir servisi yeniden başlatmaz ve modele istek göndermez.

Updater her kontrolün sonucunu `~/.local/state/zeroclawdyssh-updater/status.json` dosyasına atomik olarak yazar. Dosyada yalnızca kontrol zamanı, kurulu/hedef sürüm, başarı/hata kodu ve kısa güvenli hata özeti bulunur; token, anahtar, prompt veya yanıt kaydedilmez. Dosya ve durum dizini yalnızca VM kullanıcısına açıktır.

Uçtan uca model yanıtı ayrı olarak, yalnızca kullanıcının başlattığı “Yanıtı test et” eylemiyle kontrol edilir. Test özel geçici bir conversation kimliği kullanır ve tamamlanınca geçmişi siler.

## Automatic ZeroClaw DYSSH updates

Install the updater on the VM as the normal SSH user (for example, azureuser):

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/install-release-updater.sh | bash
```

It checks stable GitHub Releases every 60 seconds and updates only the ZeroClaw integration. It preserves configuration, API keys, pairing data, memory, databases, and the separate DYSSH AI Agent. See [automatic update details](docs/automatic-updates.md).
