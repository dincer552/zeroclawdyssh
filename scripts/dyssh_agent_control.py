#!/usr/bin/env python3
"""Read ZeroClaw runtime metadata and perform one narrowly scoped restart action."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

CONTROL_VERSION = "1.0.0"
SERVICE_NAME = "zeroclaw.service"
MANIFEST_PATH = Path("/usr/local/share/dyssh-zeroclaw/manifest.json")
DEFAULT_BINARY = Path("/home/azureuser/.cargo/bin/zeroclaw")


def _run(args: list[str], timeout: int = 10) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _manifest() -> dict[str, Any]:
    try:
        value = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _service_properties() -> dict[str, str]:
    systemctl = shutil.which("systemctl") or "/usr/bin/systemctl"
    result = _run(
        [
            systemctl,
            "show",
            SERVICE_NAME,
            "--no-pager",
            "-p", "LoadState",
            "-p", "ActiveState",
            "-p", "SubState",
            "-p", "UnitFileState",
            "-p", "MainPID",
        ]
    )
    if result.returncode != 0:
        return {"LoadState": "unknown", "ActiveState": "unknown"}
    properties: dict[str, str] = {}
    for line in result.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            properties[key] = value
    return properties


def status_payload() -> dict[str, Any]:
    manifest = _manifest()
    binary_value = manifest.get("zeroclaw_binary")
    binary = Path(binary_value) if isinstance(binary_value, str) and binary_value else DEFAULT_BINARY
    version_result = _run([str(binary), "--version"], timeout=10) if binary.is_file() else None
    version = ""
    if version_result is not None:
        version = (version_result.stdout or version_result.stderr).strip().splitlines()[0:1]
        version = version[0] if version else ""

    properties = _service_properties()
    if not version:
        return {
            "ok": False,
            "error": "ZeroClaw binary/version could not be read.",
            "integration_version": CONTROL_VERSION,
            "source_commit": str(manifest.get("source_commit", "unknown")),
            "service_state": properties.get("ActiveState", "unknown"),
        }

    return {
        "ok": True,
        "agent_version": version,
        "integration_version": str(manifest.get("integration_version", CONTROL_VERSION)),
        "source_commit": str(manifest.get("source_commit", "unknown")),
        "service_state": properties.get("ActiveState", "unknown"),
        "service_sub_state": properties.get("SubState", "unknown"),
        "service_enabled": properties.get("UnitFileState", "unknown"),
        "service_loaded": properties.get("LoadState", "unknown") == "loaded",
        "service_active": properties.get("ActiveState") == "active",
        "main_pid": int(properties.get("MainPID", "0") or "0"),
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def restart_payload() -> dict[str, Any]:
    if os.geteuid() != 0:
        return {"ok": False, "error": "Restart must be run through the approved sudo rule."}

    systemctl = shutil.which("systemctl") or "/usr/bin/systemctl"
    result = _run([systemctl, "restart", SERVICE_NAME], timeout=60)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        return {"ok": False, "error": (detail or "systemd restart failed")[:400]}

    deadline = time.monotonic() + 45
    payload: dict[str, Any] = {}
    while time.monotonic() < deadline:
        payload = status_payload()
        if payload.get("ok") and payload.get("service_active"):
            payload["restarted"] = True
            return payload
        time.sleep(1)

    return {
        "ok": False,
        "restarted": False,
        "error": "ZeroClaw did not become active within 45 seconds.",
        "service_state": payload.get("service_state", "unknown"),
        "agent_version": payload.get("agent_version", ""),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in {"status", "restart"}:
        print(json.dumps({"ok": False, "error": "Usage: agent-control.py status|restart"}))
        return 2

    try:
        payload = status_payload() if argv[1] == "status" else restart_payload()
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        payload = {"ok": False, "error": str(error)[:400]}
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
