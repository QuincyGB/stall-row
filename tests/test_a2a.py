"""A2A JSON-RPC surface at the root (app/a2a.py).

Marketplace health checks (AgentBazaar, observed live 2026-12-06) probe
the agent-card url as an A2A endpoint: POST / message/send (0.3) and
SendMessage (1.0), POST /a2a, GET /. These tests pin the contract:
browsers keep the HTML landing page, JSON clients get an agent
document, and JSON-RPC probes get real Task responses.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

SEND_03 = {
    "jsonrpc": "2.0",
    "id": "r1",
    "method": "message/send",
    "params": {
        "message": {
            "role": "user",
            "messageId": "m1",
            "parts": [{"kind": "text", "text": "what do you do?"}],
        }
    },
}

SEND_10 = {
    "jsonrpc": "2.0",
    "id": "r2",
    "method": "SendMessage",
    "params": {
        "message": {
            "role": "ROLE_USER",
            "messageId": "m2",
            "parts": [{"text": "what do you do?"}],
        }
    },
}


def test_landing_still_html_for_browsers():
    r = client.get("/", headers={"accept": "text/html,application/xhtml+xml"})
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "StallRow" in r.text


def test_root_json_for_agent_clients():
    r = client.get("/", headers={"accept": "application/json"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "StallRow"
    assert body["status"] == "ok"
    assert body["agent_card"].endswith("/.well-known/agent-card.json")


def test_message_send_03_task():
    r = client.post("/", json=SEND_03)
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["status"]["state"] == "completed"
    text = result["artifacts"][0]["parts"][0]["text"]
    assert "StallRow" in text
    assert "/v1/wallet-snapshot" in text


def test_send_message_10_task():
    r = client.post("/", json=SEND_10)
    assert r.status_code == 200
    result = r.json()["result"]
    assert result["status"]["state"] == "TASK_STATE_COMPLETED"


def test_a2a_path_answers_too():
    r = client.post("/a2a", json=SEND_03)
    assert r.status_code == 200
    assert r.json()["result"]["status"]["state"] == "completed"


def test_tasks_get_roundtrip():
    sent = client.post("/", json=SEND_03).json()["result"]
    r = client.post("/", json={
        "jsonrpc": "2.0", "id": "r3", "method": "tasks/get",
        "params": {"id": sent["id"]},
    })
    assert r.status_code == 200
    assert r.json()["result"]["id"] == sent["id"]


def test_tasks_get_unknown_is_jsonrpc_error():
    r = client.post("/", json={
        "jsonrpc": "2.0", "id": "r4", "method": "tasks/get",
        "params": {"id": "nope"},
    })
    assert r.json()["error"]["code"] == -32001


def test_unknown_method_is_jsonrpc_error():
    r = client.post("/", json={
        "jsonrpc": "2.0", "id": "r5", "method": "bogus/method", "params": {},
    })
    assert r.json()["error"]["code"] == -32601


def test_non_jsonrpc_post_keeps_405():
    r = client.post("/", content="hello", headers={"content-type": "text/plain"})
    assert r.status_code == 405
    r = client.post("/", json={"not": "jsonrpc"})
    assert r.status_code == 405
