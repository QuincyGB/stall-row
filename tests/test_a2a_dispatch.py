"""A2A payment-gated skill dispatch (Next-20 item 17) — stall-row.

Probe messages stay free; a skill request without payment returns
an input-required Task with the route's x402 accepts under the
a2a-x402 extension; a paid wallet-ping request verifies + settles
through the stall's own resource server (stub facilitator, real SDK
client payload from a throwaway key) and completes with the real
ping result (chain reads stubbed). Fleet Pass requests debit the
LOCAL pass ledger — stall-row is the pass authority.
"""

from __future__ import annotations

import pytest
from eth_account import Account
from fastapi.testclient import TestClient
from x402.mechanisms.evm.exact.client import ExactEvmScheme as ExactEvmClientScheme
from x402.mechanisms.evm.exact.server import ExactEvmScheme as ExactEvmServerScheme
from x402.mechanisms.evm.signers import EthAccountSigner
from x402.schemas import PaymentPayload, VerifyResponse
from x402.schemas.responses import SettleResponse, SupportedKind, SupportedResponse
from x402.server import x402ResourceServer

import app.main as main_module
from app.a2a import X402_EXTENSION_URI
from app.main import app, settings

client = TestClient(app)

ADDR = "0x0000000000000000000000000000000000000001"
CANNED_PING = {"exists": True, "tx_count": 12, "balance_wei": "1000"}


class StubFacilitator:
    def __init__(self):
        self.verify_calls = 0
        self.settle_calls = 0

    def get_supported(self) -> SupportedResponse:
        return SupportedResponse(kinds=[
            SupportedKind(x402_version=2, scheme="exact", network="eip155:8453", extra={}),
        ])

    async def verify(self, payload, requirements) -> VerifyResponse:
        self.verify_calls += 1
        return VerifyResponse(is_valid=True, payer="stub-payer")

    async def settle(self, payload, requirements) -> SettleResponse:
        self.settle_calls += 1
        return SettleResponse(success=True, transaction="0xstubtx", network=requirements.network)


class _DummyClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


@pytest.fixture()
def stubbed_server(monkeypatch):
    facilitator = StubFacilitator()
    server = x402ResourceServer(facilitator)
    server.register("eip155:8453", ExactEvmServerScheme())
    server.initialize()
    monkeypatch.setattr(main_module, "resource_server", server)

    # A2A deliveries now record in the fleet delivery ledger
    # (final pass): stub the hub write at write_record so no test
    # delivery touches the real store or chain.
    async def fake_write_record(store, payload, *, rpc_url, pay_to):
        return {"id": 1, **payload}

    monkeypatch.setattr(
        main_module.deliveryledger_svc, "write_record", fake_write_record)
    monkeypatch.setattr(main_module, "_clients", lambda: (_DummyClient(), None, None))

    async def fake_ping(rpc, scout, address):
        return dict(CANNED_PING)

    monkeypatch.setattr(main_module.reads_svc, "wallet_ping", fake_ping)
    return facilitator


def _skill_message(*, payment=None, skill="wallet-ping", params=None):
    meta = {"skill": skill, "params": params or {"address": ADDR}}
    if payment is not None:
        meta[X402_EXTENSION_URI] = {"paymentPayload": payment}
    return {
        "jsonrpc": "2.0", "id": "r9", "method": "message/send",
        "params": {"message": {"role": "user", "messageId": "m9",
                               "parts": [{"kind": "text", "text": "ping this wallet"}],
                               "metadata": meta}},
    }


def test_probe_message_unchanged():
    r = client.post("/a2a", json={
        "jsonrpc": "2.0", "id": "p1", "method": "message/send",
        "params": {"message": {"role": "user", "messageId": "m1",
                               "parts": [{"kind": "text", "text": "what do you do?"}]}},
    })
    assert r.status_code == 200
    assert r.json()["result"]["status"]["state"] == "completed"


def test_unpaid_skill_request_returns_payment_required_task(stubbed_server):
    r = client.post("/a2a", json=_skill_message())
    task = r.json()["result"]
    assert task["status"]["state"] == "input-required"
    accepts = task["metadata"][X402_EXTENSION_URI]["paymentRequired"]["accepts"]
    base = [a for a in accepts if a["network"] == "eip155:8453"]
    assert len(base) == 1
    assert base[0]["amount"] == "5000"  # $0.005 wallet-ping
    assert base[0]["payTo"] == settings.pay_to
    assert base[0]["scheme"] == "exact"
    assert stubbed_server.verify_calls == 0


def test_paid_wallet_ping_completes_with_real_result(stubbed_server):
    entry = main_module.A2A_SKILLS["wallet-ping"]
    reqs = main_module._a2a_requirements(entry)
    base_req = [r for r in reqs if r.network == "eip155:8453"][0]
    signer = EthAccountSigner(Account.create())
    inner = ExactEvmClientScheme(signer).create_payment_payload(base_req)
    payload = PaymentPayload(x402_version=2, payload=inner, accepted=base_req)
    payment_dict = payload.model_dump(mode="json", by_alias=True)

    r = client.post("/a2a", json=_skill_message(payment=payment_dict))
    task = r.json()["result"]
    assert task["status"]["state"] == "completed"
    data_parts = [p for p in task["artifacts"][0]["parts"] if "data" in p]
    assert data_parts and data_parts[0]["data"]["exists"] is True
    assert data_parts[0]["data"]["tx_count"] == 12
    assert stubbed_server.verify_calls == 1
    assert stubbed_server.settle_calls == 1
