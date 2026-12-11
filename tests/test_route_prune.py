"""2026-12-11 route prune: 57 -> 30 kept + company-lookup = 31 for
sale; pruned routes are out of discovery/OpenAPI, not purchasable by
any funding path (410 before any debit), and have no Fleet Pass
price. Hidden toolkit handlers still redeem existing pack credits."""

from fastapi.testclient import TestClient

import app.main as main
from app.config import HIDDEN_ROUTES, PRICE_UNITS, PRUNED_ROUTES, REMOVED_ROUTES
from app.discovery import ROUTES
from app.services import fleetpass


def test_counts_and_tables_agree():
    assert len(REMOVED_ROUTES) == 20 and len(HIDDEN_ROUTES) == 7
    assert len(PRICE_UNITS) == len(ROUTES) == 31
    assert set(PRICE_UNITS) == set(ROUTES)
    assert not (PRUNED_ROUTES & set(PRICE_UNITS))
    assert PRICE_UNITS["/v1/company-lookup"] == 30_000


def test_pruned_have_no_fleet_pass_price():
    for route in PRUNED_ROUTES:
        assert fleetpass.price_for("stall-row", route) is None
    assert fleetpass.price_for("token-verdict", "/v1/second-opinion") is None
    assert fleetpass.price_for("lock-smith", "/v1/re-audit") is None
    assert fleetpass.price_for("stall-row", "/v1/company-lookup") == 30_000


def test_pruned_not_purchasable_and_not_discovered():
    with TestClient(main.app, raise_server_exceptions=False) as c:
        manifest = c.get("/.well-known/x402").json()
        resources = {r["resource"] for r in manifest["resources"]}
        paths = c.get("/openapi.json").json()["paths"]
        quote = c.get("/quote").json()
        for route in sorted(PRUNED_ROUTES):
            assert not any(r.endswith(route) for r in resources), route
            assert route not in paths, route
            # Per-call, Fleet Pass and entitlement presentations all 410.
            for headers in ({}, {"x-fleet-pass": "pass_x"},
                            {"x-entitlement": "token_x"}):
                resp = c.post(route, json={}, headers=headers)
                assert resp.status_code == 410, (route, headers, resp.text[:120])
                assert resp.json()["code"] == "route_retired"
            debit = c.post("/v1/fleet-pass/debit", json={
                "pass_id": "pass_x", "service": "stall-row", "route": route})
            assert debit.status_code == 422, route
        assert "/v1/company-lookup" in paths
        assert quote["endpoints"]["/v1/company-lookup"]["price_units"] == 30_000
        assert not (PRUNED_ROUTES & set(quote["endpoints"]))


def test_company_lookup_unpaid_402_terms():
    with TestClient(main.app, raise_server_exceptions=False) as c:
        resp = c.post("/v1/company-lookup", json={"query": "Apple Inc."})
    assert resp.status_code == 402
    body = resp.json()
    accept = body["accepts"][0]
    assert accept["amount"] == "30000"
    assert accept["payTo"] == main.settings.pay_to
    assert accept["network"] == main.settings.network
