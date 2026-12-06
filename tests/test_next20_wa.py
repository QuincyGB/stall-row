"""Next-20 rebuild W-A routes (stall-row): refresh price (#1),
batch counterparty report (#2), second flagged-list source (#5),
Recheck Plus (#10), Orchestrate Deep (#11), Alert Packs (#15).

Offline: MockTransport plays the chain upstreams (tests.fixtures),
the fleet siblings, and the GoPlus address-security API.
"""

import httpx
import pytest

from app.blockscout import Blockscout
from app.config import load_settings
from app.rpc import Rpc, UpstreamError
from app.services import (
    alertpacks,
    counterparty,
    flaglist,
    indexfeed,
    orchestrate_deep,
    recheck,
    recheck_plus,
    report_purchases,
)
from tests.fixtures import ADDR, OTHER, make_handler

S = load_settings()

GOPLUS_FLAGGED = {
    "code": 1,
    "message": "ok",
    "result": {
        "cybercrime": "0",
        "phishing_activities": "1",
        "stealing_attack": "1",
        "sanctioned": "0",
        "mixer": "0",
        "honeypot_related_address": "0",
        "number_of_malicious_contracts_created": "0",
        "contract_address": "0",
        "data_source": "SlowMist,BlockSec",
    },
}
GOPLUS_CLEAN = {
    "code": 1,
    "message": "ok",
    "result": {
        "cybercrime": "0",
        "phishing_activities": "0",
        "stealing_attack": "0",
        "sanctioned": "0",
        "mixer": "0",
        "honeypot_related_address": "0",
        "number_of_malicious_contracts_created": "0",
        "contract_address": "0",
        "data_source": "",
    },
}


def _client(goplus="clean", fail_hosts=()):
    fixtures_handler = make_handler()
    siblings = {
        "token-verdict-production.up.railway.app": {"verdict": "SOLID", "score": 9.0},
        "route-verdict-production.up.railway.app": {"verdict": "as_advertised"},
        "lock-smith-production.up.railway.app": {"verdict": "SECURE"},
        "list-smith-production.up.railway.app": {"grade": "A"},
    }

    def handler(request):
        host = request.url.host
        if host == "api.gopluslabs.io":
            if goplus == "down":
                return httpx.Response(503, text="down")
            body = GOPLUS_FLAGGED if goplus == "flagged" else GOPLUS_CLEAN
            return httpx.Response(200, json=body)
        if host in siblings:
            if host in fail_hosts:
                return httpx.Response(502, text="sibling down")
            return httpx.Response(200, json=siblings[host])
        return fixtures_handler(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _parts(client, tmp_path):
    rpc = Rpc(client, S.rpc_url)
    scout = Blockscout(client, S.blockscout_base_url)
    store = indexfeed.IndexStore(str(tmp_path / "idx.db"))
    return rpc, scout, store


@pytest.fixture(autouse=True)
def _clear_goplus_cache():
    flaglist._cache.clear()
    yield
    flaglist._cache.clear()


# --- #5: GoPlus second source ------------------------------------------


def test_goplus_parse_flagged_and_clean():
    flagged = flaglist.parse_goplus(ADDR, GOPLUS_FLAGGED)
    assert flagged["status"] == "flagged"
    assert flagged["matched"] is True
    assert "phishing_activities" in flagged["flags"]
    assert flagged["data_source"] == "SlowMist,BlockSec"
    clean = flaglist.parse_goplus(ADDR, GOPLUS_CLEAN)
    assert clean["status"] == "no_match"
    assert clean["matched"] is False
    bad = flaglist.parse_goplus(ADDR, {"code": 5006, "result": None})
    assert bad["status"] == "unavailable"
    assert bad["matched"] is None


@pytest.mark.asyncio
async def test_goplus_unavailable_on_http_failure():
    client = _client(goplus="down")
    async with client:
        out = await flaglist.address_check(client, ADDR)
    assert out["status"] == "unavailable"
    assert out["matched"] is None


@pytest.mark.asyncio
async def test_report_cites_both_sources(tmp_path):
    client = _client(goplus="flagged")
    rpc, scout, store = _parts(client, tmp_path)
    async with client:
        out = await counterparty.run_counterparty(
            client, rpc, scout, store, pay_to=ADDR, secret="test-secret"
        )
    sanctions = out["legs"]["sanctions"]["result"]
    assert [s["source"] for s in sanctions["sources"]] == [
        "ofac_sdn",
        "goplus_address_security",
    ]
    # OFAC says no_match; GoPlus flags it — both cited, flagged_by names GoPlus.
    assert sanctions["status"] == "no_match"
    assert sanctions["second_source"]["status"] == "flagged"
    assert sanctions["flagged"] is True
    assert sanctions["flagged_by"] == ["goplus_address_security"]


@pytest.mark.asyncio
async def test_report_second_source_unavailable_is_not_clean(tmp_path):
    client = _client(goplus="down")
    rpc, scout, store = _parts(client, tmp_path)
    async with client:
        out = await counterparty.run_counterparty(
            client, rpc, scout, store, pay_to=ADDR, secret="test-secret"
        )
    sanctions = out["legs"]["sanctions"]["result"]
    assert sanctions["second_source"]["status"] == "unavailable"
    assert sanctions["flagged"] is False  # OFAC clean; GoPlus unknown, not a flag
    assert out["legs"]["sanctions"]["status"] == "ok"  # OFAC still answered


# --- #1: refresh eligibility --------------------------------------------

PAYER = "0xaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


def test_refresh_eligibility_window(tmp_path):
    store = report_purchases.ReportPurchaseStore(str(tmp_path / "w.db"))
    now = 1_700_000_000.0
    assert store.eligibility(PAYER, ADDR, now_epoch=now)["eligible"] is False
    store.record(PAYER, ADDR, "/v1/counterparty-report", now_epoch=now)
    e = store.eligibility(PAYER, ADDR, now_epoch=now + 6 * 86_400)
    assert e["eligible"] is True
    assert e["last_purchase"]["route"] == "/v1/counterparty-report"
    e = store.eligibility(PAYER, ADDR, now_epoch=now + 8 * 86_400)
    assert e["eligible"] is False
    assert e["reason"] == "prior_purchase_outside_window"
    # A different wallet or a different payer is not eligible.
    assert store.eligibility(PAYER, OTHER, now_epoch=now)["eligible"] is False
    assert store.eligibility(OTHER, ADDR, now_epoch=now)["eligible"] is False
    # A refresh purchase slides the window.
    store.record(PAYER, ADDR, "/v1/counterparty-report/refresh", now_epoch=now + 6 * 86_400)
    assert store.eligibility(PAYER, ADDR, now_epoch=now + 12 * 86_400)["eligible"] is True


# --- #11: Orchestrate Deep ----------------------------------------------


@pytest.mark.asyncio
async def test_orchestrate_deep_combines_and_verdicts(tmp_path):
    client = _client()
    rpc, scout, store = _parts(client, tmp_path)
    async with client:
        out = await orchestrate_deep.run_orchestrate_deep(
            client, rpc, scout, store,
            address=OTHER,
            service_url="https://a.example.com/v1/verdict",
            listing_url="https://a.example.com/.well-known/x402",
            pay_to=ADDR,
            secret="test-secret",
        )
    assert out["tier"] == "deep"
    assert "counterparty" in out["legs_ok"]
    assert out["overall_verdict"] in ("PROCEED", "CAUTION")
    assert out["counterparty_wallet"] == ADDR


@pytest.mark.asyncio
async def test_orchestrate_deep_flagged_counterparty_is_avoid(tmp_path):
    client = _client(goplus="flagged")
    rpc, scout, store = _parts(client, tmp_path)
    async with client:
        out = await orchestrate_deep.run_orchestrate_deep(
            client, rpc, scout, store,
            address=OTHER,
            service_url="https://a.example.com/v1/verdict",
            listing_url="https://a.example.com/.well-known/x402",
            pay_to=ADDR,
            secret="test-secret",
        )
    assert out["overall_verdict"] == "AVOID"
    assert any("goplus" in r for r in out["verdict_reasons"])


def test_compose_verdict_rules():
    legs = {
        "counterparty": {"status": "ok", "result": {"legs": {"sanctions": {"result": {"flagged": False}}}}},
        "token_verdict": {"status": "ok", "result": {"verdict": "SOLID"}},
        "route_verdict": {"status": "ok", "result": {"verdict": "as_advertised"}},
        "locksmith": {"status": "ok", "result": {"verdict": "SECURE"}},
        "listsmith": {"status": "ok", "result": {"grade": "A"}},
    }
    verdict, _ = orchestrate_deep.compose_verdict(legs)
    assert verdict == "PROCEED"
    legs["listsmith"] = {"status": "failed", "error": "down"}
    verdict, reasons = orchestrate_deep.compose_verdict(legs)
    assert verdict == "CAUTION"
    legs["counterparty"]["result"]["legs"]["sanctions"]["result"] = {
        "flagged": True, "flagged_by": ["ofac_sdn"]
    }
    verdict, _ = orchestrate_deep.compose_verdict(legs)
    assert verdict == "AVOID"


# --- #10: Recheck Plus ----------------------------------------------------

X402_URL = "https://93.184.216.34/v1/verdict"
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"


def _challenge(amount="20000", pay_to=ADDR):
    return {
        "x402Version": 2,
        "error": "Payment required",
        "resource": {"url": X402_URL, "description": "A target.", "mimeType": "application/json"},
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


@pytest.mark.asyncio
async def test_recheck_plus_traces_funding(tmp_path, monkeypatch):
    monkeypatch.setattr(recheck, "_BACKOFF_S", (0, 0))
    fixtures_handler = make_handler()

    def handler(request):
        if str(request.url) == X402_URL:
            return httpx.Response(402, json=_challenge())
        if request.url.host == "api.gopluslabs.io":
            return httpx.Response(200, json=GOPLUS_CLEAN)
        return fixtures_handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rpc, scout, store = _parts(client, tmp_path)
    watch_store = recheck.WatchStore(str(tmp_path / "w.db"))
    async with client:
        out = await recheck_plus.run_recheck_plus(
            client, rpc, scout, watch_store, store, X402_URL
        )
    assert out["status"] == "BASELINE"
    assert out["tier"] == "plus"
    trace = out["plus"]["funding_trace"]
    assert trace["status"] == "ok"
    assert trace["wallet"] == ADDR
    # The fixture transfer sample has OTHER funding ADDR once.
    assert trace["funding_source_count_in_sample"] == 1
    assert trace["first_funders"][0]["address"] == OTHER.lower()


# --- #15: Alert packs -----------------------------------------------------

WEBHOOK = "https://93.184.216.35/hook"
RES = "https://a.example.com/v1/verdict"


def _row(resource, pay_to, amount="20000"):
    return {
        "resource": resource,
        "serviceName": "svc",
        "description": "d",
        "amount": amount,
        "asset": USDC,
        "network": "eip155:8453",
        "payTo": pay_to,
        "lastUpdated": None,
        "calls30d": 10,
        "payers30d": 2,
    }


@pytest.fixture()
def pack_stores(tmp_path):
    db = str(tmp_path / "w.db")
    return recheck.WatchStore(db), indexfeed.IndexStore(db)


def test_alert_pack_mint_idempotent(pack_stores):
    store, _ = pack_stores
    pack, created = store.mint_alert_pack(
        "pay-1", "wallet", ADDR.lower(), None, None,
        alertpacks.ALERTS_PER_PACK, alertpacks.PACK_TTL_DAYS,
    )
    assert created is True
    assert pack["alerts_remaining"] == 10
    again, created2 = store.mint_alert_pack(
        "pay-1", "wallet", ADDR.lower(), None, None,
        alertpacks.ALERTS_PER_PACK, alertpacks.PACK_TTL_DAYS,
    )
    assert created2 is False
    assert again["pack_id"] == pack["pack_id"]


@pytest.mark.asyncio
async def test_alert_pack_baseline_then_alerts(pack_stores):
    store, index_store = pack_stores
    pack, _ = store.mint_alert_pack(
        "pay-2", "wallet", ADDR.lower(), WEBHOOK, None,
        alertpacks.ALERTS_PER_PACK, alertpacks.PACK_TTL_DAYS,
    )
    deliveries = []

    def handler(request):
        if str(request.url) == WEBHOOK:
            deliveries.append(request)
            return httpx.Response(200, text="ok")
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    index_store.save_snapshot([_row(RES, ADDR)], epoch=1_000_000)
    index_store.save_snapshot([_row(RES, ADDR)], epoch=1_100_000)
    async with client:
        out = await alertpacks.evaluate(client, store, index_store, pack)
        assert out["status"] == "baseline"
        assert out["alerts"] == 0
        assert deliveries == []

        # A price change on the watched wallet's resource: one alert.
        index_store.save_snapshot([_row(RES, ADDR, amount="25000")], epoch=1_200_000)
        pack = store.get_alert_pack(pack["pack_id"])
        out = await alertpacks.evaluate(client, store, index_store, pack)
    assert out["status"] == "alerts_generated"
    assert out["alerts"] == 1
    assert out["webhook_delivered"] is True
    assert len(deliveries) == 1
    after = store.get_alert_pack(pack["pack_id"])
    assert after["alerts_remaining"] == 9
    alerts = store.alert_pack_alerts(pack["pack_id"])
    assert len(alerts) == 1
    assert alerts[0]["webhook_delivered"] is True


@pytest.mark.asyncio
async def test_alert_pack_validate_buy_refusals():
    with pytest.raises(alertpacks.AlertPackError):
        await alertpacks.validate_buy("bogus", ADDR, None, None)
    with pytest.raises(alertpacks.AlertPackError):
        await alertpacks.validate_buy("wallet", "not-an-address", None, None)
    with pytest.raises(alertpacks.AlertPackError):
        await alertpacks.validate_buy("wallet", ADDR, "https://10.0.0.5/hook", None)
    kind, target, webhook, email = await alertpacks.validate_buy(
        "wallet", ADDR, None, None
    )
    assert kind == "wallet" and target == ADDR.lower()
