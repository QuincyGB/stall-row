"""Watch Pack (2026-12-25): one $0.10 call running the fleet's
watch engines — LockSmith approval-watch + Token Verdict
verdict-watch through the fleet-internal paths, StallRow
counterparty-watch + recheck in-process. Partial semantics mirror
Orchestrate: supplied legs run, missing-input legs are "skipped",
failed legs are "failed" with the reason, and only a total failure
raises (so the paid call 502s unsettled)."""

import httpx
import pytest

from app.rpc import UpstreamError
from app.services import watchpack

WALLET = "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"
TOKEN = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
URL = "https://token-verdict.verdictrow.com/v1/verdict"

OK_BODIES = {
    "/v1/internal/approval-watch": {"status": "baseline_established"},
    "/v1/internal/verdict-watch": {"status": "baseline_established"},
}


def _client(fail_paths=(), seen=None):
    def handler(request):
        if seen is not None:
            seen.append(
                (request.url.path, request.headers.get("x-fleet-internal-secret"))
            )
        if request.url.path in fail_paths:
            return httpx.Response(502, text="sibling down")
        return httpx.Response(200, json=OK_BODIES[request.url.path])

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.fixture
def local_legs(monkeypatch):
    """Replace the two in-process legs with fakes and record calls."""
    calls = []

    async def fake_watch(client, rpc, scout, index_store, watch_store, address):
        calls.append(("counterparty", address))
        return {"address": address, "status": "baseline_established"}

    async def fake_recheck(client, store, url, watch_id=None, index_store=None):
        calls.append(("recheck", url))
        return {"url": url, "status": "baseline_established"}

    monkeypatch.setattr(watchpack.counterparty_watch_svc, "run_watch", fake_watch)
    monkeypatch.setattr(watchpack.recheck_svc, "recheck", fake_recheck)
    return calls


def _kwargs(**overrides):
    kw = dict(
        rpc=None,
        scout=None,
        index_store=None,
        watch_store=None,
        recheck_store=None,
        secret="test-secret",
    )
    kw.update(overrides)
    return kw


@pytest.mark.asyncio
async def test_all_legs_run_and_secret_rides(local_legs):
    seen = []
    out = await watchpack.run_watch_pack(
        _client(seen=seen),
        wallet_address=WALLET,
        token_address=TOKEN,
        recheck_url=URL,
        **_kwargs(),
    )
    assert out["legs_ok"] == 4
    assert out["legs_failed"] == 0
    assert out["legs_skipped"] == 0
    assert out["price_units"] == 100_000
    assert sorted(local_legs) == [("counterparty", WALLET), ("recheck", URL)]
    assert seen == [
        ("/v1/internal/approval-watch", "test-secret"),
        ("/v1/internal/verdict-watch", "test-secret"),
    ]


@pytest.mark.asyncio
async def test_missing_inputs_are_skipped_not_dropped(local_legs):
    out = await watchpack.run_watch_pack(
        _client(), wallet_address=WALLET, **_kwargs()
    )
    assert out["legs"]["approval_watch"]["status"] == "ok"
    assert out["legs"]["counterparty_watch"]["status"] == "ok"
    assert out["legs"]["verdict_watch"]["status"] == "skipped"
    assert out["legs"]["recheck"]["status"] == "skipped"
    assert out["legs_ok"] == 2
    assert out["legs_skipped"] == 2


@pytest.mark.asyncio
async def test_failed_leg_is_marked_and_others_deliver(local_legs):
    out = await watchpack.run_watch_pack(
        _client(fail_paths={"/v1/internal/approval-watch"}),
        wallet_address=WALLET,
        token_address=TOKEN,
        **_kwargs(),
    )
    assert out["legs"]["approval_watch"]["status"] == "failed"
    assert "502" in out["legs"]["approval_watch"]["error"]
    # verdict + counterparty deliver; recheck was not supplied.
    assert out["legs_ok"] == 2
    assert out["legs_failed"] == 1
    assert out["legs_skipped"] == 1


@pytest.mark.asyncio
async def test_total_failure_raises_upstream(local_legs):
    # Only the verdict leg is supplied (token, no wallet/URL) and its
    # engine is down: every supplied leg failed -> total failure.
    with pytest.raises(UpstreamError):
        await watchpack.run_watch_pack(
            _client(fail_paths=set(OK_BODIES)),
            token_address=TOKEN,
            **_kwargs(),
        )


@pytest.mark.asyncio
async def test_no_inputs_is_a_validation_error(local_legs):
    with pytest.raises(ValueError):
        await watchpack.run_watch_pack(_client(), **_kwargs())


@pytest.mark.asyncio
async def test_bad_address_is_a_validation_error(local_legs):
    with pytest.raises(ValueError):
        await watchpack.run_watch_pack(
            _client(), wallet_address="not-an-address", **_kwargs()
        )


@pytest.mark.asyncio
async def test_contract_address_falls_back_as_verdict_target(local_legs):
    seen = []
    out = await watchpack.run_watch_pack(
        _client(seen=seen), contract_address=TOKEN, **_kwargs()
    )
    assert out["legs"]["verdict_watch"]["status"] == "ok"
    assert ("/v1/internal/verdict-watch", "test-secret") in seen


@pytest.mark.asyncio
async def test_missing_secret_fails_sibling_legs_only(local_legs):
    out = await watchpack.run_watch_pack(
        _client(),
        wallet_address=WALLET,
        recheck_url=URL,
        **_kwargs(secret=""),
    )
    assert out["legs"]["approval_watch"]["status"] == "failed"
    assert "secret" in out["legs"]["approval_watch"]["error"]
    # The in-process legs do not need the secret and still deliver.
    assert out["legs"]["counterparty_watch"]["status"] == "ok"
    assert out["legs"]["recheck"]["status"] == "ok"
