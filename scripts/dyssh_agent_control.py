#!/usr/bin/env python3
"""Read DYSSH/ZeroClaw runtime metadata and perform restricted service restarts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

CONTROL_VERSION = "1.1.0"
DYSSH_SERVICE = "dyssh-ai-agent.service"
ZEROCLAW_SERVICE = "zeroclaw.service"
DYSSH_MANIFEST_PATH = Path("/usr/local/share/dyssh-ai/manifest.json")
DYSSH_AGENT_PATH = Path("/opt/dyssh-ai/agent.py")
ZEROCLAW_MANIFEST_PATH = Path("/usr/local/share/dyssh-zeroclaw/manifest.json")
DEFAULT_ZEROCLAW_BINARY = Path("/home/azureuser/.cargo/bin/zeroclaw")


def _run(args: list[str], timeout: int = 10) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _service_properties(service_name: str) -> dict[str, str]:
    systemctl = shutil.which("systemctl") or "/usr/bin/systemctl"
    result = _run([
        systemctl, "show", service_name, "--no-pager",
        "-p", "LoadState", "-p", "ActiveState", "-p", "SubState",
        "-p", "UnitFileState", "-p", "MainPID",
    ])
    if result.returncode != 0:
        return {"LoadState": "unknown", "ActiveState": "unknown"}
    properties: dict[str, str] = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            properties[key] = value
    return properties


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as source:
            for block in iter(lambda: source.read(65_536), b""):
                digest.update(block)
    except OSError:
        return ""
    return digest.hexdigest()


def _dyssh_agent_version(manifest: dict[str, Any]) -> str:
    version = manifest.get("agent_version")
    if isinstance(version, str) and version.strip():
        return version.strip()
    try:
        source = DYSSH_AGENT_PATH.read_text(encoding="utf-8")
    except OSError:
        return ""
    match = re.search(r"""^AGENT_VERSION\s*=\s*["']([^"']+)["']""", source, re.MULTILINE)
    return match.group(1) if match else ""


def _zeroclaw_info() -> dict[str, Any]:
    manifest = _read_manifest(ZEROCLAW_MANIFEST_PATH)
    binary_value = manifest.get("zeroclaw_binary")
    binary = Path(binary_value) if isinstance(binary_value, str) and binary_value else DEFAULT_ZEROCLAW_BINARY
    version_result = _run([str(binary), "--version"], timeout=10) if binary.is_file() else None
    version = ""
    if version_result is not None and version_result.returncode == 0:
        version_lines = (version_result.stdout or version_result.stderr).strip().splitlines()
        version = version_lines[0] if version_lines else ""
    properties = _service_properties(ZEROCLAW_SERVICE)
    return {
        "version": version or "not-installed",
        "service_state": properties.get("ActiveState", "unknown"),
        "service_sub_state": properties.get("SubState", "unknown"),
        "service_enabled": properties.get("UnitFileState", "unknown"),
        "service_loaded": properties.get("LoadState") == "loaded",
        "service_active": properties.get("ActiveState") == "active",
        "main_pid": int(properties.get("MainPID", "0") or "0"),
        "source_commit": str(manifest.get("source_commit", "unknown")),
    }


def status_payload() -> dict[str, Any]:
    dyssh_manifest = _read_manifest(DYSSH_MANIFEST_PATH)
    dyssh_properties = _service_properties(DYSSH_SERVICE)
    dyssh_version = _dyssh_agent_version(dyssh_manifest)
    dyssh_fingerprint = _file_sha256(DYSSH_AGENT_PATH)
    zero = _zeroclaw_info()

    dyssh_present = DYSSH_AGENT_PATH.is_file() or dyssh_properties.get("LoadState") == "loaded"
    zero_present = zero["version"] != "not-installed" or zero["service_loaded"]
    if not dyssh_present and not zero_present:
        return {
            "ok": False,
            "error": "Neither DYSSH AI Agent nor ZeroClaw runtime was found.",
            "integration_version": CONTROL_VERSION,
        }

    return {
        "ok": True,
        "integration_version": CONTROL_VERSION,
        "dyssh_agent_version": dyssh_version or "unknown",
        "dyssh_agent_source_ref": str(dyssh_manifest.get("source_ref", "unknown")),
        "dyssh_agent_source_commit": str(dyssh_manifest.get("source_commit", "unknown")),
        "dyssh_agent_installed_at": str(dyssh_manifest.get("installed_at_utc", "unknown")),
        "dyssh_agent_fingerprint": dyssh_fingerprint,
        "dyssh_agent_service_state": dyssh_properties.get("ActiveState", "unknown"),
        "dyssh_agent_service_sub_state": dyssh_properties.get("SubState", "unknown"),
        "dyssh_agent_service_enabled": dyssh_properties.get("UnitFileState", "unknown"),
        "dyssh_agent_service_loaded": dyssh_properties.get("LoadState") == "loaded",
        "dyssh_agent_service_active": dyssh_properties.get("ActiveState") == "active",
        "dyssh_agent_main_pid": int(dyssh_properties.get("MainPID", "0") or "0"),
        "zeroclaw_version": zero["version"],
        "zeroclaw_service_state": zero["service_state"],
        "zeroclaw_service_sub_state": zero["service_sub_state"],
        "zeroclaw_service_enabled": zero["service_enabled"],
        "zeroclaw_service_loaded": zero["service_loaded"],
        "zeroclaw_service_active": zero["service_active"],
        "zeroclaw_main_pid": zero["main_pid"],
        "zeroclaw_source_commit": zero["source_commit"],
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def restart_payload(target: str) -> dict[str, Any]:
    services = {"dyssh-agent": DYSSH_SERVICE, "zeroclaw": ZEROCLAW_SERVICE}
    if target not in services:
        return {"ok": False, "error": "Unsupported service target."}
    if os.geteuid() != 0:
        return {"ok": False, "error": "Restart must be run through the approved sudo rule."}

    service_name = services[target]
    systemctl = shutil.which("systemctl") or "/usr/bin/systemctl"
    result = _run([systemctl, "restart", service_name], timeout=60)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return {"ok": False, "error": (detail or f"{service_name} restart failed")[:400]}

    deadline = time.monotonic() + 45
    properties: dict[str, str] = {}
    while time.monotonic() < deadline:
        properties = _service_properties(service_name)
        if properties.get("ActiveState") == "active":
            payload = status_payload()
            payload["restarted_service"] = service_name
            payload["restarted"] = True
            return payload
        time.sleep(1)

    return {
        "ok": False,
        "restarted": False,
        "restarted_service": service_name,
        "error": f"{service_name} did not become active within 45 seconds.",
        "service_state": properties.get("ActiveState", "unknown"),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in {"status", "restart", "restart-dyssh-agent", "restart-zeroclaw"}:
        print(json.dumps({
            "ok": False,
            "error": "Usage: agent-control.py status|restart-dyssh-agent|restart-zeroclaw",
        }))
        return 2

    try:
        if argv[1] == "status":
            payload = status_payload()
        else:
            # Legacy restart command remains a ZeroClaw alias.
            target = "zeroclaw" if argv[1] in {"restart", "restart-zeroclaw"} else "dyssh-agent"
            payload = restart_payload(target)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        payload = {"ok": False, "error": str(error)[:400]}
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
