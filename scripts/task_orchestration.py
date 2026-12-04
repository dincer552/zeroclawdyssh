#!/usr/bin/env python3
"""Apply the reviewed DYSSH task-orchestration settings to ZeroClaw 0.9.0."""

from __future__ import annotations

import argparse
import os
import re
import stat
import tomllib
from pathlib import Path

_ANY_TABLE_RE = re.compile(r"^\s*\[{1,2}.+\]{1,2}\s*(?:#.*)?$")

OPS_PROMPT_MARKERS = ("<!-- DYSSH-TASK-ORCHESTRATION:START -->", "<!-- DYSSH-TASK-ORCHESTRATION:END -->")


def _set_table_values(text: str, table: str, values: dict[str, str]) -> str:
    lines = text.splitlines()
    header = f"[{table}]"
    matches = [i for i, line in enumerate(lines) if line.strip() == header]
    if len(matches) > 1:
        raise ValueError(f"Duplicate TOML table: {table}")

    if matches:
        start = matches[0]
        end = len(lines)
        for i in range(start + 1, len(lines)):
            if _ANY_TABLE_RE.match(lines[i]):
                end = i
                break
    else:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend([header])
        start = len(lines) - 1
        end = len(lines)

    for key, toml_value in values.items():
        assignment = re.compile(rf"^\s*{re.escape(key)}\s*=")
        found = [i for i in range(start + 1, end) if assignment.match(lines[i])]
        if len(found) > 1:
            raise ValueError(f"Duplicate key {key!r} in [{table}]")
        if found:
            index = found[0]
            rhs = lines[index].split("=", 1)[1].strip()
            if rhs.startswith("[") and not rhs.endswith("]"):
                raise ValueError(f"Refusing to replace a multiline value: [{table}].{key}")
            lines[index] = f"{key} = {toml_value}"
        else:
            lines.insert(end, f"{key} = {toml_value}")
            end += 1

    return "\n".join(lines).rstrip() + "\n"


def apply_config_text(text: str) -> str:
    """Return a TOML-valid config with bounded read-only worker delegation."""
    parsed = tomllib.loads(text)
    agents = parsed.get("agents", {})
    ops = agents.get("ops")
    if not isinstance(ops, dict):
        raise ValueError("Expected the existing [agents.ops] entry.")
    if ops.get("model_provider") != "nvidia.nim":
        raise ValueError("The existing ops provider is not nvidia.nim; refusing an unreviewed migration.")

    expected_target = [{"agent": "worker", "mode": "bounded"}]
    existing_targets = ops.get("delegates")
    if existing_targets is not None and existing_targets != expected_target:
        raise ValueError("[agents.ops].delegates already contains other targets; refusing to overwrite them.")

    worker_existing = agents.get("worker")
    if isinstance(worker_existing, dict):
        expected = {
            "model_provider": "nvidia.nim",
            "risk_profile": "worker_readonly",
            "runtime_profile": "worker",
        }
        conflicts = [key for key, value in expected.items()
                     if key in worker_existing and worker_existing[key] != value]
        if conflicts:
            raise ValueError("The worker alias already exists with different settings: " + ", ".join(conflicts))

    text = _set_table_values(text, "agents.ops", {
        "delegate_same_risk_profile": "false",
        **({"delegates": '[{ agent = "worker", mode = "bounded" }]'} if existing_targets is None else {}),
    })
    text = _set_table_values(text, "risk_profiles.ops.delegation_policy", {
        "mode": '"allow"',
    })
    text = _set_table_values(text, "runtime_profiles.ops", {
        "max_tool_iterations": "8",
        "max_execution_tree_iterations": "12",
        "parallel_tools": "true",
    })
    text = _set_table_values(text, "agents.worker", {
        "enabled": "true",
        "model_provider": '"nvidia.nim"',
        "risk_profile": '"worker_readonly"',
        "runtime_profile": '"worker"',
        "delegate_same_risk_profile": "false",
    })
    text = _set_table_values(text, "agents.worker.workspace.access", {
        "ops": '"read"',
    })
    text = _set_table_values(text, "risk_profiles.worker_readonly", {
        "level": '"supervised"',
        "workspace_only": "true",
        "allowed_commands": "[]",
        "allowed_roots": "[]",
        "forbidden_paths": '["/etc", "/root"]',
        "require_approval_for_medium_risk": "true",
        "block_high_risk_commands": "true",
        "auto_approve": '["file_read", "glob_search", "web_search_tool_tool", "web_fetch"]',
        "always_ask": "[]",
        "allowed_tools": '["file_read", "glob_search", "web_search_tool_tool", "web_fetch"]',
        "excluded_tools": '["shell", "file_write", "file_edit", "delegate", "spawn_subagent", "git_operations", "git_forge"]',
    })
    text = _set_table_values(text, "risk_profiles.worker_readonly.delegation_policy", {
        "mode": '"forbidden"',
    })
    text = _set_table_values(text, "runtime_profiles.worker", {
        "agentic": "true",
        "max_tool_iterations": "8",
        "max_execution_tree_iterations": "10",
        "max_actions_per_hour": "8",
        "max_cost_per_day_cents": "250",
        "agentic_timeout_secs": "300",
        "shell_timeout_secs": "15",
        "max_context_tokens": "16000",
        "max_tool_result_chars": "12000",
        "max_history_messages": "20",
        "parallel_tools": "true",
    })

    # Validate both syntax and the effective security boundaries before writing.
    result = tomllib.loads(text)
    worker = result["agents"]["worker"]
    if worker["workspace"]["access"].get("ops") != "read":
        raise ValueError("Worker must retain read-only access to the ops workspace.")
    worker_risk = result["risk_profiles"]["worker_readonly"]
    if set(worker_risk["allowed_tools"]) != {"file_read", "glob_search", "web_search_tool_tool", "web_fetch"}:
        raise ValueError("Worker tool allowlist is not the expected read-only set.")
    if not worker_risk["workspace_only"] or worker_risk["allowed_commands"]:
        raise ValueError("Worker filesystem or shell restrictions were not applied.")
    if set(worker_risk["auto_approve"]) != {"file_read", "glob_search", "web_search_tool_tool", "web_fetch"}:
        raise ValueError("Worker must auto-approve only its explicitly allowed read-only tools.")
    if result["risk_profiles"]["worker_readonly"]["delegation_policy"]["mode"] != "forbidden":
        raise ValueError("Worker delegation must remain disabled.")
    return text


def _install_managed_prompt(path: Path, source: Path) -> None:
    content = source.read_text(encoding="utf-8").strip()
    start, end = OPS_PROMPT_MARKERS
    if start in content or end in content:
        raise ValueError(f"Prompt template must not contain reserved markers: {source}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    has_start, has_end = start in previous, end in previous
    if has_start != has_end:
        raise ValueError(f"Incomplete managed prompt markers in {path}")
    block = f"{start}\n{content}\n{end}"
    if has_start:
        prefix, remainder = previous.split(start, 1)
        _, suffix = remainder.split(end, 1)
        updated = prefix.rstrip() + "\n\n" + block + suffix
    else:
        updated = previous.rstrip() + ("\n\n" if previous.strip() else "") + block + "\n"
    temporary = path.with_name(path.name + f".tmp.{os.getpid()}")
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o600
    with temporary.open("w", encoding="utf-8") as file:
        file.write(updated.rstrip() + "\n")
        file.flush()
        os.fsync(file.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def apply(config: Path, ops_prompt: Path, worker_prompt: Path) -> None:
    original = config.read_text(encoding="utf-8")
    updated = apply_config_text(original)
    mode = stat.S_IMODE(config.stat().st_mode)
    temporary = config.with_name(config.name + f".tmp.{os.getpid()}")
    with temporary.open("w", encoding="utf-8") as file:
        file.write(updated)
        file.flush()
        os.fsync(file.fileno())
    os.chmod(temporary, mode)
    os.replace(temporary, config)
    _install_managed_prompt(config.parent / "agents" / "ops" / "workspace" / "AGENTS.md", ops_prompt)
    _install_managed_prompt(config.parent / "agents" / "worker" / "workspace" / "AGENTS.md", worker_prompt)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--ops-prompt", type=Path, required=True)
    parser.add_argument("--worker-prompt", type=Path, required=True)
    args = parser.parse_args()
    try:
        apply(args.config, args.ops_prompt, args.worker_prompt)
    except (OSError, ValueError, tomllib.TOMLDecodeError) as error:
        parser.exit(1, f"task-orchestration: {error}\n")
    print("Task orchestration config and managed agent prompts installed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
