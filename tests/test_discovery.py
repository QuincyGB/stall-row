"""StallRow's own cataloging wiring — every one of the 13 routes must
meet the standard ListSmith grades others by:

  * facilitator selection is config-driven (PayAI by URL alone, CDP
    only with URL + both keys, keyless default otherwise);
  * every route description is UNDER 500 chars with a use-when line;
  * every route's bazaar extension carries a full typed output schema,
    passes BOTH x402 SDK validators, and its shipped example validates
    against that schema;
  * the manifest lists all 13 resources with accepts identical to the
    live challenges (exact units, USDC on Base, owner payTo).
"""

import os

import jsonschema
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.config import PRICE_UNITS, Settings, load_settings
from app.discovery import ROUTES, route_extension, x402_manifest

CDP_URL = "https://api.cdp.coinbase.com/platform/v2/x402"
PAYAI_URL = "https://facilitator.payai.network"
OWNER = "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"  # ops payTo (2026-12-10)
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


def _settings(**env):
    keys = ["X402_FACILITATOR_URL", "CDP_API_KEY_ID", "CDP_API_KEY_SECRET"]
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    os.environ.update(env)
    try:
        return load_settings()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v



def test_forty_three_routes_priced_as_specified():
    assert PRICE_UNITS == {
        "/v1/wallet-snapshot": 5000,
        "/v1/allowance-audit": 5000,
        "/v1/tx-decoder": 5000,
        "/v1/gas-oracle": 5000,
        "/v1/wallet-verdict": 20000,
        "/v1/tube-search": 5000,
        "/v1/page-to-markdown": 5000,
        "/v1/page-metadata": 5000,
        "/v1/video-details": 5000,
        "/v1/video-transcript": 5000,
        "/v1/repo-vitals": 5000,
        "/v1/price-check": 30000,
        "/v1/card-smith": 30000,
        "/v1/recheck": 5000,
        "/v1/index/history": 10000,
        "/v1/orchestrate": 100000,
        "/v1/counterparty-report": 100000,
        "/v1/counterparty-watch": 30000,
        "/v1/watch-pack": 100000,
        "/v1/inspector-daily-pack": 990000,
        "/v1/morning-digest": 250000,
        "/v1/preflight": 5000,
        "/v1/seller-check": 30000,
        "/v1/sanctions-check": 30000,
        "/v1/wallet-ping": 5000,
        "/v1/liquidity-check": 30000,
        "/v1/pre-trade-pack": 100000,
        "/v1/due-diligence-pack": 100000,
        "/v1/receipt-verify": 2000,
        "/v1/recheck/pack": 100000,
        "/v1/fleet-check": 30000,
        "/v1/fleet-check/pack": 100000,
        "/v1/fleet-pass": 5000000,
        "/v1/guard": 10000,
        "/v1/ledger-dataset/full": 100000,
        "/v1/payto-pin/verify": 10000,
        "/v1/company-lookup": 30000,
        "/v1/lockfile-verdict": 30000,
        "/v1/citation-check": 30000,
        "/v1/sec-filing-delta": 30000,
        "/v1/weather-forecast": 30000,
        "/v1/federal-awards": 30000,
        "/v1/regulation-diff": 30000,
        "/v1/trial-status-diff": 30000,
        "/v1/court-docket-search": 30000,
        "/v1/macro-latest": 30000,
        "/v1/fda-recalls": 30000,
        "/v1/pdf-to-markdown": 30000,
        "/v1/deliverability-verdict": 30000,
        "/v1/tls-check": 30000,
        "/v1/agent-lookup": 5000,
    }
    assert sum(PRICE_UNITS.values()) == 7792000  # + 11 deploy-all50 routes @ $0.03, 2026-12-20; + page-metadata reprieve @ $0.005, 2026-12-21; + watch-pack @ $0.10, 2026-12-25; + inspector-daily-pack @ $0.99 + morning-digest @ $0.25, 2026-12-25; + preflight @ $0.005 + seller-check @ $0.03, 2026-12-25
    assert set(ROUTES) == set(PRICE_UNITS)


def test_payai_selected_by_url_alone():
    s = _settings(X402_FACILITATOR_URL=PAYAI_URL)
    assert s.use_payai is True and s.use_cdp is False


def test_cdp_needs_url_and_both_keys():
    assert _settings(X402_FACILITATOR_URL=CDP_URL).use_cdp is False
    assert _settings(X402_FACILITATOR_URL=CDP_URL, CDP_API_KEY_ID="id").use_cdp is False
    s = _settings(X402_FACILITATOR_URL=CDP_URL, CDP_API_KEY_ID="id", CDP_API_KEY_SECRET="<redacted>")
    assert s.use_cdp is True and s.use_payai is False


def test_defaults_are_stallrow_terms():
    s = _settings()
    assert s.pay_to == OWNER
    assert s.network == "eip155:8453"
    assert s.service_name == "stall-row"
    assert s.prices["/v1/card-smith"] == "$0.03"
    assert s.prices["/v1/gas-oracle"] == "$0.005"


@pytest.mark.parametrize("path", sorted(ROUTES))
def test_description_under_500_with_use_when(path):
    d = ROUTES[path]["description"]
    assert len(d) < 500, f"{path}: {len(d)} chars"
    assert "Use this when" in d, path


@pytest.mark.parametrize("path", sorted(ROUTES))
def test_extension_passes_both_sdk_validators(path):
    from x402.extensions.bazaar import (
        validate_discovery_extension,
        validate_discovery_extension_spec,
    )

    ext = route_extension(path)
    result = validate_discovery_extension(ext)
    assert result.valid, f"{path}: {result.errors}"
    spec = validate_discovery_extension_spec(ext)
    assert spec.valid, f"{path}: {spec.errors}"
    # 2026-12-14 header budget: typed output schema stays full in
    # info; the meta-schema does not repeat it.
    assert ext["info"]["output"]["schema"] == ROUTES[path]["output_schema"]
    assert ext["info"]["output"]["example"] == ROUTES[path]["output_example"]
    assert ext["schema"]["properties"]["output"]["properties"]["example"] == {
        "type": "object"
    }
    assert ext["schema"]["properties"]["input"]["properties"]["body"] == (
        ROUTES[path]["input_schema"]
    )
    jsonschema.validate(instance=ext["info"], schema=ext["schema"])


@pytest.mark.parametrize("path", sorted(ROUTES))
def test_example_validates_against_output_schema(path):
    r = ROUTES[path]
    jsonschema.validate(r["output_example"], r["output_schema"])


@pytest.mark.parametrize("path", sorted(ROUTES))
def test_output_schema_types_real_fields(path):
    props = ROUTES[path]["output_schema"].get("properties") or {}
    assert len(props) >= 3, f"{path} output schema is thin"
    for name, sub in props.items():
        assert "type" in sub, f"{path}.{name} untyped"


def test_manifest_lists_all_with_matching_accepts():
    manifest = x402_manifest(main.settings, "https://stall-row.example.com")
    paid = [r for r in manifest["resources"] if r["method"] == "POST"]
    assert len(paid) == 51
    for r in paid:
        path = r["resource"].removeprefix("https://stall-row.example.com")
        a = r["accepts"][0]
        assert a["amount"] == str(PRICE_UNITS[path]), path
        assert a["asset"] == USDC
        assert a["payTo"] == OWNER
        assert a["network"] == "eip155:8453"
        assert len(r["description"]) < 500
        assert r["outputSchema"] == {
            **ROUTES[path]["output_schema"],
            "example": ROUTES[path]["output_example"],
        }
        assert r["inputSchema"] == {
            **ROUTES[path]["input_schema"],
            "example": ROUTES[path]["input_example"],
        }


def test_live_manifest_endpoint_matches():
    client = TestClient(main.app, raise_server_exceptions=False)
    body = client.get("/.well-known/x402").json()
    assert body["service"] == "stall-row"
    assert len([r for r in body["resources"] if r["method"] == "POST"]) == 51


def test_manifest_embeds_worked_examples_for_every_priced_route():
    manifest = x402_manifest(main.settings, "https://stall-row.example.com")
    paid = [r for r in manifest["resources"] if r["method"] == "POST"]
    assert len(paid) == 51
    for r in paid:
        path = r["resource"].removeprefix("https://stall-row.example.com")
        assert "example" in r["inputSchema"], path
        assert "example" in r["outputSchema"], path
        assert r["inputSchema"]["example"] == ROUTES[path]["input_example"], path
        assert r["outputSchema"]["example"] == ROUTES[path]["output_example"], path
        # Embedding must not mutate the canonical ROUTES schemas.
        assert "example" not in ROUTES[path]["input_schema"], path
        assert "example" not in ROUTES[path]["output_schema"], path


def test_live_manifest_embeds_worked_examples_for_every_priced_route():
    client = TestClient(main.app, raise_server_exceptions=False)
    body = client.get("/.well-known/x402").json()
    paid = [r for r in body["resources"] if r["method"] == "POST"]
    assert len(paid) == 51
    for r in paid:
        path = r["resource"][r["resource"].index("/v1/") :]
        assert r["inputSchema"]["example"] == ROUTES[path]["input_example"], path
        assert r["outputSchema"]["example"] == ROUTES[path]["output_example"], path


def test_pack_output_example_fits_settled_sample_cap():
    """Settled's extractor silently drops output examples serialized
    larger than ~1.5 KB (fleet lesson, 2026-10-25) — the pack route's
    example, generated from a real local buy run, stays under it."""
    import json as _json

    example = ROUTES["/v1/recheck/pack"]["output_example"]
    assert len(_json.dumps(example).encode()) <= 1450


@pytest.mark.parametrize(
    "path", ["/v1/fleet-check", "/v1/fleet-check/pack"]
)
def test_fleet_check_output_examples_fit_settled_sample_cap(path):
    """Same Settled sample cap for the Fleet Check routes: their
    examples are generated from real local runs and stay under it."""
    import json as _json

    example = ROUTES[path]["output_example"]
    assert len(_json.dumps(example).encode()) <= 1450
