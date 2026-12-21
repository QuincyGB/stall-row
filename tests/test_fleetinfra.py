import asyncio
from app.services import fleetinfra as fi
from app.services import publicdata as pd
from app.discovery import TASK_ROUTES, ROUTES
from app.rpc import UpstreamError


def test_fault_matrix_passes_fail_closed_handler():
    def handler(fault):
        raise UpstreamError(fault)
    out = fi.fault_matrix(handler)
    assert out["all_pass"] is True


def test_fault_matrix_catches_open_handler():
    def handler(fault):
        return {"ok": True, "value": "invented"}
    out = fi.fault_matrix(handler)
    assert out["all_pass"] is False


def test_fault_matrix_against_publicdata_429():
    class R:
        status_code = 429
        text = ""
        def json(s): return {}
    class C:
        async def get(s, u, **k): return R()
    def run(fault):
        return asyncio.run(pd.fda_recalls(C(), search="x"))
    out = fi.fault_matrix(run)
    assert out["all_pass"] is True


def test_onboarding_score():
    o = fi.onboarding_score({"pick_route_from_public_docs": True,
                             "read_402_terms": True})
    assert o["score"] == 2 and len(o["missing"]) == 2


def test_batch_journal_no_repay():
    j = fi.BatchJournal()
    assert j.record("k1", {"tx": "0x1"})["recorded"] is True
    assert j.record("k1", {"tx": "0x2"})["recorded"] is False
    assert j.pending(["k1", "k2"]) == ["k2"]


def test_state_drill_roundtrip():
    state = {"ledger": {"a": 1}, "packs": [{"id": "p", "credits": 3}]}
    assert fi.drill(state) is True


def test_sub_budgets_cap():
    sb = fi.SubBudgets({"agent-a": 100})
    assert sb.charge("agent-a", 60)["ok"] is True
    assert sb.charge("agent-a", 50)["ok"] is False
    assert sb.charge("agent-b", 1)["ok"] is False


def test_accounting_export_rows():
    out = fi.accounting_export(
        [{"route": "/v1/x", "amount_usd": "0.03", "tx": "0x1", "date": "2026-12-20"}])
    assert out["rows"] == 1 and "not a tax invoice" in out["note"]


def test_task_routes_point_at_live_routes():
    for task, route in TASK_ROUTES.items():
        assert route in ROUTES, f"{task} -> {route} not a live route"


def test_quarantine_env_switch(monkeypatch):
    monkeypatch.setenv("X402_QUARANTINE", "/v1/tls-check")
    import importlib
    from app import config
    importlib.reload(config)
    try:
        assert "/v1/tls-check" in config.QUARANTINED_ROUTES
        assert "/v1/tls-check" in config.PRUNED_ROUTES
        assert "/v1/tls-check" not in config.PRICE_UNITS
    finally:
        monkeypatch.delenv("X402_QUARANTINE")
        importlib.reload(config)
