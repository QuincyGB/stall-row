"""Preflight (services/preflight.py): the GO / CAUTION / AVOID
an agent reads before paying an endpoint — live quote, liveness,
payTo flags, live catalogue presence, delivery-proof summary.
Fully offline: MockTransport targets + catalogue hosts,
fabricated recorded checks and snapshots (the scorebook/guard
test idiom)."""

import asyncio
import base64
import json

import httpx
import pytest

from app.services import preflight, recheck, verdict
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


def _record(store, url=URL, status="UNCHANGED", amount="5000", pay_to=SELLER):
    return store.record_check(
        {
            "watch_id": "w1",
            "url": url,
            "kind": "x402",
            "status": status,
            "checked_at": "2026-10-30T00:00:00Z",
            "current": {
                "status_code": 402,
                "amount": amount,
                "asset": USDC,
                "network": "eip155:8453",
                "payTo": pay_to,
            },
        }
    )


def _v2_response(pay_to=SELLER, amount="5000", network="eip155:8453"):
    challenge = {
        "x402Version": 2,
        "error": "Payment required",
        "resource": {"url": URL, "description": "d", "mimeType": "application/json"},
        "accepts": [
            {
                "scheme": "exact",
                "network": network,
                "asset": USDC,
                "amount": amount,
                "payTo": pay_to,
                "maxTimeoutSeconds": 300,
            }
        ],
    }
    raw = base64.b64encode(json.dumps(challenge).encode()).decode()
    return httpx.Response(402, headers={"payment-required": raw}, json=challenge)


def _client(*, cdp="listed", payai="listed", settled="listed",
            target=None):
    """One mock client routing target + catalogue hosts."""

    def handler(request):
        host = request.url.host
        if host == "api.cdp.coinbase.com":
            if cdp == "listed":
                return httpx.Response(200, json={
                    "resources": [{"resource": URL}],
                    "pagination": {"total": 1}})
            if cdp == "not_listed":
                return httpx.Response(200, json={
                    "resources": [], "pagination": {"total": 0}})
            return httpx.Response(503, text="down")
        if host == "facilitator.payai.network":
            if payai == "listed":
                return httpx.Response(200, json={"totalCalls30d": 2})
            if payai == "down":
                return httpx.Response(500, text="down")
            return httpx.Response(404, json={})
        if host == "settled.tools":
            if settled == "listed":
                return httpx.Response(200, json={
                    "status": "live", "quality": 90,
                    "last_probe_at": "2026-12-24T00:00:00Z"})
            if settled == "down":
                return httpx.Response(502, text="down")
            return httpx.Response(404, json={"error": "not_indexed"})
        if target is not None:
            return target(request)
        return _v2_response()

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_preflight_go_when_known_and_listed(store, index_store):
    _record(store)

    async def go():
        return await preflight.preflight(
            _client(), store, index_store, url=URL
        )

    out = run(go())
    assert out["verdict"] == "GO"
    assert out["quote"]["amount_decimal"] == "0.005"
    assert out["quote"]["payTo"] == SELLER
    assert out["presence"]["listed_count"] == 3
    assert out["delivery_proof"]["checks_recorded"] == 1
    assert out["delivery_proof"]["has_data"] is True
    assert out["payto_flag"] is None


def test_preflight_caution_when_unexamined(store, index_store):
    async def go():
        return await preflight.preflight(
            _client(cdp="not_listed", payai="not_listed",
                    settled="not_listed"),
            store, index_store, url=URL,
        )

    out = run(go())
    assert out["verdict"] == "CAUTION"
    codes = {r["code"] for r in out["reasons"]}
    assert "listed_nowhere_measured" in codes
    assert "no_delivery_proof" in codes
    assert out["delivery_proof"]["has_data"] is False


def test_preflight_unknown_catalogue_never_counts_as_absent(store, index_store):
    """Catalogues that fail to answer read unknown — with every
    catalogue down, nothing was measured, so no 'listed nowhere'
    caution is manufactured; a recorded check on file still
    carries the verdict to GO."""
    _record(store)

    async def go():
        return await preflight.preflight(
            _client(cdp="down", payai="down", settled="down"),
            store, index_store, url=URL,
        )

    out = run(go())
    cats = out["presence"]["catalogues"]
    assert cats["cdp_bazaar"]["status"] == "unknown"
    assert cats["payai"]["status"] == "unknown"
    assert cats["settled"]["status"] == "unknown"
    assert not any(
        r["code"] == "listed_nowhere_measured" for r in out["reasons"]
    )
    assert out["verdict"] == "GO"


def test_preflight_avoid_on_flagged_payto(store, index_store):
    flagged = sorted(verdict.SNAPSHOT["addresses"])[0]

    async def go():
        return await preflight.preflight(
            _client(target=lambda r: _v2_response(pay_to=flagged)),
            store, index_store, url=URL,
        )

    out = run(go())
    assert out["verdict"] == "AVOID"
    assert any(r["code"] == "payto_flagged" for r in out["reasons"])
    assert out["payto_flag"]["reasons"] == ["ofac_sdn"]


def test_preflight_avoid_when_unreachable(store, index_store):
    def boom(request):
        raise httpx.ConnectError("boom", request=request)

    async def go():
        return await preflight.preflight(
            _client(target=boom), store, index_store, url=URL
        )

    out = run(go())
    assert out["verdict"] == "AVOID"
    assert out["liveness"]["challenge_found"] is False
    assert any(r["code"] == "no_readable_sign" for r in out["reasons"])


def test_preflight_requires_exactly_one_target(store, index_store):
    with pytest.raises(ValueError):
        run(preflight.preflight(_client(), store, index_store))
    with pytest.raises(ValueError):
        run(preflight.preflight(
            _client(), store, index_store, url=URL, origin=ORIGIN))


def test_preflight_decision_block_with_evidence(store, index_store):
    """The Astra decision shape: decision + reason_codes +
    observations + evidence age + confidence, riding alongside
    the verdict (the developer sets policy; we supply evidence)."""
    _record(store)

    async def go():
        return await preflight.preflight(
            _client(), store, index_store, url=URL
        )

    out = run(go())
    assert out["decision"] == out["verdict"] == "GO"
    assert out["reason_codes"] == [r["code"] for r in out["reasons"]]
    ev = out["evidence"]
    # 1 recorded check + 3 measured catalogue lookups.
    assert ev["observations"] == 4
    assert ev["evidence_as_of"] is not None
    assert ev["evidence_age_seconds"] is not None
    assert ev["evidence_state"] == "sufficient"
    assert ev["confidence"] == "high"
    assert out["tier"]["name"] == "standard_live"
    assert out["tier"]["price_usd"] == 0.005
    assert out["payment_made_by_this_check"] is False


def test_preflight_insufficient_evidence_state(store, index_store):
    """Nothing observed — no records, every catalogue down —
    reads insufficient_evidence / low, never smoothed over."""
    async def go():
        return await preflight.preflight(
            _client(cdp="down", payai="down", settled="down"),
            store, index_store, url=URL,
        )

    out = run(go())
    assert out["evidence"]["observations"] == 0
    assert out["evidence"]["evidence_state"] == "insufficient_evidence"
    assert out["evidence"]["confidence"] == "low"
    assert out["evidence"]["evidence_as_of"] is None
    assert out["verdict"] == "CAUTION"


def test_preflight_refuses_itself_as_target(store, index_store):
    """A preflight route is never a preflight target: the
    recursion guard answers CAUTION without probing."""
    async def go():
        return await preflight.preflight(
            _client(), store, index_store, url=ORIGIN + "/v1/preflight"
        )

    out = run(go())
    assert out["verdict"] == "CAUTION"
    assert out["reason_codes"] == ["target_is_preflight"]
    assert out["quote"] is None


def test_preflight_origin_shape(store, index_store):
    discovery = {
        "resources": [
            {"resource": URL, "price": "$0.005",
             "accepts": [{"amount": "5000", "network": "eip155:8453",
                          "payTo": SELLER}]}
        ]
    }

    def target(request):
        if request.url.path == "/.well-known/x402":
            return httpx.Response(200, json=discovery)
        return _v2_response()

    async def go():
        return await preflight.preflight(
            _client(target=target), store, index_store, origin=ORIGIN
        )

    out = run(go())
    assert out["target"] == {"type": "origin", "value": ORIGIN}
    assert out["quote"] is None
    assert out["liveness"]["discovery_document_live"] is True
    assert out["presence"]["resources_checked"] == 1
    assert out["presence"]["listed_somewhere_measured"] == 1
    assert out["verdict"] == "GO"
