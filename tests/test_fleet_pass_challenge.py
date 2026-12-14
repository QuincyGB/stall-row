"""Next-20 items 13 + 16 for stall-row, plus the pass-table gap fix.

Item 13: every per-call route's 402 challenge carries the Fleet
Pass value line in the challenge's `fleet-pass` extension — $5
prepaid credit (POST /v1/fleet-pass here, 90-day expiry) spends at
list price fleet-wide, plus StallRow's entitlement-credit math
(1 credit per call: $5 pack = 1,000 credits / 90 days, $9 pass =
1,800 credits / 30 days). Prepaid products (pass / entitlement /
pack buys, alert packs) are exempt: a pass cannot buy a pass, so
their challenges carry NO line.
Item 16: the app-served agent card declares the a2a-x402 extension.
Gap fix: FLEET_ROUTES now prices lock-smith's W-B routes (re-audit,
contract-watch, approval-watch) and stall-row's video-details /
batch routes — the ledger previously refused their pass debits.
"""

import base64
import json

from fastapi.testclient import TestClient

from app import main
from app.config import PRICE_UNITS, load_settings
from app.discovery import ROUTES, agent_card
from app.services import fleetpass as fleetpass_svc

A2A_X402_URI = "https://github.com/google-a2a/a2a-x402/v0.1"

EXEMPT = {
    "/v1/recheck/pack",
    "/v1/toolkit/pack",
    "/v1/fleet-check/pack",
    "/v1/fleet-pass",
    "/v1/fleet-pass-20",
    "/v1/entitlement-pass",
    "/v1/entitlement-pack",
    "/v1/alert-pack",
    "/v1/watch-subscription",
}


def _challenge(client, path):
    r = client.post(path, json=ROUTES[path]["input_example"])
    assert r.status_code == 402, (path, r.status_code, r.text[:200])
    header = r.headers.get("payment-required")
    assert header, f"{path}: payment-required header missing"
    ch = json.loads(base64.b64decode(header))
    assert r.json() == ch, f"{path}: body must mirror header"
    return ch


def test_every_per_call_challenge_carries_fleet_pass_math():
    client = TestClient(main.app, raise_server_exceptions=False)
    for path in sorted(ROUTES):
        ch = _challenge(client, path)
        if path in EXEMPT:
            assert "fleet-pass" not in ch["extensions"], path
            continue
        if path == "/v1/orchestrate/deep":
            # Round 3 item 7: deep's $5+ pass pitch is pulled; its
            # challenge carries the mini-bundle extension instead.
            assert "fleet-pass" not in ch["extensions"], path
            assert ch["extensions"]["mini-bundle"]["info"]["bundle"]["total_usd"] < 5
            continue
        info = ch["extensions"]["fleet-pass"]["info"]
        if path == "/v1/ledger-dataset/full":
            # 2026-12-14 header budget: compact form on this route only.
            assert info == {
                "product": "Fleet Pass",
                "buy": "POST https://stall-row-production.up.railway.app/v1/fleet-pass",
                "pass_price_usd": "5.00",
                "header": "x-fleet-pass",
            }, path
            assert len(ch["resource"]["description"]) <= 500, path
            continue
        line = info["description"]
        units = PRICE_UNITS[path]
        assert "Fleet Pass" in line and "90-day" in line, (path, line)
        assert f"{5_000_000 // units} calls" in line, (path, line)
        assert "x-fleet-pass" in line, (path, line)
        # StallRow-only entitlement math (1 credit per call).
        assert "Existing entitlement credits" in line, (path, line)
        assert len(ch["resource"]["description"]) <= 500, path


def test_pass_table_prices_newly_covered_routes():
    assert fleetpass_svc.price_for("lock-smith", "/v1/re-audit") is None  # pruned
    assert fleetpass_svc.price_for("lock-smith", "/v1/contract-watch") == 30_000
    assert fleetpass_svc.price_for("lock-smith", "/v1/approval-watch") == 30_000
    assert fleetpass_svc.price_for("stall-row", "/v1/video-details") == 5_000
    assert fleetpass_svc.price_for("stall-row", "/v1/tube-search/batch") is None
    assert fleetpass_svc.price_for("stall-row", "/v1/page-to-markdown/batch") is None
    # Prepaid products stay unpriceable by the pass, by design.
    for path in EXEMPT:
        assert fleetpass_svc.price_for("stall-row", path) is None, path


def test_agent_card_declares_a2a_x402():
    card = agent_card(load_settings(), "https://stall-row.example")
    exts = card["capabilities"]["extensions"]
    assert [e["uri"] for e in exts] == [A2A_X402_URI]
    assert exts[0]["required"] is True
