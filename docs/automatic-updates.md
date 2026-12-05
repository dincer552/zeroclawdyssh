# Automatic ZeroClaw DYSSH updates

The VM updater checks the latest stable GitHub Release in dincer552/zeroclawdyssh every 60 seconds. Releases are created by .github/workflows/release.yml from semantic version tags such as v1.0.0.

Each release contains an allowlisted archive and SHA256SUMS. The updater verifies the archive hash, rejects unsafe or unexpected archive entries, validates Python syntax, installs a versioned integration snapshot, atomically replaces only ~/.zeroclaw/dyssh-zeroclaw-bridge.py, records the installed tag, and restarts only zeroclaw.service. It retains the latest two package snapshots.

It does not overwrite or delete:
- ~/.zeroclaw/config.toml or NVIDIA NIM credentials
- Android pairing tokens, gateway authentication or certificates
- ZeroClaw memory, workspace, sessions or runtime databases
- /opt/dyssh-ai/agent.py or /var/lib/dyssh-ai
- logs, SSH keys or unrelated services

The installer creates a systemd user timer (first check after 90 seconds, then every 60 seconds), enables user lingering, and adds one exact sudoers permission for restarting zeroclaw.service.

Install on the VM as the normal SSH user:

```bash
curl -fsSL https://raw.githubusercontent.com/dincer552/zeroclawdyssh/main/scripts/install-release-updater.sh | bash
```

Check status:

```bash
systemctl --user status zeroclawdyssh-updater.timer --no-pager
systemctl --user list-timers --all | grep zeroclawdyssh
journalctl --user -u zeroclawdyssh-updater.service -n 50 --no-pager
cat ~/.local/state/zeroclawdyssh-updater/installed-version
```

Every successful update to main runs validation and publishes a new stable release automatically. The release workflow archive includes the bridge, updater, and installer scripts. The VM updater installs that release on its next 60-second check. This updater updates ZeroClaw integration only, not the separate DYSSH Android app or private DYSSH VM agent.
