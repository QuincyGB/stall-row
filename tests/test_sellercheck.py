"""Seller Check (services/sellercheck.py): a seller's self-audit
— the fleet-check sweep of their own origin + live per-catalogue
presence + delivery-check status. Fully offline (MockTransport;
the fleetcheck test idiom)."""

import asyncio
import base64
import json

import httpx
import pytest

from app.services import recheck, sellercheck
from app.services.indexfeed import IndexStore

SELLER = "0x1111111111111111111111111111111111111111"
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
ORIGIN = "https://93.184.216.34"
URL = ORIGIN + "/v1/thing"


@pytest.fixture(autouse=True)
def _no_backoff(monkeypatch):
    monkeypatch.setattr(recheck, "_BACKOFF_S", (0, 0))


@pytest.fixture()
def store(tmp_path):
    return recheck.WatchStore(str(tmp_path / "watches.db"))


@pytest.fixture()
def index_store(tmp_path):
    return IndexStore(str(tmp_path / "index.db"))


def run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _v2_response(amount="5000", pay_to=SELLER):
    challenge = {
        "x402Version": 2,
        "error": "Payment required",
        "resource": {"url": URL, "description": "d", "mimeType": "application/json"},
        "accepts": [
            {
                "scheme": "exact",
                "network": "eip155:8453",
                "asset": USDC,
                "amount": amount,
                "payTo": pay_to,
                "maxTimeoutSeconds": 300,
            }
        ],
    }
    raw = base64.b64encode(json.dumps(challenge).encode()).decode()
    return httpx.Response(402, headers={"payment-required": raw}, json=challenge)


def _client(*, live_amount="5000", declared_price="$0.005"):
    discovery = {
        "resources": [
            {"resource": URL, "price": declared_price,
             "accepts": [{"amount": "5000", "network": "eip155:8453",
                          "payTo": SELLER}]}
        ]
    }

    def handler(request):
        host = request.url.host
        if host == "api.cdp.coinbase.com":
            return httpx.Response(200, json={
                "resources": [{"resource": URL}],
                "pagination": {"total": 1}})
        if host == "facilitator.payai.network":
            return httpx.Response(404, json={})
        if host == "settled.tools":
            return httpx.Response(200, json={
                "status": "live", "quality": 90,
                "last_probe_at": "2026-12-24T00:00:00Z"})
        if request.url.path == "/.well-known/x402":
            return httpx.Response(200, json=discovery)
        return _v2_response(amount=live_amount)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_seller_check_clean_stall(store, index_store):
    async def go():
        return await sellercheck.seller_check(
            _client(), store, index_store, origin=ORIGIN
        )

    out = run(go())
    assert out["origin"] == ORIGIN
    assert out["grade"]["score"] == 100
    assert out["grade"]["verdict"] == "TRUSTED"
    assert out["summary"]["resources"] == 1
    row = out["resources"][0]
    assert row["verdict"] == "OK"
    assert row["declared_in_discovery"] is True
    assert row["presence"]["listed_in"] == ["cdp_bazaar", "settled"]
    assert out["price_consistency"]["amount_mismatches"] == 0
    assert out["price_consistency"]["payto_mismatches"] == 0
    assert out["price_consistency"]["resources_declared_in_discovery"] == 1
    assert out["presence_summary"]["listed_in_counts"] == {
        "cdp_bazaar": 1, "payai": 0, "settled": 1}
    assert out["presence_summary"]["resources_checked"] == 1
    assert out["delivery_check"]["patrol_provenance"] is not None


def test_seller_check_names_price_mismatch(store, index_store):
    """Declared $0.005 in the seller's own discovery, live sign
    asks 6000 — the self-audit must name it, not smooth it over."""
    async def go():
        return await sellercheck.seller_check(
            _client(live_amount="6000"), store, index_store, origin=ORIGIN
        )

    out = run(go())
    row = out["resources"][0]
    assert row["verdict"] == "DEGRADED"
    assert any(d["code"] == "amount_mismatch" for d in row["defects"])
    assert out["price_consistency"]["amount_mismatches"] == 1
    assert out["grade"]["score"] == 50


def test_seller_check_refuses_non_public_origin(store, index_store):
    with pytest.raises(ValueError):
        run(sellercheck.seller_check(
            _client(), store, index_store, origin="https://127.0.0.1"))


def test_seller_check_delta_and_settlement_blocks(store, index_store):
    """The delta shape: with no recorded baseline for this
    origin the block SAYS first-check; settlement tests are
    stated as separate and unperformed."""
    async def go():
        return await sellercheck.seller_check(
            _client(), store, index_store, origin=ORIGIN
        )

    out = run(go())
    changes = out["changes_since_last_check"]
    assert changes["state"] == "no_baseline_first_check"
    assert changes["new_incident_count"] == 0
    assert changes["patrol_defects_not_reproduced_count"] == 0
    st = out["settlement_tests"]
    assert st["included_in_price"] is False
    assert st["performed"] is False
    assert st["priced_separately"] is True
    assert "cost ceiling" in st["budget_rule"]


def test_seller_check_incident_ids_are_stable(store, index_store):
    """Same defect, two checks, same incident id — and the
    defect surfaces in the delta's new_incidents."""
    async def go():
        return await sellercheck.seller_check(
            _client(live_amount="6000"), store, index_store, origin=ORIGIN
        )

    first = run(go())
    second = run(go())
    d1 = [d for d in first["resources"][0]["defects"]
          if d["code"] == "amount_mismatch"][0]
    d2 = [d for d in second["resources"][0]["defects"]
          if d["code"] == "amount_mismatch"][0]
    assert d1["incident_id"].startswith("inc_")
    assert d1["incident_id"] == d2["incident_id"]
    assert first["changes_since_last_check"]["new_incidents"] == [
        {"incident_id": d1["incident_id"], "url": URL,
         "code": "amount_mismatch"}
    ]


def test_seller_check_extra_resources_join(store, index_store):
    async def go():
        return await sellercheck.seller_check(
            _client(), store, index_store, origin=ORIGIN,
            resources=[URL],
        )

    out = run(go())
    # The named resource and the discovery expansion are the same
    # URL — deduped to one row.
    assert out["summary"]["resources"] == 1
