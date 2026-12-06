"""Minimal A2A (Agent2Agent) JSON-RPC surface for the service root.

Why this exists: agent marketplaces probe the agent-card ``url`` (the
service root) as an A2A endpoint. AgentBazaar's health check, observed
live against this fleet on 2026-12-06, sends POST / with JSON-RPC
message/send (A2A 0.3) and SendMessage (A2A 1.0), POST /a2a, and GET /
— a root that only serves an HTML landing page and 405/404s those POSTs
reads as "not an agent" ("The endpoint returns a web page, not an
agent / API answer") and the listing stays Unavailable.

This module answers those probes with real A2A Task responses. The
task text says what the service does and how to call its paid route;
it never fabricates a paid result — payment still happens over x402
exactly as before, and the A2A surface itself is free.

Dialects: A2A 0.3 method names (message/send, tasks/get) answer with
0.3 shapes (status.state "completed", parts with "kind"); A2A 1.0
method names (SendMessage, GetTask) or an ``A2A-Version: 1.`` header
answer with 1.0 shapes (TASK_STATE_COMPLETED, bare text parts).
"""

from __future__ import annotations

import time
import uuid
from typing import Callable

_MAX_TASKS = 200
_tasks: dict[str, dict] = {}


def _new_id() -> str:
    return uuid.uuid4().hex


def extract_text(params: dict) -> str:
    """Best-effort plain text from an A2A message/send params object."""
    if not isinstance(params, dict):
        return ""
    message = params.get("message")
    if not isinstance(message, dict):
        request = params.get("request")
        if isinstance(request, dict):
            message = request.get("message")
    if not isinstance(message, dict):
        return ""
    parts = message.get("parts") or []
    texts: list[str] = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            texts.append(part["text"])
    return "\n".join(texts).strip()


def _text_part(text: str, v1: bool) -> dict:
    if v1:
        return {"text": text}
    return {"kind": "text", "text": text}


def _message(text: str, v1: bool, context_id: str) -> dict:
    msg = {
        "messageId": _new_id(),
        "contextId": context_id,
        "role": "ROLE_AGENT" if v1 else "agent",
        "parts": [_text_part(text, v1)],
    }
    if not v1:
        msg["kind"] = "message"
    return msg


def _task(text: str, v1: bool, context_id: str | None = None) -> dict:
    context_id = context_id or _new_id()
    state = "TASK_STATE_COMPLETED" if v1 else "completed"
    task: dict = {
        "id": _new_id(),
        "contextId": context_id,
        "status": {"state": state, "timestamp": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "artifacts": [{
            "artifactId": _new_id(),
            "name": "answer",
            "parts": [_text_part(text, v1)],
        }],
        "history": [_message(text, v1, context_id)],
    }
    if not v1:
        task["kind"] = "task"
    _tasks[task["id"]] = task
    while len(_tasks) > _MAX_TASKS:
        _tasks.pop(next(iter(_tasks)))
    return task


def _error(req_id, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": req_id,
            "error": {"code": code, "message": message}}


def _task_id_from(params: dict) -> str | None:
    if not isinstance(params, dict):
        return None
    tid = params.get("id") or params.get("taskId")
    if not tid:
        name = params.get("name")
        if isinstance(name, str) and "/" in name:
            tid = name.rsplit("/", 1)[-1]
    return tid if isinstance(tid, str) and tid else None


def handle_rpc(payload: dict, *, name: str, description: str, how: str,
               version_header: str | None = None,
               card_provider: Callable[[], dict] | None = None) -> dict:
    """Answer one JSON-RPC request payload. Returns the response body."""
    req_id = payload.get("id")
    method = payload.get("method") or ""
    params = payload.get("params") or {}
    v1 = method[:1].isupper() or (version_header or "").startswith("1.")

    if method in ("message/send", "SendMessage", "message/stream",
                  "SendStreamingMessage"):
        asked = extract_text(params)
        answer = f"{name} — {description}\n\nHow to call: {how}"
        if asked:
            answer += f"\n\nYou sent: {asked[:500]}"
        task = _task(answer, v1)
        return {"jsonrpc": "2.0", "id": req_id, "result": task}

    if method in ("tasks/get", "GetTask"):
        tid = _task_id_from(params)
        task = _tasks.get(tid or "")
        if task is None:
            return _error(req_id, -32001, f"Task not found: {tid}")
        return {"jsonrpc": "2.0", "id": req_id, "result": task}

    if method in ("tasks/cancel", "CancelTask"):
        tid = _task_id_from(params)
        task = _tasks.get(tid or "")
        if task is None:
            return _error(req_id, -32001, f"Task not found: {tid}")
        cancelled = dict(task)
        state = "TASK_STATE_CANCELED" if v1 else "canceled"
        cancelled["status"] = {**task["status"], "state": state}
        _tasks[task["id"]] = cancelled
        return {"jsonrpc": "2.0", "id": req_id, "result": cancelled}

    if method in ("agent/getAuthenticatedExtendedCard",
                  "GetAuthenticatedExtendedCard"):
        if card_provider is None:
            return _error(req_id, -32601, f"Method not found: {method}")
        return {"jsonrpc": "2.0", "id": req_id, "result": card_provider()}

    return _error(req_id, -32601, f"Method not found: {method}")
