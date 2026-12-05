#!/usr/bin/env python3
"""Release updater for the ZeroClaw DYSSH integration; never handles live secrets."""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tarfile, tempfile, urllib.request

REPO = "dincer552/zeroclawdyssh"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
HOME = pathlib.Path.home()
STATE = HOME / ".local/state/zeroclawdyssh-updater/installed-version"
INSTALL = HOME / ".local/share/zeroclawdyssh"
BRIDGE = HOME / ".zeroclaw/dyssh-zeroclaw-bridge.py"
ALLOWED = {"bridge/zeroclaw_bridge.py", "scripts/task_orchestration.py", "scripts/dyssh_agent_control.py", "scripts/apply-task-orchestration.sh", "scripts/install-agent-controls.sh", "scripts/install-bridge.sh", "scripts/zeroclawdyssh-updater.py", "scripts/install-release-updater.sh"}

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DYSSH-ZeroClaw-Updater/1.0", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()

def main():
    if os.geteuid() == 0:
        raise RuntimeError("Run as the normal ZeroClaw service user, not root.")
    release = json.loads(get(API))
    tag = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not tag.startswith("v") or len(tag) > 64:
        raise RuntimeError("Latest GitHub release is not a valid stable version.")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if STATE.exists() and STATE.read_text().strip() == tag:
        print("Already current:", tag)
        return
    assets = {a["name"]: a["browser_download_url"] for a in release.get("assets", [])}
    archive_name = f"zeroclawdyssh-{tag}.tar.gz"
    if archive_name not in assets or "SHA256SUMS" not in assets:
        raise RuntimeError("Release archive or SHA256SUMS is missing.")
    with tempfile.TemporaryDirectory(prefix="dyssh-update-") as tmp:
        tmp = pathlib.Path(tmp)
        archive = tmp / archive_name
        archive.write_bytes(get(assets[archive_name]))
        sums = get(assets["SHA256SUMS"]).decode()
        expected = next((line.split()[0].lower() for line in sums.splitlines() if len(line.split()) == 2 and line.split()[1].lstrip("*") == archive_name), None)
        actual = hashlib.sha256(archive.read_bytes()).hexdigest()
        if not expected or actual != expected:
            raise RuntimeError("Release SHA-256 verification failed.")
        extracted = tmp / "extracted"
        extracted.mkdir()
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf.getmembers():
                p = pathlib.PurePosixPath(member.name)
                if p.is_absolute() or ".." in p.parts or not (member.isfile() or member.isdir()):
                    raise RuntimeError("Unsafe archive entry rejected.")
                if member.isfile() and not any(str(p) == name or str(p).endswith("/" + name) for name in ALLOWED):
                    raise RuntimeError("Unexpected package entry: " + member.name)
            tf.extractall(extracted)
        payload = extracted / "payload"
        stage = tmp / "stage"
        stage.mkdir()
        for rel in ALLOWED:
            src = payload / rel
            if src.is_file():
                dst = stage / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
        bridge = stage / "bridge/zeroclaw_bridge.py"
        if not bridge.is_file():
            raise RuntimeError("Release package does not contain bridge/zeroclaw_bridge.py")
        subprocess.run([sys.executable, "-m", "py_compile", str(bridge)], check=True)
        INSTALL.mkdir(parents=True, exist_ok=True)
        target = INSTALL / tag
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(stage, target)
        versions = sorted((p for p in INSTALL.iterdir() if p.is_dir() and p.name.startswith("v")), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in versions[2:]:
            shutil.rmtree(old, ignore_errors=True)
        BRIDGE.parent.mkdir(parents=True, exist_ok=True)
        new_bridge = BRIDGE.with_suffix(".py.new")
        shutil.copy2(target / "bridge/zeroclaw_bridge.py", new_bridge)
        os.chmod(new_bridge, 0o600)
        os.replace(new_bridge, BRIDGE)
        STATE.write_text(tag + "\n")
        STATE.chmod(0o600)
        print(f"Installed {tag} ({actual[:12]}).")
        subprocess.run(["sudo", "-n", "/bin/systemctl", "restart", "zeroclaw.service"], check=True)
        subprocess.run(["/bin/systemctl", "is-active", "--quiet", "zeroclaw.service"], check=True)
        print("ZeroClaw is active. DYSSH AI Agent was not restarted.")

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Updater error:", exc, file=sys.stderr)
        sys.exit(1)
