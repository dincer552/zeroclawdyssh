#!/usr/bin/env python3
"""Release updater for the ZeroClaw DYSSH integration; never handles live secrets."""
import datetime, hashlib, json, os, pathlib, shutil, subprocess, sys, tarfile, tempfile, urllib.request

REPO = "dincer552/zeroclawdyssh"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
HOME = pathlib.Path.home()
STATE = HOME / ".local/state/zeroclawdyssh-updater/installed-version"
STATUS = HOME / ".local/state/zeroclawdyssh-updater/status.json"
TARGET_VERSION = ""
INSTALL = HOME / ".local/share/zeroclawdyssh"
BRIDGE = HOME / ".zeroclaw/dyssh-zeroclaw-bridge.py"
ALLOWED = {"bridge/zeroclaw_bridge.py", "scripts/task_orchestration.py", "scripts/dyssh_agent_control.py", "scripts/apply-task-orchestration.sh", "scripts/install-agent-controls.sh", "scripts/install-bridge.sh", "scripts/zeroclawdyssh-updater.py", "scripts/install-release-updater.sh"}



def _utc_now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _read_installed_version():
    try:
        return STATE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _write_status(result, installed_version, target_version, error_code="", error_summary=""):
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(STATUS.parent, 0o700)
    payload = {
        "checked_at": _utc_now(),
        "result": result,
        "installed_version": installed_version,
        "target_version": target_version,
        "error_code": error_code,
        "error_summary": error_summary,
    }
    temporary = STATUS.with_name(STATUS.name + ".tmp." + str(os.getpid()))
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False)
        stream.write("\\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, STATUS)
    os.chmod(STATUS, 0o600)


def _safe_error(exc):
    detail = str(exc).lower()
    if "unexpected package entry" in detail:
        return "package_rejected", "Release arşivindeki beklenmeyen dosya reddedildi."
    if "sha-256" in detail or "checksum" in detail:
        return "checksum_failed", "Release checksum doğrulaması başarısız."
    if "unsafe archive" in detail:
        return "unsafe_archive", "Güvenli olmayan arşiv içeriği reddedildi."
    if "archive or sha256sums is missing" in detail:
        return "release_asset_missing", "Release arşivi veya checksum dosyası bulunamadı."
    if isinstance(exc, (urllib.error.URLError, urllib.error.HTTPError, TimeoutError)):
        return "release_download_failed", "GitHub Release'e erişilemedi."
    if "zeroclaw.service" in detail:
        return "service_restart_failed", "ZeroClaw servisi yeniden başlatılamadı veya aktif olmadı."
    return "updater_error", "Updater işlemi tamamlanamadı."

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "DYSSH-ZeroClaw-Updater/1.0", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read()

def _update():
    global TARGET_VERSION
    if os.geteuid() == 0:
        raise RuntimeError("Run as the normal ZeroClaw service user, not root.")
    release = json.loads(get(API))
    tag = release.get("tag_name", "")
    if release.get("draft") or release.get("prerelease") or not tag.startswith("v") or len(tag) > 64:
        raise RuntimeError("Latest GitHub release is not a valid stable version.")
    TARGET_VERSION = tag
    STATE.parent.mkdir(parents=True, exist_ok=True)
    if STATE.exists() and STATE.read_text().strip() == tag:
        _write_status("success", tag, tag)
        print("Already current:", tag)
        return tag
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
        _write_status("success", tag, tag)
        print("ZeroClaw is active. DYSSH AI Agent was not restarted.")
    return tag

def main():
    try:
        _update()
        return 0
    except Exception as exc:
        error_code, error_summary = _safe_error(exc)
        try:
            _write_status("error", _read_installed_version(), TARGET_VERSION, error_code, error_summary)
        except OSError:
            pass
        print("Updater error [" + error_code + "]: " + error_summary, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
