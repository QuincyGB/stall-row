"""Next-20 Round 3 items 7 + 8 + 14 (stall half) + 19 (build):
every $5+ Fleet Pass pitch pulled from the surfaces in scope —
the /v1/orchestrate/deep 402 and the second-purchase delivery —
and replaced with sub-$5 mini-bundles; the first-purchase nudge
on /v1/recheck + /v1/tube-search; watch-subscription surfacing on
one-shot watch/recheck deliveries; offer events ledgered in the
store so offers-made is countable.

Pinned here:
  * bundles: every total < $5 (most < $1), component prices equal
    the enforcing constants, cross-stall legs are links to the
    other stall at its listed price (no merged payment);
  * second-purchase deliveries carry mini_bundle_offer and NOT
    fleet_pass_offer, and a mini_bundle offer event is ledgered;
  * first-purchase deliveries on trigger routes carry
    first_purchase_nudge (prices from constants, no discounts or
    codes), record nudge_shown + a first_purchase_nudge event, and
    carry NO returning_payer section; second purchases carry no
    nudge; non-trigger first purchases carry no nudge;
  * one-shot watch/recheck deliveries carry watch_subscription_offer
    ($0.30 / 10 checks from watchsubs constants) and ledger the
    surfacing; other routes' deliveries do not;
  * 402 challenges and error responses never carry verdict_row_loop.
"""

import time
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

import app.main as main
from app.config import PRICE_UNITS
from app.services import bundles, loop_offer, recheck, watchsubs

WALLET = "0x1111111111111111111111111111111111111111"
WEB_URL = "https://93.184.216.34/story"


# --- bundles (service level) ----------------------------------------------

def test_bundles_all_under_5_most_under_1():
    bs = bundles.mini_bundles()
    assert len(bs) >= 3
    under_1 = [b for b in bs if b["total_usd"] < 1]
    assert len(under_1) > len(bs) / 2
    for b in bs:
        assert b["total_usd"] < 5
        assert b["total_usd"] == round(sum(c["price_usd"] for c in b["components"]), 6)
        for c in b["components"]:
            if c["stall"] == "stall-row":
                assert c["price_usd"] == PRICE_UNITS[c["route"]] / 1_000_000
                assert c["deep_link"].startswith(
                    "https://stall-row-production.up.railway.app"
                )


def test_cross_stall_bundle_is_links_not_one_payment():
    pair = next(b for b in bundles.mini_bundles() if b["id"] == "wallet-safety-pair")
    stalls = {c["stall"] for c in pair["components"]}
    assert stalls == {"stall-row", "lock-smith"}
    ls = next(c for c in pair["components"] if c["stall"] == "lock-smith")
    assert ls["route"] == "/v1/approval-check"
    assert ls["price_usd"] == bundles.LOCKSMITH_APPROVAL_CHECK_UNITS / 1_000_000
    assert ls["deep_link"].startswith("https://lock-smith-production.up.railway.app")
    assert "no bundle payment" in pair["terms_note"]


def test_bundle_for_route_picks_containing_bundle():
    assert bundles.bundle_for_route("/v1/tube-search")["id"] == "video-shelf"
    assert bundles.bundle_for_route("/v1/orchestrate/deep")["id"] == "deep-research-pair"
    assert bundles.bundle_for_route("/v1/recheck")["id"] == "change-watcher-starter"


# --- loop block (unit level, synthetic snapshots) ---------------------------

def _snap(calls, **kw):
    snap = {
        "payer_key": WALLET,
        "calls": calls,
        "distinct_days": 1,
        "total_units": 5_000 * calls,
        "first_seen_epoch": 1_760_000_000.0,
        "last_seen_epoch": 1_760_000_100.0,
        "routes": {},
    }
    snap.update(kw)
    return snap


def test_nudge_only_on_first_purchase_trigger_routes():
    first = _snap(1, is_first_purchase=True)
    block = loop_offer.loop_offer(payer=first, route="/v1/recheck")
    nudge = block["first_purchase_nudge"]
    assert nudge["nudge_version"] == 1
    assert nudge["trigger_route"] == "/v1/recheck"
    assert nudge["trigger_price_usd"] == PRICE_UNITS["/v1/recheck"] / 1_000_000
    by_route = {s["route"]: s for s in nudge["suggested_next"]}
    assert by_route["/v1/recheck/pack"]["price_usd"] == (
        recheck.PACK_PRICE_UNITS / 1_000_000
    )
    assert by_route["/v1/index/changes"]["price_usd"] == (
        PRICE_UNITS["/v1/index/changes"] / 1_000_000
    )
    assert "No discount, no code" in nudge["terms_note"]
    assert "returning_payer" not in block  # never both

    tube = loop_offer.loop_offer(payer=first, route="/v1/tube-search")
    routes = [s["route"] for s in tube["first_purchase_nudge"]["suggested_next"]]
    assert routes == ["/v1/video-transcript", "/v1/video-details", "/v1/tube-search/batch"]
    for s in tube["first_purchase_nudge"]["suggested_next"]:
        assert s["price_usd"] == PRICE_UNITS[s["route"]] / 1_000_000

    # Non-trigger route first purchase: no nudge.
    other = loop_offer.loop_offer(payer=first, route="/v1/score-book")
    assert "first_purchase_nudge" not in other
    # Second purchase: returning block, no nudge.
    second = _snap(2, is_second_purchase=True)
    block2 = loop_offer.loop_offer(payer=second, route="/v1/recheck")
    assert "first_purchase_nudge" not in block2
    assert "returning_payer" in block2


def test_second_purchase_bundle_offer_replaces_pass_offer():
    second = _snap(2, is_second_purchase=True)
    block = loop_offer.loop_offer(payer=second, route="/v1/tube-search")
    rp = block["returning_payer"]
    assert "fleet_pass_offer" not in rp
    offer = rp["mini_bundle_offer"]
    assert offer["bundle"]["id"] == "video-shelf"
    assert offer["total_usd"] < 1
    # Third purchase: no second-purchase offer of either kind.
    third = _snap(3)
    rp3 = loop_offer.loop_offer(payer=third, route="/v1/tube-search")["returning_payer"]
    assert "mini_bundle_offer" not in rp3 and "fleet_pass_offer" not in rp3


def test_watch_subscription_offer_on_oneshot_routes_only():
    for route in ("/v1/recheck", "/v1/recheck/plus", "/v1/counterparty-watch"):
        block = loop_offer.loop_offer(route=route)
        offer = block["watch_subscription_offer"]
        assert offer["price_usd"] == watchsubs.SUB_PRICE_UNITS / 1_000_000 == 0.30
        assert offer["checks"] == watchsubs.CHECKS_PER_SUB == 10
        assert offer["per_check_usd"] == watchsubs.CHECK_PRICE_UNITS / 1_000_000
        assert offer["deep_link"].endswith("/v1/watch-subscription")
    assert "watch_subscription_offer" not in loop_offer.loop_offer(route="/v1/score-book")
    assert "watch_subscription_offer" not in loop_offer.loop_offer()


# --- delivery layer (settled passthrough harness) ---------------------------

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
    mock_client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, text="a page", headers={"content-type": "text/plain"}
            )
        )
    )
    monkeypatch.setattr(main, "_fetch_client", lambda: mock_client)
    monkeypatch.setattr(recheck, "_BACKOFF_S", (0, 0))
    return TestClient(main.app, raise_server_exceptions=False), fresh


def test_first_recheck_delivery_nudges_and_ledgers(monkeypatch, tmp_path):
    client, fresh = _settled_client(monkeypatch, tmp_path)
    r = client.post("/v1/recheck", json={"url": WEB_URL})
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]
    assert block["first_purchase_nudge"]["trigger_route"] == "/v1/recheck"
    assert "returning_payer" not in block
    # Watch-subscription surfacing rides the same one-shot delivery.
    assert block["watch_subscription_offer"]["price_usd"] == 0.30
    events = fresh.offer_events(WALLET)
    kinds = {(e["offer_kind"], e["offer_id"]) for e in events}
    assert ("first_purchase_nudge", "nudge:/v1/recheck") in kinds
    assert ("watch_subscription", "watch_subscription") in kinds

    # Second delivery: no nudge; the bundle offer + its event appear.
    r2 = client.post("/v1/recheck", json={"url": WEB_URL})
    assert r2.status_code == 200, r2.text
    block2 = r2.json()["verdict_row_loop"]
    assert "first_purchase_nudge" not in block2
    assert "mini_bundle_offer" in block2["returning_payer"]
    assert "fleet_pass_offer" not in block2["returning_payer"]
    kinds2 = {(e["offer_kind"], e["offer_id"]) for e in fresh.offer_events(WALLET)}
    assert any(k == "mini_bundle" for k, _ in kinds2)
    # nudge_shown exactly once per payer (radar attribution).
    nudges = [e for e in fresh.offer_events(WALLET) if e["offer_kind"] == "first_purchase_nudge"]
    assert len(nudges) == 1


def test_first_scorebook_delivery_no_nudge_no_watch_offer(monkeypatch, tmp_path):
    client, fresh = _settled_client(monkeypatch, tmp_path)
    r = client.post("/v1/score-book", json={"pay_to": WALLET})
    assert r.status_code == 200, r.text
    block = r.json()["verdict_row_loop"]
    assert "first_purchase_nudge" not in block
    assert "watch_subscription_offer" not in block
    assert fresh.offer_events(WALLET) == []


def test_402_and_errors_carry_no_loop_block():
    client = TestClient(main.app, raise_server_exceptions=False)
    r = client.post("/v1/recheck", json={"url": WEB_URL})
    assert r.status_code == 402
    assert "verdict_row_loop" not in r.text
    r = client.post("/v1/recheck", json={"url": "not a url"})
    assert r.status_code in (400, 402, 422)
    assert "verdict_row_loop" not in r.text
