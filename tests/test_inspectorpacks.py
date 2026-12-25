"""Inspector packs (2026-12-25): the $0.99 Inspector Daily Pack
(fleet-check + grade + verdict + snapshot + allowance +
receipt-verify) and the $0.25 Morning Digest (verdict + snapshot +
allowance + grade-wallet). Partial semantics mirror Watch Pack:
supplied legs run, missing-input legs are "skipped", failed legs are
"failed" with the reason, and only a total failure raises (so the
paid call 502s unsettled). Every delivery carries a delivery
receipt — unsigned until a signing key is configured."""

import httpx
import pytest

from app.rpc import UpstreamError
from app.services import inspectorpacks

WALLET = "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"
TOKEN = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
ENDPOINT = "https://token-verdict.verdictrow.com/v1/verdict"
TX = "0x" + "ab" * 32
PAY_TO = WALLET

OK_BODIES = {
    "/v1/internal/verdict": {"verdict": "ok", "score": 12},
    "/v1/internal/grade": {"grade": "A"},
    "/v1/internal/grade-wallet": {"grade": "B", "score": 71},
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
    """Replace the in-process legs with fakes and record calls."""
    calls = []

    async def fake_snapshot(client, rpc, scout, address):
        calls.append(("snapshot", address))
        return {"address": address, "eth_balance": "0.1"}

    async def fake_allowance(client, rpc, scout, address):
        calls.append(("allowance", address))
        return {"address": address, "active_approvals": []}

    async def fake_verify(client, rpc, *, tx_hash, fleet_pay_to):
        calls.append(("receipt", tx_hash))
        return {"tx_hash": tx_hash, "settled": True}

    async def fake_validate(resources, origins, webhook_url=None):
        return {"resources": list(resources or []), "origins": []}

    async def fake_sweep(client, definition):
        calls.append(("fleet_check", definition["resources"][0]))
        return {"status": "sweep_complete", "resources": definition["resources"]}

    monkeypatch.setattr(inspectorpacks.reads_svc, "wallet_snapshot", fake_snapshot)
    monkeypatch.setattr(inspectorpacks.reads_svc, "allowance_audit", fake_allowance)
    monkeypatch.setattr(inspectorpacks.receipts_svc, "verify_receipt", fake_verify)
    monkeypatch.setattr(
        inspectorpacks.fleetcheck_svc, "validate_definition", fake_validate
    )
    monkeypatch.setattr(inspectorpacks.fleetcheck_svc, "sweep", fake_sweep)
    return calls


def _kwargs(**overrides):
    kw = dict(rpc=None, scout=None, pay_to=PAY_TO, secret="test-secret")
    kw.update(overrides)
    return kw


@pytest.mark.asyncio
async def test_daily_pack_all_legs(local_legs):
    seen = []
    out = await inspectorpacks.run_daily_pack(
        _client(seen=seen),
        endpoint_url=ENDPOINT,
        wallet_address=WALLET,
        token_address=TOKEN,
        tx_hash=TX,
        **_kwargs(),
    )
    assert out["legs_ok"] == 6
    assert out["legs_failed"] == 0
    assert out["legs_skipped"] == 0
    assert out["price_units"] == 990_000
    assert out["delivery_receipt"]["route"] == "/v1/inspector-daily-pack"
    assert (
        out["delivery_receipt"]["signature_status"]
        == "unsigned_no_key_configured"
    )
    assert sorted(local_legs) == [
        ("allowance", WALLET),
        ("fleet_check", ENDPOINT),
        ("receipt", TX),
        ("snapshot", WALLET),
    ]
    assert sorted(seen) == [
        ("/v1/internal/grade", "test-secret"),
        ("/v1/internal/verdict", "test-secret"),
    ]


@pytest.mark.asyncio
async def test_daily_pack_skips_unsupplied(local_legs):
    out = await inspectorpacks.run_daily_pack(
        _client(), wallet_address=WALLET, **_kwargs()
    )
    # verdict runs on the wallet, snapshot + allowance run; the
    # endpoint and tx legs skip.
    assert out["legs"]["fleet_check"]["status"] == "skipped"
    assert out["legs"]["grade"]["status"] == "skipped"
    assert out["legs"]["receipt_verify"]["status"] == "skipped"
    assert out["legs_ok"] == 3
    assert out["legs_skipped"] == 3


@pytest.mark.asyncio
async def test_daily_pack_partial_failure_still_delivers(local_legs):
    out = await inspectorpacks.run_daily_pack(
        _client(fail_paths=("/v1/internal/grade",)),
        endpoint_url=ENDPOINT,
        wallet_address=WALLET,
        **_kwargs(),
    )
    assert out["legs"]["grade"]["status"] == "failed"
    assert out["legs_ok"] >= 3


@pytest.mark.asyncio
async def test_daily_pack_total_failure_raises(local_legs, monkeypatch):
    async def boom(*a, **kw):
        raise RuntimeError("local engine down")

    monkeypatch.setattr(inspectorpacks.reads_svc, "wallet_snapshot", boom)
    monkeypatch.setattr(inspectorpacks.reads_svc, "allowance_audit", boom)
    with pytest.raises(UpstreamError):
        await inspectorpacks.run_daily_pack(
            _client(fail_paths=("/v1/internal/verdict",)),
            wallet_address=WALLET,
            **_kwargs(),
        )


@pytest.mark.asyncio
async def test_daily_pack_empty_input_refused(local_legs):
    with pytest.raises(ValueError):
        await inspectorpacks.run_daily_pack(_client(), **_kwargs())
    with pytest.raises(ValueError):
        await inspectorpacks.run_daily_pack(
            _client(), wallet_address="not-an-address", **_kwargs()
        )
    with pytest.raises(ValueError):
        await inspectorpacks.run_daily_pack(
            _client(), tx_hash="0xzz", **_kwargs()
        )


@pytest.mark.asyncio
async def test_digest_all_legs(local_legs):
    seen = []
    out = await inspectorpacks.run_morning_digest(
        _client(seen=seen), wallet_address=WALLET, token_address=TOKEN,
        **_kwargs(),
    )
    assert out["legs_ok"] == 4
    assert out["price_units"] == 250_000
    assert out["delivery_receipt"]["route"] == "/v1/morning-digest"
    assert sorted(seen) == [
        ("/v1/internal/grade-wallet", "test-secret"),
        ("/v1/internal/verdict", "test-secret"),
    ]


@pytest.mark.asyncio
async def test_digest_requires_valid_wallet(local_legs):
    with pytest.raises(ValueError):
        await inspectorpacks.run_morning_digest(
            _client(), wallet_address="", **_kwargs()
        )
    with pytest.raises(ValueError):
        await inspectorpacks.run_morning_digest(
            _client(), wallet_address="0x123", **_kwargs()
        )
