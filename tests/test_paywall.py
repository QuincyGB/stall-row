"""The paywall contract for the whole row: every unpaid call gets a 402
whose accepts carry that route's exact price (USDC on Base, owner
payTo) and the route's full Bazaar discovery extension; free routes
stay open."""

import base64
import json

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.config import PRICE_UNITS, SOLANA_ACCEPT_PATHS

USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
OWNER = "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"

BODIES = {
    "/v1/wallet-snapshot": {"address": OWNER},
    "/v1/company-lookup": {"query": "Apple Inc."},
    "/v1/lockfile-verdict": {"filename": "requirements.txt", "content": "requests==2.19.1\n"},
    "/v1/citation-check": {"claims": [{"doi": "10.1038/nature12373"}]},
    "/v1/sec-filing-delta": {"ticker": "AAPL", "since": "2026-12-01"},
    "/v1/weather-forecast": {"lat": 40.7128, "lon": -74.006},
    "/v1/federal-awards": {"keyword": "SpaceX"},
    "/v1/regulation-diff": {"term": "artificial intelligence", "since": "2026-12-01"},
    "/v1/trial-status-diff": {"nct_id": "NCT01234567"},
    "/v1/court-docket-search": {"query": "Example Corp"},
    "/v1/macro-latest": {"series_id": "CPIAUCSL"},
    "/v1/fda-recalls": {"search": "Example Pharma"},
    "/v1/pdf-to-markdown": {"pdf_base64": "JVBERi0xLjQK"},
    "/v1/deliverability-verdict": {"domain": "example.com"},
    "/v1/tls-check": {"host": "example.com"},
    "/v1/agent-lookup": {"agent_id": 97809},
    "/v1/allowance-audit": {"address": OWNER},
    "/v1/tx-decoder": {"tx_hash": "0x" + "ab" * 32},
    "/v1/gas-oracle": {},
    "/v1/wallet-verdict": {"address": OWNER},
    "/v1/pre-trade-guard": {"pay_to": OWNER},
    "/v1/tube-search": {"query": "x402"},
    "/v1/page-to-markdown": {"url": "https://www.x402.org/"},
    "/v1/video-details": {"video": "dQw4w9WgXcQ"},
    "/v1/video-transcript": {"video": "dQw4w9WgXcQ"},
    "/v1/page-metadata": {"url": "https://www.x402.org/"},
    "/v1/feed-digest": {"url": "https://www.x402.org/feed.xml"},
    "/v1/url-unshorten": {"url": "https://www.x402.org/"},
    "/v1/repo-readme": {"repo": "QuincyGB/token-verdict"},
    "/v1/tube-search/batch": {"queries": ["x402"]},
    "/v1/page-to-markdown/batch": {"urls": ["https://www.x402.org/"]},
    "/v1/repo-vitals": {"repo": "QuincyGB/token-verdict"},
    "/v1/price-check": {"keywords": "token verdict"},
    "/v1/card-smith": {"mode": "grade", "card": {"name": "x"}},
    "/v1/job-scout": {},
    "/v1/recheck": {"url": "https://www.x402.org/"},
    "/v1/index/changes": {},
    "/v1/index/history": {},
    "/v1/orchestrate": {"address": "0x940181a94A35A4569E4529A3CDfB74e38FD98631", "service_url": "https://www.x402.org/", "listing_url": "https://www.x402.org/"},
    "/v1/watch-pack": {"wallet_address": OWNER, "token_address": USDC},
    "/v1/inspector-daily-pack": {"endpoint_url": "https://www.x402.org/", "wallet_address": OWNER, "token_address": USDC},
    "/v1/morning-digest": {"wallet_address": OWNER, "token_address": USDC},
    "/v1/preflight": {"url": "https://www.x402.org/"},
    "/v1/seller-check": {"origin": "https://www.x402.org"},
    "/v1/counterparty-report": {"pay_to": OWNER},
    "/v1/counterparty-report/deep": {"pay_to": OWNER},
    "/v1/counterparty-report/refresh": {"pay_to": OWNER},
    "/v1/counterparty-report/batch": {"pay_tos": [OWNER]},
    "/v1/recheck/plus": {"url": "https://www.x402.org/"},
    "/v1/orchestrate/deep": {"address": "0x940181a94A35A4569E4529A3CDfB74e38FD98631", "service_url": "https://www.x402.org/", "listing_url": "https://www.x402.org/"},
    "/v1/alert-pack": {"target_kind": "wallet", "target": OWNER},
    "/v1/watch-subscription": {"watch_kind": "contract", "target": OWNER},
    "/v1/counterparty-watch": {"address": OWNER},
    "/v1/sanctions-check": {"address": OWNER},
    "/v1/wallet-ping": {"address": OWNER},
    "/v1/liquidity-check": {"token_address": USDC, "trade_size_usd": 1000},
    "/v1/pre-trade-pack": {"token": USDC, "counterparty": OWNER},
    "/v1/due-diligence-pack": {"wallet": OWNER},
    "/v1/grade-my-stall": {"resource_url": "https://www.x402.org/"},
    "/v1/receipt-verify": {"tx_hash": "0x" + "ab" * 32},
    "/v1/flagged-paytos": {},
    "/v1/agent-card-verify": {"agent_id": 97809},
    "/v1/recheck/pack": {"url": "https://www.x402.org/"},
    "/v1/fleet-check": {"origins": ["https://www.x402.org"]},
    "/v1/fleet-check/pack": {"origins": ["https://www.x402.org"]},
    "/v1/toolkit/pack": {},
    "/v1/fleet-pass": {},
    "/v1/fleet-pass-20": {},
    "/v1/entitlement-pass": {},
    "/v1/entitlement-pack": {},
    "/v1/sign-read": {"url": "https://www.x402.org/"},
    "/v1/score-book": {"url": "https://www.x402.org/"},
    "/v1/guard": {"url": "https://www.x402.org/"},
    "/v1/ledger-dataset": {},
    "/v1/ledger-dataset/full": {},
    "/v1/physical": {"url": "https://www.x402.org/"},
    "/v1/payto-pin/verify": {"pin_id": "pin_9c73fa7ea40a6411b6517bd8cb3465a6"},
}


@pytest.fixture(scope="module")
def client():
    return TestClient(main.app, raise_server_exceptions=False)


def _challenge(response):
    raw = response.headers.get("payment-required")
    assert raw, "402 response must carry a payment-required header"
    return json.loads(base64.b64decode(raw))


SOLANA_NETWORK = "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"
SOLANA_USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
SOLANA_PAY_TO = "FeyyAfoCbn1psQ6x8gxN8YQbXZVpTSibZwP6mkXckXUJ"
# The routes in config.SOLANA_ACCEPT_PATHS carry a second, Solana
# accept (same per-route USD price) — every other route stays
# single-accept Base, exactly as before. Derived from the config so
# this contract can never drift from the accepts builder's own scope.
DUAL_ACCEPT_PATHS = set(SOLANA_ACCEPT_PATHS)


@pytest.mark.parametrize("path", sorted(PRICE_UNITS))
def test_unpaid_route_is_paywalled_at_exact_price(client, path):
    r = client.post(path, json=BODIES[path])
    assert r.status_code == 402, f"{path} -> {r.status_code}"
    challenge = _challenge(r)
    assert challenge["x402Version"] == 2
    accepts = challenge["accepts"]
    assert len(accepts) == (2 if path in DUAL_ACCEPT_PATHS else 1)
    a = accepts[0]
    assert a["scheme"] == "exact"
    assert a["network"] == "eip155:8453"
    assert a["asset"] == USDC
    assert a["amount"] == str(PRICE_UNITS[path]), f"{path} amount {a['amount']}"
    assert a["payTo"] == main.settings.pay_to == OWNER
    if path in DUAL_ACCEPT_PATHS:
        s = accepts[1]
        assert s["scheme"] == "exact"
        assert s["network"] == SOLANA_NETWORK
        assert s["asset"] == SOLANA_USDC
        assert s["amount"] == str(PRICE_UNITS[path])
        assert s["payTo"] == SOLANA_PAY_TO


@pytest.mark.parametrize("path", sorted(PRICE_UNITS))
def test_402_carries_full_bazaar_extension(client, path):
    r = client.post(path, json=BODIES[path])
    out = _challenge(r)["extensions"]["bazaar"]["info"]["output"]
    assert "schema" in out, f"{path} extension output has no schema (hollow)"
    assert "properties" in out["schema"], f"{path} output schema types no fields"


def test_free_routes_stay_open(client):
    assert client.get("/health").status_code == 200
    quote = client.get("/quote")
    assert quote.status_code == 200
    body = quote.json()
    assert set(body["endpoints"]) == set(PRICE_UNITS)
    assert client.get("/.well-known/x402").status_code == 200
    assert client.get("/skill.md").status_code == 200
    assert client.get("/llms.txt").status_code == 200
