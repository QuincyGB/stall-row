"""Catalogue presence lookups (services/catalogues.py): live
per-catalogue reads for Preflight and Seller Check. The honesty
contract is the point: a failed lookup is "unknown", NEVER
"not listed", and x402scan — which has no public per-resource
lookup — is reported not_covered, never guessed. Fully offline
(MockTransport)."""

import asyncio

import httpx

from app.services import catalogues

PAY_TO = "0x1111111111111111111111111111111111111111"
URL = "https://93.184.216.34/v1/thing"


def run(coro):
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_cdp_listed():
    def handler(request):
        assert request.url.params["payTo"] == PAY_TO
        return httpx.Response(
            200,
            json={
                "resources": [
                    {"resource": URL, "l30DaysUniquePayers": 3,
                     "l30DaysTotalCalls": 9, "lastCalledAt": "2026-12-20T00:00:00Z"}
                ],
                "pagination": {"total": 1},
            },
        )

    out = run(catalogues.cdp_presence(_client(handler), PAY_TO, URL))
    assert out["status"] == "listed"
    assert out["unique_payers_30d"] == 3
    assert out["total_calls_30d"] == 9


def test_cdp_not_listed():
    def handler(request):
        return httpx.Response(
            200,
            json={"resources": [{"resource": "https://x.example/v1/other"}],
                  "pagination": {"total": 1}},
        )

    out = run(catalogues.cdp_presence(_client(handler), PAY_TO, URL))
    assert out["status"] == "not_listed"


def test_cdp_failure_is_unknown_not_absent():
    def handler(request):
        return httpx.Response(503, text="down")

    out = run(catalogues.cdp_presence(_client(handler), PAY_TO, URL))
    assert out["status"] == "unknown"


def test_cdp_no_payto_is_unknown():
    out = run(catalogues.cdp_presence(_client(lambda r: httpx.Response(200)), None, URL))
    assert out["status"] == "unknown"
    assert "No payTo" in out["detail"]


def test_payai_listed_and_not_listed():
    out = run(catalogues.payai_presence(
        _client(lambda r: httpx.Response(200, json={"totalCalls30d": 4})), URL))
    assert out["status"] == "listed"
    assert out["total_calls_30d"] == 4

    out = run(catalogues.payai_presence(
        _client(lambda r: httpx.Response(404, json={})), URL))
    assert out["status"] == "not_listed"

    out = run(catalogues.payai_presence(
        _client(lambda r: httpx.Response(500, text="x")), URL))
    assert out["status"] == "unknown"


def test_settled_live_stale_and_absent():
    out = run(catalogues.settled_presence(
        _client(lambda r: httpx.Response(
            200, json={"status": "live", "quality": 88,
                       "last_probe_at": "2026-12-24T00:00:00Z"})), URL))
    assert out["status"] == "listed"
    assert out["quality"] == 88
    assert out["last_called_at"] == "2026-12-24T00:00:00Z"

    out = run(catalogues.settled_presence(
        _client(lambda r: httpx.Response(
            200, json={"status": "stale"})), URL))
    assert out["status"] == "not_listed"
    assert "stale" in out["detail"]

    out = run(catalogues.settled_presence(
        _client(lambda r: httpx.Response(
            404, json={"error": "not_indexed"})), URL))
    assert out["status"] == "not_listed"

    out = run(catalogues.settled_presence(
        _client(lambda r: httpx.Response(502, text="x")), URL))
    assert out["status"] == "unknown"


def test_presence_for_combines_and_never_covers_x402scan():
    def handler(request):
        host = request.url.host
        if host == "api.cdp.coinbase.com":
            return httpx.Response(200, json={"resources": [{"resource": URL}],
                                             "pagination": {"total": 1}})
        if host == "facilitator.payai.network":
            return httpx.Response(404, json={})
        if host == "settled.tools":
            return httpx.Response(404, json={"error": "not_indexed"})
        raise AssertionError(host)

    out = run(catalogues.presence_for(
        _client(handler), pay_to=PAY_TO, resource_url=URL))
    assert out["listed_in"] == ["cdp_bazaar"]
    assert out["listed_count"] == 1
    assert out["catalogues"]["x402scan"]["status"] == "not_covered"
    assert out["catalogues"]["payai"]["status"] == "not_listed"
