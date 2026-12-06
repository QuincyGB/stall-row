"""Evidence bundle export (Next-20 item 12) — stall-row report routes.

Opt-in only: without ``evidence_bundle: true`` the counterparty
report response carries no bundle. With it, the bundle wraps the
exact delivered report with a verifiable SHA-256 over its canonical
JSON, signed with the app's one held private key — the Ed25519
entitlement key from the environment — when configured, and null
with the unsigned note when it is not.
"""

from __future__ import annotations

import base64
import hashlib

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from starlette.requests import Request

import app.main as main_module
from app.evidence_bundle import canonical_json
from app.main import CounterpartyReportRequest, counterparty_report
from app.services import entitlement

ADDR = "0x0000000000000000000000000000000000000001"
CANNED = {"pay_to": ADDR, "verdict": "PROCEED", "legs": {"wallet": {"age_days": 400}}}


def _request():
    return Request({"type": "http", "method": "POST",
                    "path": "/v1/counterparty-report", "headers": []})


@pytest.fixture()
def stubbed(monkeypatch):
    async def fake_report(chain, **kw):
        return dict(CANNED)

    monkeypatch.setattr(main_module, "_run_report_for_chain", fake_report)
    monkeypatch.delenv("STALLROW_ENTITLEMENT_PRIVATE_KEY_B64", raising=False)


@pytest.mark.asyncio
async def test_default_report_has_no_bundle(stubbed):
    result = await counterparty_report(
        CounterpartyReportRequest(pay_to=ADDR), _request())
    assert isinstance(result, dict)
    assert "evidence_bundle" not in result


@pytest.mark.asyncio
async def test_bundle_unsigned_without_key(stubbed):
    result = await counterparty_report(
        CounterpartyReportRequest(pay_to=ADDR, evidence_bundle=True), _request())
    bundle = result["evidence_bundle"]
    assert bundle["stall"] == "stall-row"
    assert bundle["route"] == "/v1/counterparty-report"
    report = bundle["report"]
    assert report == {k: v for k, v in result.items() if k != "evidence_bundle"}
    assert bundle["report_hash"] == hashlib.sha256(canonical_json(report).encode()).hexdigest()
    assert bundle["signature"] is None
    assert "not configured" in bundle["signature_note"]


@pytest.mark.asyncio
async def test_bundle_signed_with_entitlement_key(stubbed, monkeypatch):
    private_b64, public_b64 = entitlement.generate_dev_keypair()
    monkeypatch.setenv("STALLROW_ENTITLEMENT_PRIVATE_KEY_B64", private_b64)
    result = await counterparty_report(
        CounterpartyReportRequest(pay_to=ADDR, evidence_bundle=True), _request())
    bundle = result["evidence_bundle"]
    assert bundle["signature_scheme"] == "ed25519"
    assert bundle["signer_public_key"] == public_b64
    # The signature verifies over the raw bytes of the report hash.
    public = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_b64))
    public.verify(base64.b64decode(bundle["signature"]),
                  bytes.fromhex(bundle["report_hash"]))  # raises if invalid
