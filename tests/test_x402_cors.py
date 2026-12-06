"""x402 browser-agent CORS on priced routes (fleet upgrade 2026-12-05).

Pins:
  * OPTIONS preflight on a priced route answers 204 with
    Access-Control-Allow-Origin: * and an Allow-Headers list that
    includes PAYMENT-SIGNATURE (x402 v2) and X-PAYMENT (v1);
  * an unpaid POST to a priced route returns 402 whose response
    exposes PAYMENT-REQUIRED via Access-Control-Expose-Headers, so a
    browser agent can read the challenge cross-origin.
"""

from fastapi.testclient import TestClient

import app.main as main

client = TestClient(main.app, raise_server_exceptions=False)


def test_preflight_on_priced_route_allows_payment_signature():
    r = client.options(
        "/v1/gas-oracle",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "payment-signature, content-type",
        },
    )
    assert r.status_code == 204
    assert r.headers.get("access-control-allow-origin") == "*"
    allow = r.headers.get("access-control-allow-headers", "").lower()
    assert "payment-signature" in allow
    assert "x-payment" in allow


def test_402_on_priced_route_exposes_payment_required():
    r = client.post(
        "/v1/gas-oracle",
        json={},
        headers={"Origin": "https://example.com"},
    )
    assert r.status_code == 402
    assert r.headers.get("access-control-allow-origin") == "*"
    expose = r.headers.get("access-control-expose-headers", "").lower()
    assert "payment-required" in expose


def test_preflight_on_root_path_prefixed_priced_route():
    # The PC host runs uvicorn with --root-path /stall-row; requests
    # arrive prefixed and must still get the priced-route CORS answer.
    r = client.options(
        "/stall-row/v1/gas-oracle",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "payment-signature, content-type",
        },
    )
    assert r.status_code == 204
    assert r.headers.get("access-control-allow-origin") == "*"
