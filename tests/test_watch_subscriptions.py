"""Watch Subscriptions (Next-20 Round 2 item 16): the subscription
form of the fleet's watch one-shots on StallRow.

Offline: MockTransport plays the sibling stalls' fleet-internal
watch engines (scripted baseline / no-change / changed / failure
responses) and the buyer webhook. The full lifecycle is covered:
subscribe (mint) -> baseline (free, no delivery) -> no-change run
(credit consumed, no delivery) -> changed run (delta delivered via
webhook AND readable via the poll read) -> engine failure (marked
failed, no credit, no fabricated delta) -> exhaustion, expiry and
cancel.
"""

import time

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.services import recheck, watchsubs

ADDR = "0x940181a94A35A4569E4529A3CDfB74e38FD98631"
WEBHOOK = "https://93.184.216.35/hook"
SECRET = "test-secret"

BASELINE = {"status": "baseline_established", "baseline_at": "2026-12-06T00:00:00Z", "delta": None}
NO_CHANGE = {
    "status": "delta",
    "baseline_at": "2026-12-06T00:00:00Z",
    "delta": {"changed": False, "changes": []},
}
CHANGED = {
    "status": "delta",
    "baseline_at": "2026-12-06T00:00:00Z",
    "delta": {"changed": True, "changes": [{"field": "owner", "previous": "0x1", "current": "0x2"}], "owner_changed": True},
}


@pytest.fixture()
def store(tmp_path):
    return recheck.WatchStore(str(tmp_path / "w.db"))


def _mint(store, kind="contract", webhook=WEBHOOK, key="pay-1", **kw):
    sub, created = store.mint_watch_sub(
        key, kind, ADDR.lower(), kw.get("chain"), webhook, None,
        watchsubs.CHECKS_PER_SUB, kw.get("interval", 24),
        watchsubs.SUB_TTL_DAYS,
    )
    assert created is True
    return sub


def _engine_client(script, deliveries=None, seen=None):
    """script: list of engine outcomes — a dict is returned as the
    engine's 200 body; an int is returned as that HTTP status;
    'raise' raises a transport error. Outcomes are consumed in
    order; the last one repeats."""
    state = {"i": 0}

    def handler(request):
        host = request.url.host
        if str(request.url) == WEBHOOK:
            if deliveries is not None:
                deliveries.append(request)
            return httpx.Response(200, text="ok")
        if host in (
            "lock-smith-production.up.railway.app",
            "token-verdict-production.up.railway.app",
        ):
            if seen is not None:
                seen.append(request)
            outcome = script[min(state["i"], len(script) - 1)]
            state["i"] += 1
            if outcome == "raise":
                raise httpx.ConnectError("engine down", request=request)
            if isinstance(outcome, int):
                return httpx.Response(outcome, text="engine error")
            return httpx.Response(200, json=outcome)
        return httpx.Response(404)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


# --- pricing + validation -----------------------------------------------


def test_pricing_is_ten_checks_at_one_shot_list_price():
    assert watchsubs.CHECKS_PER_SUB == 10
    assert watchsubs.SUB_PRICE_UNITS == 300_000
    assert watchsubs.CHECK_PRICE_UNITS == 30_000
    assert watchsubs.SUB_PRICE_UNITS == watchsubs.CHECKS_PER_SUB * watchsubs.CHECK_PRICE_UNITS


@pytest.mark.asyncio
async def test_validate_buy_normalizes_and_refuses():
    kind, target, chain, interval, webhook, email = await watchsubs.validate_buy(
        "verdict", ADDR, None, None, None, None
    )
    assert (kind, target, chain, interval) == ("verdict", ADDR.lower(), "base", 24)
    assert webhook is None and email is None
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("bogus", ADDR, None, None, None, None)
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("contract", "not-an-address", None, None, None, None)
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("verdict", ADDR, "doge", None, None, None)
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("contract", ADDR, None, 0, None, None)
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("contract", ADDR, None, 169, None, None)
    with pytest.raises(watchsubs.WatchSubError):
        await watchsubs.validate_buy("contract", ADDR, None, None, "https://10.0.0.5/hook", None)
    # chain is verdict-only: a contract buy's chain comes back None.
    _, _, chain2, _, _, _ = await watchsubs.validate_buy(
        "contract", ADDR, "solana", None, None, None
    )
    assert chain2 is None


def test_mint_idempotent_on_payment_key(store):
    sub = _mint(store)
    assert sub["checks_remaining"] == 10
    assert sub["checks_used"] == 0
    again, created = store.mint_watch_sub(
        "pay-1", "contract", ADDR.lower(), None, WEBHOOK, None,
        watchsubs.CHECKS_PER_SUB, 24, watchsubs.SUB_TTL_DAYS,
    )
    assert created is False
    assert again["sub_id"] == sub["sub_id"]


def test_engine_request_shapes(store):
    contract = _mint(store, key="pay-c")
    url, body = watchsubs.engine_request(contract)
    assert url.endswith("/v1/internal/contract-watch")
    assert "lock-smith" in url
    assert body == {"contract_address": ADDR.lower()}

    approval = _mint(store, kind="approval", key="pay-a")
    url, body = watchsubs.engine_request(approval)
    assert url.endswith("/v1/internal/approval-watch")
    assert body == {"wallet_address": ADDR.lower()}

    verdict = _mint(store, kind="verdict", key="pay-v", chain="solana")
    url, body = watchsubs.engine_request(verdict)
    assert url.endswith("/v1/internal/verdict-watch")
    assert "token-verdict" in url
    assert body == {"address": ADDR.lower(), "chain": "solana"}


# --- the lifecycle -------------------------------------------------------


@pytest.mark.asyncio
async def test_baseline_then_no_change_then_changed(store):
    sub = _mint(store)
    deliveries, seen = [], []
    client = _engine_client([BASELINE, NO_CHANGE, CHANGED], deliveries, seen)
    async with client:
        out = await watchsubs.evaluate(client, store, sub, secret=SECRET)
        assert out["status"] == "baseline"
        assert deliveries == []
        after = store.get_watch_sub(sub["sub_id"])
        assert after["checks_remaining"] == 10  # baseline is free
        assert after["last_status"] == "baseline"
        assert seen[0].headers.get("x-fleet-internal-secret") == SECRET

        out = await watchsubs.evaluate(client, store, after, secret=SECRET)
        assert out["status"] == "no_change"
        assert out["delivered"] is False
        assert deliveries == []  # no-change = no delivery
        after = store.get_watch_sub(sub["sub_id"])
        assert after["checks_remaining"] == 9

        out = await watchsubs.evaluate(client, store, after, secret=SECRET)
        assert out["status"] == "changed"
        assert out["webhook_delivered"] is True
        assert len(deliveries) == 1
        after = store.get_watch_sub(sub["sub_id"])
        assert after["checks_remaining"] == 8

    # Poll read: the changed delta is recorded; the no-change run
    # left a run row with NO delta and no delivery.
    runs = store.watch_sub_deliveries(sub["sub_id"])
    assert [r["status"] for r in runs] == ["baseline", "no_change", "changed"]
    assert runs[1]["delta"] is None
    assert runs[2]["delta"]["owner_changed"] is True
    assert runs[2]["webhook_delivered"] is True


@pytest.mark.asyncio
async def test_changed_without_webhook_is_poll_only(store):
    sub = _mint(store, webhook=None)
    client = _engine_client([BASELINE, CHANGED])
    async with client:
        await watchsubs.evaluate(client, store, sub, secret=SECRET)
        out = await watchsubs.evaluate(
            client, store, store.get_watch_sub(sub["sub_id"]), secret=SECRET
        )
    assert out["status"] == "changed"
    assert out["webhook_delivered"] is False
    runs = store.watch_sub_deliveries(sub["sub_id"])
    assert runs[-1]["delta"]["changed"] is True
    assert runs[-1]["webhook_delivered"] is False


@pytest.mark.asyncio
async def test_engine_failure_marks_failed_and_consumes_nothing(store):
    sub = _mint(store)
    client = _engine_client([BASELINE, 502, "raise", CHANGED])
    async with client:
        await watchsubs.evaluate(client, store, sub, secret=SECRET)
        out = await watchsubs.evaluate(
            client, store, store.get_watch_sub(sub["sub_id"]), secret=SECRET
        )
        assert out["status"] == "engine_failed"
        assert "502" in out["error"]
        after = store.get_watch_sub(sub["sub_id"])
        assert after["checks_remaining"] == 10  # failure consumes nothing
        out = await watchsubs.evaluate(client, store, after, secret=SECRET)
        assert out["status"] == "engine_failed"
        # ...and the subscription still works afterwards.
        out = await watchsubs.evaluate(
            client, store, store.get_watch_sub(sub["sub_id"]), secret=SECRET
        )
        assert out["status"] == "changed"
    runs = store.watch_sub_deliveries(sub["sub_id"])
    failed = [r for r in runs if r["status"] == "engine_failed"]
    assert len(failed) == 2
    assert all(r["delta"] is None for r in failed)  # never a fabricated delta
    assert all(r["error"] for r in failed)


@pytest.mark.asyncio
async def test_exhaustion_stops_checks(store):
    sub = _mint(store)
    # Burn the pack down to one credit directly in the store.
    view = store.record_watch_sub_run(
        sub["sub_id"], "baseline", None, False, False
    )
    for _ in range(9):
        view = store.record_watch_sub_run(
            sub["sub_id"], "no_change", None, False, True
        )
    assert view["checks_remaining"] == 1
    assert view["next_due_at"] is not None
    view = store.record_watch_sub_run(
        sub["sub_id"], "no_change", None, False, True
    )
    assert view["checks_remaining"] == 0
    assert view["next_due_at"] is None  # exhausted: nothing scheduled
    assert store.due_watch_subs(now_epoch=time.time() + 10 * 86_400) == []
    client = _engine_client([CHANGED])
    async with client:
        out = await watchsubs.evaluate(client, store, view, secret=SECRET)
    assert out["status"] == "exhausted"


@pytest.mark.asyncio
async def test_cancel_is_terminal(store):
    sub = _mint(store)
    cancelled = store.cancel_watch_sub(sub["sub_id"])
    assert cancelled["active"] is False
    assert cancelled["cancelled"] is True
    assert cancelled["next_due_at"] is None
    assert store.due_watch_subs(now_epoch=time.time() + 10 * 86_400) == []
    client = _engine_client([BASELINE])
    async with client:
        out = await watchsubs.evaluate(client, store, cancelled, secret=SECRET)
    assert out["status"] == "inactive"
    assert store.watch_sub_deliveries(sub["sub_id"]) == []


def test_expiry_keeps_sub_undue(store):
    now = time.time()
    sub, _ = store.mint_watch_sub(
        "pay-old", "contract", ADDR.lower(), None, None, None,
        watchsubs.CHECKS_PER_SUB, 1, 0, now_epoch=now - 10,
    )
    view = store.get_watch_sub(sub["sub_id"])
    assert view["expired"] is True
    assert store.due_watch_subs(now_epoch=now + 3600) == []


def test_due_watch_subs_respects_interval(store):
    now = time.time()
    sub, _ = store.mint_watch_sub(
        "pay-due", "contract", ADDR.lower(), None, None, None,
        watchsubs.CHECKS_PER_SUB, 24, watchsubs.SUB_TTL_DAYS,
        now_epoch=now,
    )
    assert [s["sub_id"] for s in store.due_watch_subs(now_epoch=now)] == [sub["sub_id"]]
    store.record_watch_sub_run(
        sub["sub_id"], "baseline", None, False, False, now_epoch=now
    )
    # Next run is one 24h interval out: not due an hour later, due at +24h.
    assert store.due_watch_subs(now_epoch=now + 3600) == []
    due = store.due_watch_subs(now_epoch=now + 24 * 3600 + 1)
    assert [s["sub_id"] for s in due] == [sub["sub_id"]]


# --- HTTP surface ----------------------------------------------------------


@pytest.fixture()
def client():
    return TestClient(main.app, raise_server_exceptions=False)


def test_buy_route_402_shape(client):
    r = client.post(
        "/v1/watch-subscription",
        json={"watch_kind": "contract", "target": ADDR},
    )
    assert r.status_code == 402
    body = r.json()
    accepts = body["accepts"]
    amounts = {a["amount"] for a in accepts}
    assert "300000" in amounts
    assert all(a["payTo"] == main.settings.pay_to for a in accepts)
    # Prepaid convention: the challenge carries NO fleet-pass line.
    assert "fleet-pass" not in (body.get("extensions") or {})


def test_free_routes_404_on_unknown_sub(client):
    for path in (
        "/v1/watch-subscription/status",
        "/v1/watch-subscription/run",
        "/v1/watch-subscription/cancel",
    ):
        r = client.post(path, json={"sub_id": "watchsub_nope"})
        assert r.status_code == 404, path
