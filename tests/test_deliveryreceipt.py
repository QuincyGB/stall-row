"""Signed delivery receipts (2026-12-25): receipts sign ONLY when
DELIVERY_RECEIPT_SIGNING_KEY is configured in the environment; no
key is ever generated or stored by the code. Unsigned receipts say
so in-band."""

import pytest
from eth_account import Account

from app.services import deliveryreceipt

RESULT = {"pack": "morning-digest", "legs_ok": 4}


def _issue(**kw):
    return deliveryreceipt.issue_receipt(
        route="/v1/morning-digest",
        price_units=250_000,
        pay_to="0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        result=RESULT,
        issued_at="2026-12-25T00:00:00Z",
        **kw,
    )


def test_unsigned_without_key(monkeypatch):
    monkeypatch.delenv(deliveryreceipt.ENV_KEY, raising=False)
    r = _issue()
    assert r["signature"] is None
    assert r["signer"] is None
    assert r["signature_status"] == "unsigned_no_key_configured"
    assert deliveryreceipt.verify_receipt(r)["valid"] is False


def test_signed_roundtrip_with_env_key(monkeypatch):
    acct = Account.create()
    monkeypatch.setenv(deliveryreceipt.ENV_KEY, acct.key.hex())
    r = _issue()
    assert r["signature_status"] == "signed_eip191"
    assert r["signer"] == acct.address
    v = deliveryreceipt.verify_receipt(r)
    assert v["valid"] is True
    assert v["recovered_signer"] == acct.address


def test_tampered_receipt_fails_verify(monkeypatch):
    acct = Account.create()
    monkeypatch.setenv(deliveryreceipt.ENV_KEY, acct.key.hex())
    r = _issue()
    r["price_units"] = 1
    assert deliveryreceipt.verify_receipt(r)["valid"] is False


def test_bad_key_material_degrades_to_unsigned(monkeypatch):
    monkeypatch.setenv(deliveryreceipt.ENV_KEY, "not-a-key")
    r = _issue()
    assert r["signature"] is None
    assert r["signature_status"] in (
        "unsigned_no_key_configured",
        "unsigned_key_unusable",
    )
