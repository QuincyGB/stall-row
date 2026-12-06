"""A2A deliveries write to the fleet delivery ledger (Next-20
final pass F1) — stall-row.

Item 17's A2A dispatch settles through the stall's own resource
server but never passed the HTTP delivery layer that records paid
deliveries. StallRow IS the ledger hub, so its dispatch now
records through the same verified local write_record path its
HTTP deliveries use — same store, same payload shape, plus
channel="a2a" (new additive store column, like user_agent /
x_verified_by / facilitator before it). These tests stub the
facilitator + chain reads (as test_a2a_dispatch.py does) and
capture at write_record:

  * a paid A2A dispatch produces exactly ONE ledger record with
    the route's real fields;
  * a pass-funded A2A dispatch produces exactly one fleet_pass
    record naming the debit (local pass store faked);
  * unpaid and failed-verification requests produce NONE;
  * the hub store round-trips the channel field through
    write_record (Solana-railed record: no Base chain check).
"""

from __future__ import annotations

import asyncio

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
from app.main import PRICE_UNITS, app, settings
from app.services import deliveryledger as deliveryledger_svc

client = TestClient(app)

ADDR = "0x0000000000000000000000000000000000000001"
CANNED_PING = {"exists": True, "tx_count": 12, "balance_wei": "1000"}
ROUTE = "/v1/wallet-ping"
PAYER = "stub-payer"
TX = "0xstubtx"


class StubFacilitator:
    def __init__(self, valid=True):
        self.verify_calls = 0
        self.settle_calls = 0
        self.valid = valid

    def get_supported(self) -> SupportedResponse:
        return SupportedResponse(kinds=[
            SupportedKind(x402_version=2, scheme="exact", network="eip155:8453", extra={}),
        ])

    async def verify(self, payload, requirements) -> VerifyResponse:
        self.verify_calls += 1
        return VerifyResponse(is_valid=self.valid, payer=PAYER,
                              invalid_reason=None if self.valid else "stub_invalid")

    async def settle(self, payload, requirements) -> SettleResponse:
        self.settle_calls += 1
        return SettleResponse(success=True, transaction=TX,
                              network=requirements.network, payer=PAYER)


class _DummyClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


@pytest.fixture()
def harness(monkeypatch):
    recorded = []

    async def fake_write_record(store, payload, *, rpc_url, pay_to):
        recorded.append(payload)
        return {"id": 1, **payload}

    monkeypatch.setattr(deliveryledger_svc, "write_record", fake_write_record)
    monkeypatch.setattr(main_module, "_clients", lambda: (_DummyClient(), None, None))

    async def fake_ping(rpc, scout, address):
        return dict(CANNED_PING)

    monkeypatch.setattr(main_module.reads_svc, "wallet_ping", fake_ping)
    return recorded


def _install_facilitator(monkeypatch, valid=True):
    facilitator = StubFacilitator(valid=valid)
    server = x402ResourceServer(facilitator)
    server.register("eip155:8453", ExactEvmServerScheme())
    server.initialize()
    monkeypatch.setattr(main_module, "resource_server", server)
    return facilitator


def _skill_message(*, payment=None, fleet_pass=None):
    meta = {"skill": "wallet-ping", "params": {"address": ADDR}}
    if payment is not None:
        meta[X402_EXTENSION_URI] = {"paymentPayload": payment}
    if fleet_pass is not None:
        meta["fleetPass"] = fleet_pass
    return {
        "jsonrpc": "2.0", "id": "r9", "method": "message/send",
        "params": {"message": {"role": "user", "messageId": "m9",
                               "parts": [{"kind": "text", "text": "ping this wallet"}],
                               "metadata": meta}},
    }


def _payment_dict():
    entry = main_module.A2A_SKILLS["wallet-ping"]
    reqs = main_module._a2a_requirements(entry)
    base_req = [r for r in reqs if str(r.network) == "eip155:8453"][0]
    signer = EthAccountSigner(Account.create())
    inner = ExactEvmClientScheme(signer).create_payment_payload(base_req)
    payload = PaymentPayload(x402_version=2, payload=inner, accepted=base_req)
    return payload.model_dump(mode="json", by_alias=True)


def test_paid_a2a_delivery_records_exactly_once(monkeypatch, harness):
    facilitator = _install_facilitator(monkeypatch)
    r = client.post("/a2a", json=_skill_message(payment=_payment_dict()))
    task = r.json()["result"]
    assert task["status"]["state"] == "completed"
    assert facilitator.settle_calls == 1
    assert len(harness) == 1
    rec = harness[0]
    assert rec["service"] == settings.service_name
    assert rec["route"] == ROUTE
    assert rec["amount_units"] == PRICE_UNITS[ROUTE]
    assert rec["payer"] == PAYER
    assert rec["tx"] == TX
    assert str(rec["network"]) == "eip155:8453"
    assert rec["funding"] == "per_call"
    assert rec["ref"] is None
    assert rec["channel"] == "a2a"


def test_unpaid_a2a_records_nothing(monkeypatch, harness):
    _install_facilitator(monkeypatch)
    r = client.post("/a2a", json=_skill_message())
    assert r.json()["result"]["status"]["state"] == "input-required"
    assert harness == []


def test_failed_verification_records_nothing_and_never_settles(monkeypatch, harness):
    facilitator = _install_facilitator(monkeypatch, valid=False)
    r = client.post("/a2a", json=_skill_message(payment=_payment_dict()))
    assert r.json()["result"]["status"]["state"] == "input-required"
    assert facilitator.settle_calls == 0
    assert harness == []


def test_pass_funded_a2a_delivery_records_once(monkeypatch, harness, tmp_path):
    _install_facilitator(monkeypatch)

    class FakeStore:
        _path = str(tmp_path / "ledger.db")
        refunded = []

        def debit_pass(self, pass_id, service, route, price):
            return {"debit_id": "dbt_local_1"}

        def refund_debit(self, debit_id):
            self.refunded.append(debit_id)

    monkeypatch.setattr(main_module, "_recheck_store", FakeStore())
    r = client.post("/a2a", json=_skill_message(fleet_pass="fp_test_pass"))
    task = r.json()["result"]
    assert task["status"]["state"] == "completed"
    assert len(harness) == 1
    rec = harness[0]
    assert rec["service"] == settings.service_name
    assert rec["route"] == ROUTE
    assert rec["amount_units"] == PRICE_UNITS[ROUTE]
    assert rec["payer"] == "fleet-pass:fp_test_pass"
    assert rec["tx"] is None
    assert rec["funding"] == "fleet_pass"
    assert rec["ref"] == "dbt_local_1"
    assert rec["channel"] == "a2a"


def test_hub_store_round_trips_channel(tmp_path):
    store = deliveryledger_svc.DeliveryLedgerStore(str(tmp_path / "hub.db"))
    payload = {
        "service": "stall-row", "route": ROUTE, "payer": PAYER,
        "amount_units": PRICE_UNITS[ROUTE], "tx": "5olanaTxSignature",
        "network": "solana:mainnet", "funding": "per_call", "ref": None,
        "channel": "a2a",
    }
    record = asyncio.run(deliveryledger_svc.write_record(
        store, payload, rpc_url="http://rpc.invalid", pay_to=settings.pay_to))
    assert record["channel"] == "a2a"
    rows = store.recent()
    assert len(rows) == 1
    assert rows[0]["channel"] == "a2a"
    assert rows[0]["route"] == ROUTE


def test_a2a_payload_shape_matches_http_payload_plus_channel():
    import base64
    import json as _json
    from types import SimpleNamespace

    request = SimpleNamespace(
        method="POST",
        url=SimpleNamespace(path=ROUTE),
        headers={"user-agent": "wf-test", "x-verified-by": "nobody"},
    )
    receipt = {"payer": PAYER, "transaction": TX, "network": "eip155:8453"}
    response = SimpleNamespace(
        status_code=200,
        headers={
            "content-type": "application/json",
            "payment-response": base64.b64encode(_json.dumps(receipt).encode()).decode(),
        },
    )
    http_payload = deliveryledger_svc.build_payload(
        request, response, service=settings.service_name,
        price_units=PRICE_UNITS, facilitator="payai")
    a2a_payload = deliveryledger_svc.build_a2a_payload(
        service=settings.service_name, route=ROUTE,
        amount_units=PRICE_UNITS[ROUTE], payer=PAYER, tx=TX,
        network="eip155:8453", funding="per_call", ref=None,
        request=request, facilitator="payai")
    assert set(a2a_payload) == set(http_payload) | {"channel"}
    for key in http_payload:
        assert a2a_payload[key] == http_payload[key], key
    assert a2a_payload["channel"] == "a2a"
