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


# --- payment-gated skill dispatch (Next-20 item 17) -------------------------
# A plain message/send stays the free probe surface above. A message
# that actually REQUESTS one of the stall's paid skills — naming the
# skill and its parameters — is a purchase intent, and the a2a-x402
# extension (canonical URI below, the one the agent cards declare)
# governs it:
#
#   * no payment, no Fleet Pass -> a Task in input-required state
#     carrying the x402 payment requirements for the skill's route
#     (the same accepts the HTTP 402 for that route carries) in the
#     extension metadata of the task and its status message;
#   * a payment payload in the extension metadata (the client may
#     re-send against the stored task id, or send skill + params +
#     payment in one message) -> the stall verifies and settles it
#     through the same facilitator machinery as its HTTP x402 routes
#     and completes the Task with the real check result as artifact;
#   * a Fleet Pass id (extension metadata, or the x-fleet-pass HTTP
#     header on the JSON-RPC request) -> the pass is debited exactly
#     as the HTTP routes debit it, and refunded if the check fails.
#
# Skill-request conventions (A2A message parts/metadata): the skill
# is named by message.metadata["skill"] (or params.metadata), or by a
# data part {"data": {"skill": ..., "params": {...}}}; parameters ride
# in metadata["params"] or the data part. The payment payload rides in
# metadata[X402_EXTENSION_URI] as {"paymentPayload": {...}} (the
# extension value itself may also BE the payload object).

X402_EXTENSION_URI = "https://github.com/google-a2a/a2a-x402/v0.1"

_pending: dict[str, dict] = {}


def _message_of(params: dict) -> dict:
    if not isinstance(params, dict):
        return {}
    message = params.get("message")
    if not isinstance(message, dict):
        request = params.get("request")
        if isinstance(request, dict):
            message = request.get("message")
    return message if isinstance(message, dict) else {}


def _extract_payment(meta: dict) -> dict | None:
    ext = meta.get(X402_EXTENSION_URI)
    if isinstance(ext, dict):
        for key in ("paymentPayload", "payment", "payload"):
            if isinstance(ext.get(key), dict):
                return ext[key]
        if "accepted" in ext and "payload" in ext:
            return ext
    for key in ("paymentPayload", "x402Payment", "payment"):
        if isinstance(meta.get(key), dict):
            return meta[key]
    return None


def _extract_pass(meta: dict):
    for key in ("fleetPass", "fleet_pass", "x-fleet-pass", "fleet-pass"):
        value = meta.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, dict):
            pid = value.get("pass_id") or value.get("id")
            if isinstance(pid, str) and pid.strip():
                return pid.strip()
    return None


def parse_skill_request(params: dict) -> dict | None:
    """Parse a paid-skill request out of message/send params.

    Returns None when the message expresses no skill/payment intent
    (the free probe path), else a dict with keys: skill (str | None),
    params (dict), payment (dict | None), fleet_pass (str | None),
    task_id (str | None). A payment-only re-send against a stored
    input-required task resolves its skill/params from that task."""
    if not isinstance(params, dict):
        return None
    message = _message_of(params)
    meta: dict = {}
    for src in (params.get("metadata"), message.get("metadata")):
        if isinstance(src, dict):
            meta.update(src)
    skill = meta.get("skill") or meta.get("skillId")
    skill_params = meta.get("params") if isinstance(meta.get("params"), dict) else None
    for part in message.get("parts") or []:
        if isinstance(part, dict) and isinstance(part.get("data"), dict):
            data = part["data"]
            if "skill" in data or "skillId" in data:
                skill = skill or data.get("skill") or data.get("skillId")
                if skill_params is None:
                    inner = data.get("params")
                    skill_params = inner if isinstance(inner, dict) else {
                        k: v for k, v in data.items() if k not in ("skill", "skillId")
                    }
    payment = _extract_payment(meta)
    fleet_pass = _extract_pass(meta)
    task_id = (
        message.get("taskId")
        or params.get("taskId")
        or _task_id_from(params)
    )
    if not task_id:
        refs = message.get("referenceTaskIds")
        if isinstance(refs, list) and refs and isinstance(refs[0], str):
            task_id = refs[0]
    if not skill:
        # A re-send that only adds payment/pass to a stored
        # input-required task inherits that task's skill + params.
        if task_id and (payment or fleet_pass) and task_id in _pending:
            pending = _pending[task_id]
            return {
                "skill": pending["skill"],
                "params": dict(pending["params"]),
                "payment": payment,
                "fleet_pass": fleet_pass,
                "task_id": task_id,
            }
        return None
    if not isinstance(skill, str) or not skill.strip():
        return None
    return {
        "skill": skill.strip(),
        "params": skill_params or {},
        "payment": payment,
        "fleet_pass": fleet_pass,
        "task_id": task_id,
    }


def _register(task: dict) -> dict:
    _tasks[task["id"]] = task
    while len(_tasks) > _MAX_TASKS:
        _tasks.pop(next(iter(_tasks)))
    return task


def _data_part(data: dict, v1: bool) -> dict:
    if v1:
        return {"data": data}
    return {"kind": "data", "data": data}


def payment_required_task(*, skill: str, skill_params: dict,
                          payment_required: dict, v1: bool,
                          note: str | None = None) -> dict:
    """An input-required Task carrying the route's x402 payment
    requirements under the a2a-x402 extension URI."""
    context_id = _new_id()
    text = note or (
        f"Payment required for skill '{skill}': pay the x402 challenge "
        "in this task's a2a-x402 extension metadata (exact scheme, USDC) "
        "and re-send message/send with the payment payload in the same "
        "extension metadata — or present a Fleet Pass."
    )
    msg = _message(text, v1, context_id)
    ext_value = {"paymentRequired": payment_required, "skill": skill}
    msg["metadata"] = {X402_EXTENSION_URI: ext_value}
    state = "TASK_STATE_INPUT_REQUIRED" if v1 else "input-required"
    task: dict = {
        "id": _new_id(),
        "contextId": context_id,
        "status": {"state": state, "message": msg, "timestamp": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "artifacts": [],
        "history": [msg],
        "metadata": {X402_EXTENSION_URI: ext_value},
    }
    if not v1:
        task["kind"] = "task"
    _pending[task["id"]] = {"skill": skill, "params": dict(skill_params)}
    while len(_pending) > _MAX_TASKS:
        _pending.pop(next(iter(_pending)))
    return _register(task)


def completed_task(*, skill: str, result: dict, v1: bool,
                   settlement: dict | None = None) -> dict:
    """A completed Task whose artifact carries the real check result
    (data part, plus a text part with the same JSON for text-only
    clients)."""
    context_id = _new_id()
    import json as _json

    text = _json.dumps(result, default=str)
    if len(text) > 4000:
        text = text[:4000] + "…"
    task: dict = {
        "id": _new_id(),
        "contextId": context_id,
        "status": {"state": "TASK_STATE_COMPLETED" if v1 else "completed",
                   "timestamp": time.strftime(
                       "%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "artifacts": [{
            "artifactId": _new_id(),
            "name": skill,
            "parts": [_data_part(result, v1), _text_part(text, v1)],
        }],
        "history": [_message(text, v1, context_id)],
    }
    if settlement is not None:
        task["metadata"] = {X402_EXTENSION_URI: {"settlement": settlement}}
    if not v1:
        task["kind"] = "task"
    return _register(task)


def failed_task(message_text: str, v1: bool) -> dict:
    """A failed Task: the check (or its payment) did not deliver, and
    nothing was settled for it."""
    context_id = _new_id()
    msg = _message(message_text, v1, context_id)
    task: dict = {
        "id": _new_id(),
        "contextId": context_id,
        "status": {"state": "TASK_STATE_FAILED" if v1 else "failed",
                   "message": msg,
                   "timestamp": time.strftime(
                       "%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
        "artifacts": [],
        "history": [msg],
    }
    if not v1:
        task["kind"] = "task"
    return _register(task)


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
