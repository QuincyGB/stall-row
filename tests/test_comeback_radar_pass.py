"""Next-20 Round 2 items 12 + 14: radar follow-through in-band
(comeback pricing for radar-quiet returning buyers; the
second-purchase Fleet Pass offer) and the Fleet Pass landing +
pass-first pricing on /v1/orchestrate/deep.

Pinned here:
  * comeback price math is exactly half the live list price;
  * eligibility is the radar's own quiet-buyer definition
    (>= 2 prior purchases at this stall, last one >= 14 days ago),
    evaluated on the pre-delivery snapshot;
  * the code is minted ONLY into the eligible wallet's own return
    delivery, is wallet-bound in the store, single-use, and its
    redemption runs the recheck-family call at the comeback price
    recorded under the wallet (funding=comeback in the ledger
    payload builder);
  * negative cases: a non-flagged wallet gets no code and list
    price everywhere; a first-time wallet gets no second-purchase
    pass offer; an invalid / spent / out-of-scope code is refused
    with no fallback charge;
  * /v1/orchestrate/deep's 402 carries the pass-first comparison
    with real math, other routes keep the standard line;
  * GET /fleet-pass is a free landing whose per-route math matches
    the pass price table, and it is NOT a priced route.

The per-call deliveries use the same in-process passthrough harness
as tests/test_loop_offer_fleetwide.py (the paywall contract itself
is pinned by test_paywall.py); the redemption path runs against
the real middleware, funded by the code alone.
"""

import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app import discovery
from app.config import PRICE_UNITS
from app.services import comeback, fleetpass, recheck
from app.services.recheck import PackError

WALLET = "0x1111111111111111111111111111111111111111"
WALLET2 = "0x2222222222222222222222222222222222222222"
WEB_URL = "https://93.184.216.34/story"
DAY = 86_400


@pytest.fixture()
def store(tmp_path):
    return recheck.WatchStore(str(tmp_path / "w.db"))


def _payload(wallet):
    auth_fields = {
        "from": wallet,
        "to": "0x4e31ec77ca099fd95cbc1c4042ca26a249a38181",
        "value": "0",
        "validAfter": "0",
        "validBefore": "9999999999",
        "nonce": "0x" + "00" * 32,
    }
    inner = SimpleNamespace(**{"authorization": auth_fields, "signature": "0xdeadbeef"})
    return SimpleNamespace(payload=inner)


def _settled_client(monkeypatch, tmp_path, wallet=WALLET):
    fresh = recheck.WatchStore(str(tmp_path / "w.db"))
    monkeypatch.setattr(main, "_recheck_store", fresh)

    async def _no_record(request, response, credential=None, debit_id=None):
        return None

    monkeypatch.setattr(main, "_record_delivery_or_raise", _no_record)

    async def passthrough(request, call_next):
        request.state.payment_payload = _payload(wallet)
        return await call_next(request)

    monkeypatch.setattr(main, "_payment_middleware", passthrough)
    return TestClient(main.app, raise_server_exceptions=False), fresh


def _score_book(client):
    return client.post("/v1/score-book", json={"pay_to": WALLET})


def _seed(store, wallet, calls, age_days, route="/v1/score-book"):
    now = time.time()
    for i in range(calls):
        store.record_payer_delivery(
            wallet, route, PRICE_UNITS[route],
            now_epoch=now - age_days * DAY - i * 3600,
        )


# --- price math + eligibility (service level) ----------------------------

def test_comeback_prices_are_half_list():
    assert comeback.list_units("/v1/recheck") == 5_000
    assert comeback.comeback_units("/v1/recheck") == 2_500
    assert comeback.list_units("/v1/recheck/plus") == 30_000
    assert comeback.comeback_units("/v1/recheck/plus") == 15_000
    for route in comeback.COMEBACK_ROUTES:
        assert comeback.comeback_units(route) * 2 == PRICE_UNITS[route]


def test_eligibility_uses_radar_definitions(store):
    now = time.time()
    _seed(store, WALLET, calls=2, age_days=20)
    snap = store.payer_history(WALLET)
    assert comeback.eligible(snap, now) is True
    # Only one prior purchase: not a repeat buyer yet.
    _seed(store, WALLET2, calls=1, age_days=20)
    assert comeback.eligible(store.payer_history(WALLET2), now) is False
    # Repeat buyer who never went quiet: not eligible.
    store2 = recheck.WatchStore.__new__(recheck.WatchStore)
    assert comeback.eligible(None, now) is False
    assert comeback.eligible({"calls": 5, "last_seen_epoch": now - 13 * DAY}, now) is False
    assert comeback.eligible({"calls": 5, "last_seen_epoch": now - 14 * DAY}, now) is True


# --- store: mint / spend / refund ------------------------------------------

def test_mint_is_single_live_code_per_wallet(store):
    a = store.mint_comeback_code(WALLET)
    b = store.mint_comeback_code(WALLET)
    assert a["code"] == b["code"]
    assert a["code"].startswith(comeback.CODE_PREFIX)
    assert a["wallet"] == WALLET
    assert a["redeemed"] is False and a["expired"] is False
    other = store.mint_comeback_code(WALLET2)
    assert other["code"] != a["code"]


def test_spend_and_double_spend(store):
    code = store.mint_comeback_code(WALLET)["code"]
    red = store.spend_comeback_code(code, "/v1/recheck")
    assert red["wallet"] == WALLET
    assert red["list_units"] == 5_000 and red["comeback_units"] == 2_500
    assert store.get_comeback_code(code)["redeemed"] is True
    with pytest.raises(PackError) as e:
        store.spend_comeback_code(code, "/v1/recheck")
    assert e.value.http_status == 409


def test_spend_refusals(store):
    with pytest.raises(PackError) as e:
        store.spend_comeback_code("comeback_nope", "/v1/recheck")
    assert e.value.http_status == 404
    now = time.time()
    code = store.mint_comeback_code(WALLET, now_epoch=now - 31 * DAY)["code"]
    # Minted 31 days ago with a 30-day TTL: already expired.
    with pytest.raises(PackError) as e:
        store.spend_comeback_code(code, "/v1/recheck", now_epoch=now)
    assert e.value.http_status == 410
    code2 = store.mint_comeback_code(WALLET2)["code"]
    with pytest.raises(PackError) as e:
        store.spend_comeback_code(code2, "/v1/score-book")
    assert e.value.http_status == 422


def test_refund_restores_code(store):
    code = store.mint_comeback_code(WALLET)["code"]
    red = store.spend_comeback_code(code, "/v1/recheck/plus")
    assert red["comeback_units"] == 15_000
    assert store.refund_comeback_redemption(red["redemption_id"]) is True
    assert store.get_comeback_code(code)["redeemed"] is False
    assert store.refund_comeback_redemption(red["redemption_id"]) is False
    # And the restored code spends again.
    store.spend_comeback_code(code, "/v1/recheck/plus")


# --- delivery layer: issuance + second-purchase offer ----------------------

def test_quiet_returning_wallet_gets_code_in_its_delivery(monkeypatch, tmp_path):
    client, fresh = _settled_client(monkeypatch, tmp_path)
    _seed(fresh, WALLET, calls=2, age_days=20)
    r = _score_book(client)
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]["returning_payer"]
    offer = block["comeback_offer"]
    assert offer["code"] == fresh.live_comeback_code(WALLET)["code"]
    assert offer["header"] == "x-comeback-code"
    assert offer["routes"]["/v1/recheck"] == {"list_usd": 0.005, "comeback_usd": 0.0025}
    assert offer["routes"]["/v1/recheck/plus"] == {"list_usd": 0.03, "comeback_usd": 0.015}
    # A second-purchase offer is NOT this wallet's moment (3rd purchase).
    assert "fleet_pass_offer" not in block


def test_recent_repeat_wallet_gets_no_code(monkeypatch, tmp_path):
    client, fresh = _settled_client(monkeypatch, tmp_path)
    _seed(fresh, WALLET, calls=3, age_days=2)
    r = _score_book(client)
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]["returning_payer"]
    assert "comeback_offer" not in block
    assert fresh.live_comeback_code(WALLET) is None


def test_quiet_first_timer_gets_no_code(monkeypatch, tmp_path):
    client, fresh = _settled_client(monkeypatch, tmp_path)
    _seed(fresh, WALLET, calls=1, age_days=30)
    r = _score_book(client)
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]["returning_payer"]
    assert "comeback_offer" not in block
    assert fresh.live_comeback_code(WALLET) is None


def test_second_purchase_carries_pass_offer_with_real_math(monkeypatch, tmp_path):
    # UPDATED Round 3 items 7+8 (was: second-purchase Fleet Pass
    # offer with pass math): the $5+ pass offer is pulled; the
    # second purchase now carries a sub-$5 mini-bundle offer whose
    # component prices are the routes' real list prices.
    client, fresh = _settled_client(monkeypatch, tmp_path)
    _seed(fresh, WALLET, calls=1, age_days=1)
    r = _score_book(client)
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]["returning_payer"]
    assert "fleet_pass_offer" not in block
    offer = block["mini_bundle_offer"]
    bundle = offer["bundle"]
    assert offer["total_usd"] == bundle["total_usd"] < 5
    for c in bundle["components"]:
        if c["stall"] == "stall-row":
            assert c["price_usd"] == PRICE_UNITS[c["route"]] / 1_000_000
        assert c["deep_link"].startswith("https://")
    assert "comeback_offer" not in block


def test_first_and_third_purchases_get_no_pass_offer(monkeypatch, tmp_path):
    # UPDATED Round 3 items 7+8: no Fleet Pass offer on any
    # purchase; the mini-bundle offer appears on the second only.
    client, fresh = _settled_client(monkeypatch, tmp_path)
    r = _score_book(client)  # first-ever purchase: no returning block at all
    assert r.status_code == 200, r.text
    assert "returning_payer" not in r.json()["verdict_row_loop"]
    r = _score_book(client)  # second: bundle offer present (sanity)
    block = r.json()["verdict_row_loop"]["returning_payer"]
    assert "mini_bundle_offer" in block and "fleet_pass_offer" not in block
    r = _score_book(client)  # third: offer gone
    block = r.json()["verdict_row_loop"]["returning_payer"]
    assert "fleet_pass_offer" not in block and "mini_bundle_offer" not in block


# --- redemption over HTTP (real middleware, code-funded) -------------------

def _ok_handler(request):
    return httpx.Response(200, text="a page", headers={"content-type": "text/plain"})


def _redemption_client(monkeypatch, tmp_path):
    fresh = recheck.WatchStore(str(tmp_path / "w.db"))
    monkeypatch.setattr(main, "_recheck_store", fresh)
    monkeypatch.setattr(recheck, "_BACKOFF_S", (0, 0))
    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(_ok_handler))
    monkeypatch.setattr(main, "_fetch_client", lambda: mock_client)
    return TestClient(main.app, raise_server_exceptions=False), fresh


def test_redemption_runs_recheck_at_comeback_price(monkeypatch, tmp_path):
    client, fresh = _redemption_client(monkeypatch, tmp_path)
    code = fresh.mint_comeback_code(WALLET)["code"]
    r = client.post(
        "/v1/recheck", json={"url": WEB_URL}, headers={"X-Comeback-Code": code}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "BASELINE"
    assert fresh.get_comeback_code(code)["redeemed"] is True
    # Recorded under the bound wallet at the comeback price.
    hist = fresh.payer_history(WALLET)
    assert hist["calls"] == 1 and hist["total_units"] == 2_500
    # Single-use: the same code is now a plain refusal, no delivery.
    r = client.post(
        "/v1/recheck", json={"url": WEB_URL}, headers={"X-Comeback-Code": code}
    )
    assert r.status_code == 409


def test_redemption_unknown_code_refused_no_fallback(monkeypatch, tmp_path):
    client, fresh = _redemption_client(monkeypatch, tmp_path)
    r = client.post(
        "/v1/recheck",
        json={"url": WEB_URL},
        headers={"X-Comeback-Code": "comeback_deadbeef"},
    )
    assert r.status_code == 404
    assert fresh.payer_history(WALLET) is None


def test_code_does_not_bypass_other_routes(monkeypatch, tmp_path):
    client, fresh = _redemption_client(monkeypatch, tmp_path)
    code = fresh.mint_comeback_code(WALLET)["code"]
    r = client.post(
        "/v1/score-book",
        json={"pay_to": WALLET},
        headers={"X-Comeback-Code": code},
    )
    assert r.status_code == 402  # the ordinary paywall, untouched
    assert fresh.get_comeback_code(code)["redeemed"] is False


def test_failed_redemption_restores_code(monkeypatch, tmp_path):
    client, fresh = _redemption_client(monkeypatch, tmp_path)
    code = fresh.mint_comeback_code(WALLET)["code"]

    def boom(request):
        return httpx.Response(503, text="down")

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(boom))
    monkeypatch.setattr(main, "_fetch_client", lambda: mock_client)
    r = client.post(
        "/v1/recheck", json={"url": WEB_URL}, headers={"X-Comeback-Code": code}
    )
    assert r.status_code >= 400
    assert fresh.get_comeback_code(code)["redeemed"] is False


# --- 402 extensions ----------------------------------------------------------

def _challenge(client, path, body=None):
    r = client.post(path, json=body or {})
    assert r.status_code == 402, (path, r.status_code, r.text[:200])
    return r.json()


def test_recheck_challenges_carry_comeback_extension():
    client = TestClient(main.app, raise_server_exceptions=False)
    for path in ("/v1/recheck", "/v1/recheck/plus"):
        ch = _challenge(client, path, {"url": WEB_URL})
        ext = ch["extensions"]["comeback"]["info"]
        assert ext["header"] == "x-comeback-code"
        assert ext["routes"]["/v1/recheck"]["comeback_usd"] == "0.0025"
        assert ext["routes"]["/v1/recheck/plus"]["comeback_usd"] == "0.015"
        assert "second_purchase_offer" in ch["extensions"]["fleet-pass"]["info"]
        # List price in the accepts is unchanged for everyone.
        amounts = {a["amount"] for a in ch["accepts"] if a["network"].startswith("eip155")}
        assert amounts == {str(PRICE_UNITS[path])}


def test_other_routes_have_no_comeback_extension():
    client = TestClient(main.app, raise_server_exceptions=False)
    ch = _challenge(client, "/v1/wallet-ping", {"wallet": WALLET})
    assert "comeback" not in ch["extensions"]
    assert "second_purchase_offer" not in ch["extensions"]["fleet-pass"]["info"]


def test_orchestrate_deep_pass_first_extension():
    # UPDATED Round 3 item 7 (was: pass-first Fleet Pass extension):
    # deep's 402 carries NO fleet-pass pitch at all — it carries
    # the mini-bundle extension instead. The base route keeps the
    # standard fleet-pass line (item 7's stall scope is deep only).
    client = TestClient(main.app, raise_server_exceptions=False)
    ch = _challenge(
        client,
        "/v1/orchestrate/deep",
        {
            "address": WALLET,
            "service_url": "https://example.app/v1/call",
            "listing_url": "https://example.app/.well-known/x402",
        },
    )
    assert "fleet-pass" not in ch["extensions"]
    info = ch["extensions"]["mini-bundle"]["info"]
    assert info["presentation"] == "mini_bundle"
    assert "Fleet Pass" not in info["description"]
    assert "pass_first" not in str(info)
    bundle = info["bundle"]
    assert bundle["id"] == "deep-research-pair"
    assert bundle["total_usd"] == (
        PRICE_UNITS["/v1/orchestrate/deep"] + PRICE_UNITS["/v1/due-diligence-pack"]
    ) / 1_000_000 < 5
    assert info["bundles_landing"].endswith("/fleet-pass")
    ch2 = _challenge(
        client,
        "/v1/orchestrate",
        {
            "address": WALLET,
            "service_url": "https://example.app/v1/call",
            "listing_url": "https://example.app/.well-known/x402",
        },
    )
    assert "presentation" not in ch2["extensions"]["fleet-pass"]["info"]


# --- the landing -------------------------------------------------------------

def test_fleet_pass_landing_json_math():
    # UPDATED Round 3 item 7 (was: Fleet Pass landing tiers/math):
    # /fleet-pass is now the mini-bundles page — no tiers, no $5+
    # offer, bundle totals derived from list prices and under $5.
    client = TestClient(main.app, raise_server_exceptions=False)
    r = client.get("/fleet-pass")
    assert r.status_code == 200, r.text
    doc = r.json()
    assert doc["product"] == "Mini-Bundles"
    assert "tiers" not in doc and "routes" not in doc
    assert doc["bundles"], "at least one mini-bundle"
    for b in doc["bundles"]:
        total = sum(c["price_usd"] for c in b["components"])
        assert b["total_usd"] == round(total, 6) < 5
    deep = next(b for b in doc["bundles"] if b["id"] == "deep-research-pair")
    assert deep["total_usd"] == 0.35


def test_fleet_pass_landing_html_and_not_priced():
    client = TestClient(main.app, raise_server_exceptions=False)
    r = client.get("/fleet-pass", headers={"Accept": "text/html"})
    assert r.status_code == 200
    assert "Mini-Bundles" in r.text and "/v1/orchestrate/deep" in r.text
    # A free landing is not a priced route — the priced counts stay honest.
    assert "/fleet-pass" not in PRICE_UNITS
    assert "/fleet-pass" not in discovery.ROUTES
