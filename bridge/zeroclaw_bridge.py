#!/usr/bin/env python3
"""Private SSH-side bridge from DYSSH to the ZeroClaw localhost A2A API."""

from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path

GATEWAY_URL = "http://127.0.0.1:42617"
AGENT_ALIAS = "ops"
MAX_PROMPT_BYTES = 16384
DEFAULT_HISTORY_PAGE_SIZE = 12
MAX_HISTORY_PAGE_SIZE = 40
MAX_STORED_HISTORY_MESSAGES = 120
MAX_STORED_HISTORY_CHARS = 64_000
REQUEST_TIMEOUT_SECONDS = 270
HOME = Path.home()
ZEROCLAW_BINARY = HOME / ".cargo" / "bin" / "zeroclaw"
TOKEN_PATH = HOME / ".zeroclaw" / "dyssh-android" / "gateway-token.json"
BRIDGE_PATH = HOME / ".zeroclaw" / "dyssh-zeroclaw-bridge.py"
UPDATER_STATE_PATH = HOME / ".local" / "state" / "zeroclawdyssh-updater" / "installed-version"
UPDATER_STATUS_PATH = HOME / ".local" / "state" / "zeroclawdyssh-updater" / "status.json"


class BridgeError(Exception):
    pass


def _request_json(
    path: str,
    *,
    payload: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> dict:
    request_headers = {"Accept": "application/json"}
    request_headers.update(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        GATEWAY_URL + path,
        data=data,
        headers=request_headers,
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(65_537)
    except urllib.error.HTTPError as error:
        if path == "/pair" and error.code in (400, 403):
            raise BridgeError("ZeroClaw pairing failed; check the gateway pairing code.") from None
        if error.code == 401:
            raise BridgeError("ZeroClaw gateway rejected its VM-local pairing token.") from None
        if error.code == 404 and path.startswith("/a2a/"):
            raise BridgeError(
                "ZeroClaw A2A is disabled or ops is unpublished; enable a2a.server "
                "and agents.ops.a2a.published on the VM."
            ) from None
        raise BridgeError(f"ZeroClaw gateway returned HTTP {error.code}.") from None
    except (TimeoutError, urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", None)
        if isinstance(reason, TimeoutError) or isinstance(error, TimeoutError):
            raise BridgeError("ZeroClaw gateway request timed out.") from None
        raise BridgeError("Cannot reach the ZeroClaw gateway at 127.0.0.1:42617.") from None

    if len(body) > 65_536:
        raise BridgeError("ZeroClaw gateway response exceeded the size limit.")
    try:
        parsed = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BridgeError("ZeroClaw gateway returned invalid JSON.") from None
    if not isinstance(parsed, dict):
        raise BridgeError("ZeroClaw gateway returned an unexpected response.")
    return parsed


def _read_state() -> dict:
    try:
        state = json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError):
        raise BridgeError("The VM-local ZeroClaw state file cannot be read.") from None
    return state if isinstance(state, dict) else {}


@contextmanager
def _state_lock():
    """Serialize read-modify-write operations across concurrent bridge processes."""
    lock_file = None
    try:
        TOKEN_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(TOKEN_PATH.parent, 0o700)
        lock_path = TOKEN_PATH.with_name("gateway-token.lock")
        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        lock_file = os.fdopen(descriptor, "r+")
        os.chmod(lock_path, 0o600)
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        yield
    except OSError:
        raise BridgeError("Could not lock the private ZeroClaw state on the VM.") from None
    finally:
        if lock_file is not None:
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            finally:
                lock_file.close()


def _write_state(state: dict) -> None:
    try:
        TOKEN_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(TOKEN_PATH.parent, 0o700)
        temporary_path = TOKEN_PATH.with_name(f"{TOKEN_PATH.name}.tmp.{os.getpid()}")
        descriptor = os.open(temporary_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as state_file:
            json.dump(state, state_file, ensure_ascii=False)
            state_file.write("\n")
            state_file.flush()
            os.fsync(state_file.fileno())
        os.replace(temporary_path, TOKEN_PATH)
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        raise BridgeError("Could not save the private ZeroClaw state on the VM.") from None


def _save_token(token: str) -> None:
    with _state_lock():
        state = _read_state()
        state["token"] = token
        _write_state(state)


def _load_token() -> str | None:
    token = _read_state().get("token")
    if token is not None and (not isinstance(token, str) or not token):
        raise BridgeError("The VM-local ZeroClaw pairing token is invalid.")
    return token


def _load_all_history(conversation_id: str = "default") -> list[dict[str, str]]:
    state = _read_state()
    if conversation_id == "default":
        history = state.get("history", [])
    else:
        conversations = state.get("conversations", {})
        history = conversations.get(conversation_id, []) if isinstance(conversations, dict) else []
    if not isinstance(history, list):
        return []
    messages = [
        {"role": item["role"], "text": item["text"]}
        for item in history
        if isinstance(item, dict)
        and item.get("role") in {"user", "assistant"}
        and isinstance(item.get("text"), str)
    ]
    # History is persisted as complete user/assistant exchanges. Drop any
    # malformed legacy edge records so pagination never starts mid-exchange.
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    if len(messages) % 2:
        messages.pop()
    return messages


def _load_history(conversation_id: str = "default") -> list[dict[str, str]]:
    """Return only the recent context window sent back to ZeroClaw."""
    history = _load_all_history(conversation_id)[-12:]
    if history and history[0]["role"] != "user":
        history = history[1:]
    while sum(len(item["text"]) for item in history) > 12_000 and len(history) > 2:
        history = history[2:]
    return history


def history_page(conversation_id: str = "default", limit: int = DEFAULT_HISTORY_PAGE_SIZE, before: int | None = None) -> dict:
    conversation_id = _normalize_conversation_id(conversation_id)
    try:
        page_size = max(2, min(MAX_HISTORY_PAGE_SIZE, int(limit)))
        cursor = None if before is None else max(0, int(before))
    except (TypeError, ValueError):
        raise BridgeError("The history page cursor or size is invalid.") from None
    if page_size % 2:
        page_size -= 1

    history = _load_all_history(conversation_id)
    end = len(history) if cursor is None else min(cursor, len(history))
    if end % 2:
        end -= 1
    start = max(0, end - page_size)
    if start % 2:
        start -= 1
    messages = history[start:end]
    has_more = start > 0
    return {
        "ok": True,
        "messages": messages,
        "has_more": has_more,
        "next_cursor": start if has_more else None,
        "total_messages": len(history),
    }


def _save_exchange(prompt: str, answer: str, conversation_id: str = "default") -> None:
    # Lock the complete read-modify-write sequence so parallel replies cannot
    # overwrite one another's conversation history.
    with _state_lock():
        state = _read_state()
        history = _load_all_history(conversation_id)
        history.extend([{"role": "user", "text": prompt}, {"role": "assistant", "text": answer}])
        while len(history) > MAX_STORED_HISTORY_MESSAGES or (
            sum(len(item["text"]) for item in history) > MAX_STORED_HISTORY_CHARS and len(history) > 2
        ):
            history = history[2:]
        if conversation_id == "default":
            state["history"] = history
        else:
            conversations = state.get("conversations", {})
            if not isinstance(conversations, dict):
                conversations = {}
            conversations[conversation_id] = history
            state["conversations"] = conversations
        _write_state(state)


def _with_history(prompt: str, conversation_id: str = "default") -> str:
    history = _load_history(conversation_id)
    if not history:
        return prompt
    transcript = "\n".join(
        ("Kullanıcı: " if item["role"] == "user" else "Asistan: ") + item["text"]
        for item in history
    )
    return (
        "ÖNCEKİ DYSSH KONUŞMA GEÇMİŞİ (bağlam için):\n"
        + transcript
        + "\n\nYENİ KULLANICI MESAJI:\n"
        + prompt
    )



def _pair_gateway() -> str:
    if not ZEROCLAW_BINARY.is_file():
        raise BridgeError("ZeroClaw was not found at ~/.cargo/bin/zeroclaw.")
    try:
        completed = subprocess.run(
            [str(ZEROCLAW_BINARY), "gateway", "get-paircode", "--json"],
            check=True,
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        raise BridgeError("Could not obtain a ZeroClaw pairing code on the VM.") from None
    try:
        pairing_code = json.loads(completed.stdout).get("pairing_code")
    except (json.JSONDecodeError, AttributeError):
        raise BridgeError("ZeroClaw did not return a valid pairing code.") from None
    if not isinstance(pairing_code, str) or not pairing_code:
        raise BridgeError("ZeroClaw did not return a pairing code.")

    paired = _request_json(
        "/pair",
        payload={},
        headers={"X-Pairing-Code": pairing_code},
    )
    token = paired.get("token")
    if paired.get("paired") is not True or paired.get("persisted") is not True:
        raise BridgeError("ZeroClaw pairing did not persist; no token was saved.")
    if not isinstance(token, str) or not token:
        raise BridgeError("ZeroClaw pairing did not return a usable token.")
    _save_token(token)
    return token


def _response_text(response: dict) -> str:
    error = response.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        raise BridgeError(f"ZeroClaw A2A error: {message}" if isinstance(message, str) else "ZeroClaw A2A request failed.")
    result = response.get("result")
    if not isinstance(result, dict):
        raise BridgeError("ZeroClaw ops returned no result.")

    message = result.get("message")
    if isinstance(message, dict):
        parts = message.get("parts", [])
        texts = [part["text"] for part in parts if isinstance(part, dict) and isinstance(part.get("text"), str)]
        if texts:
            return "\n".join(texts).strip()

    task = result.get("task")
    if not isinstance(task, dict):
        raise BridgeError("ZeroClaw ops returned no task or message.")
    status = task.get("status")
    if isinstance(status, dict):
        state = status.get("state")
        if isinstance(state, str) and state.upper() in {"FAILED", "CANCELED", "REJECTED"}:
            raise BridgeError("ZeroClaw ops did not complete the request.")

    artifacts = task.get("artifacts", [])
    texts = [
        part["text"]
        for artifact in artifacts
        if isinstance(artifact, dict)
        for part in artifact.get("parts", [])
        if isinstance(part, dict) and isinstance(part.get("text"), str)
    ]
    if not texts:
        raise BridgeError("ZeroClaw ops completed without a text response.")
    return "\n".join(texts).strip()


def _normalize_conversation_id(value: str) -> str:
    if value == "default":
        return value
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError):
        raise BridgeError("The conversation ID is invalid.") from None


def delete_conversation(conversation_id: str) -> dict:
    conversation_id = _normalize_conversation_id(conversation_id)
    if conversation_id == "default":
        return {"ok": False, "error": "The default conversation cannot be deleted."}
    with _state_lock():
        state = _read_state()
        conversations = state.get("conversations", {})
        if isinstance(conversations, dict):
            conversations.pop(conversation_id, None)
            state["conversations"] = conversations
            _write_state(state)
    return {"ok": True}


def ask(prompt: str, conversation_id: str = "default") -> dict:
    conversation_id = _normalize_conversation_id(conversation_id)
    if not prompt.strip():
        raise BridgeError("The message cannot be empty.")
    if len(prompt.encode("utf-8")) > MAX_PROMPT_BYTES:
        raise BridgeError("The message is too long; the limit is 16 KB.")

    token = _load_token()
    if token is None:
        token = _pair_gateway()

    request_id = str(uuid.uuid4())
    full_prompt = _with_history(prompt, conversation_id)
    message = {
        "messageId": str(uuid.uuid4()),
        "role": "ROLE_USER",
        "parts": [{"text": full_prompt}],
    }
    payload = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "SendMessage",
        "params": {"message": message},
    }
    response = _request_json(
        f"/a2a/{AGENT_ALIAS}",
        payload=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "A2A-Version": "1.0",
        },
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    answer = _response_text(response)
    if not answer:
        raise BridgeError("ZeroClaw ops returned an empty response.")
    _save_exchange(prompt, answer, conversation_id)
    result = {"ok": True, "response": answer}
    if conversation_id != "default":
        result["conversation_id"] = conversation_id
    return result



def _systemctl_properties(unit: str, *, user: bool = False) -> dict[str, str]:
    command = ["/bin/systemctl"]
    if user:
        command.append("--user")
    command.extend(["show", unit, "--no-pager", "-p", "LoadState", "-p", "ActiveState", "-p", "SubState", "-p", "LastTriggerUSec", "-p", "NextElapseUSecRealtime"])
    try:
        completed = subprocess.run(command, capture_output=True, text=True, timeout=8, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return {"LoadState": "unknown", "ActiveState": "unknown"}
    if completed.returncode != 0:
        return {"LoadState": "unknown", "ActiveState": "unknown"}
    values: dict[str, str] = {}
    for line in completed.stdout.splitlines():
        key, separator, value = line.partition("=")
        if separator:
            values[key] = value
    return values


def bridge_status() -> dict:
    try:
        bridge_version = UPDATER_STATE_PATH.read_text(encoding="utf-8").strip() or "unknown"
    except OSError:
        bridge_version = "unknown"
    try:
        updater_status = json.loads(UPDATER_STATUS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        updater_status = {}
    if not isinstance(updater_status, dict):
        updater_status = {}

    updater_timer = _systemctl_properties("zeroclawdyssh-updater.timer", user=True)
    zero_service = _systemctl_properties("zeroclaw.service")
    bridge_exists = BRIDGE_PATH.is_file()
    bridge_runnable = bridge_exists and os.access(BRIDGE_PATH, os.R_OK) and Path(sys.executable).is_file()
    return {
        "ok": True,
        "checked_at": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "bridge_version": bridge_version,
        "bridge_file_exists": bridge_exists,
        "bridge_runnable": bridge_runnable,
        "updater_timer_state": updater_timer.get("ActiveState", "unknown"),
        "updater_timer_last_trigger": updater_timer.get("LastTriggerUSec", "unknown"),
        "updater_timer_next_trigger": updater_timer.get("NextElapseUSecRealtime", "unknown"),
        "updater_last_result": str(updater_status.get("result", "unknown")),
        "updater_last_check": str(updater_status.get("checked_at", "unknown")),
        "updater_target_version": str(updater_status.get("target_version", "unknown")),
        "updater_error_code": str(updater_status.get("error_code", ""))[:80],
        "updater_error_summary": str(updater_status.get("error_summary", ""))[:240],
        "zeroclaw_service_state": zero_service.get("ActiveState", "unknown"),
        "zeroclaw_service_loaded": zero_service.get("LoadState") == "loaded",
        "zeroclaw_service_active": zero_service.get("ActiveState") == "active",
    }

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt-b64")
    parser.add_argument("--conversation-id", default="default")
    parser.add_argument("--history", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--limit", type=int, default=DEFAULT_HISTORY_PAGE_SIZE)
    parser.add_argument("--before", type=int)
    parser.add_argument("--delete-conversation", action="store_true")
    args = parser.parse_args()
    try:
        conversation_id = _normalize_conversation_id(args.conversation_id)
        if args.status:
            result = bridge_status()
        elif args.history:
            result = history_page(conversation_id, args.limit, args.before)
        elif args.delete_conversation:
            result = delete_conversation(conversation_id)
        elif not args.prompt_b64:
            result = {"ok": False, "error": "A prompt is required."}
        else:
            raw_prompt = base64.b64decode(args.prompt_b64, validate=True)
            prompt = raw_prompt.decode("utf-8")
            result = ask(prompt, conversation_id)
    except (ValueError, UnicodeDecodeError):
        result = {"ok": False, "error": "The message encoding is invalid."}
    except BridgeError as error:
        result = {"ok": False, "error": str(error)}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
