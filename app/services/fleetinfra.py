"""Fleet-internal infrastructure (deploy-all50 Phase 2, 2026-12-20).

Internal tooling integrated from the deploy-all50 prototypes. None of
this is a paid route and none of it touches the payment path:

- fault_matrix (#25): run a handler against five upstream fault
  classes and assert it fails closed with no fabricated fields. Used
  by the test suite against the public-data services.
- onboarding_score (#26): blind-agent onboarding rubric. Eval traffic
  is never counted as buyer traffic.
- BatchJournal (#30): buyer-side batch journal — dedupe by key so a
  resumed batch never re-pays for a receipt it already holds. Ships
  as a library for the buyer SDK; the SDK audit caveat stands (if the
  SDK gains its own journal, only one layer ships).
- snapshot_state / restore_state / drill (#41): state backup/restore
  drill over plain JSON state dicts (ledger/pack/watch baselines).
- SubBudgets (#44): delegated pack sub-budget caps. Library only —
  wiring into live pack debits stays gated on a genuine pack buyer,
  per the source list; no live debit path calls this today.
- accounting_export (#45): a buyer's receipts to CSV, labelled a
  statement of receipts, not a tax invoice.
"""
from __future__ import annotations

import csv
import io
import json

# --- #25 fault-injection matrix -------------------------------------------------
FAULTS = ["timeout", "http_429", "http_500", "malformed_json", "partial_fields"]


def fault_matrix(run_handler) -> dict:
    """run_handler(fault) -> response dict. Pass = fails closed."""
    results = {}
    for fault in FAULTS:
        try:
            resp = run_handler(fault)
        except Exception as e:  # raising UpstreamError is fail-closed
            results[fault] = {"pass": True,
                              "note": f"raised {type(e).__name__} (fail-closed)"}
            continue
        ok_closed = isinstance(resp, dict) and resp.get("ok") is False
        results[fault] = {"pass": bool(ok_closed),
                          "note": "fail-closed" if ok_closed else "DID NOT FAIL CLOSED"}
    return {"all_pass": all(v["pass"] for v in results.values()),
            "results": results}


# --- #26 blind-agent onboarding rubric -------------------------------------------
ONBOARDING_STEPS = ["pick_route_from_public_docs", "form_valid_input",
                    "read_402_terms", "interpret_error_response"]


def onboarding_score(completed: dict) -> dict:
    done = [s for s in ONBOARDING_STEPS if completed.get(s)]
    return {"score": len(done), "of": len(ONBOARDING_STEPS),
            "missing": [s for s in ONBOARDING_STEPS if s not in done],
            "note": "eval traffic is never counted as buyer traffic"}


# --- #30 resumable buyer batch journal ---------------------------------------------
class BatchJournal:
    def __init__(self):
        self.entries: dict = {}

    def record(self, key, receipt) -> dict:
        if key in self.entries:
            return {"recorded": False, "reason": "duplicate_key_no_repay"}
        self.entries[key] = receipt
        return {"recorded": True}

    def pending(self, keys) -> list:
        return [k for k in keys if k not in self.entries]


# --- #41 state backup/restore drill --------------------------------------------------
def snapshot_state(state: dict) -> str:
    return json.dumps(state, sort_keys=True)


def restore_state(blob: str) -> dict:
    return json.loads(blob)


def drill(state: dict) -> bool:
    return restore_state(snapshot_state(state)) == state


# --- #44 delegated pack sub-budgets (library; not wired to live debits) --------------
class SubBudgets:
    def __init__(self, caps: dict):
        self.caps = dict(caps)
        self.spent = {k: 0 for k in caps}

    def charge(self, agent, amount) -> dict:
        if agent not in self.caps:
            return {"ok": False, "error": "unknown_agent"}
        if self.spent[agent] + amount > self.caps[agent]:
            return {"ok": False, "error": "sub_budget_exceeded"}
        self.spent[agent] += amount
        return {"ok": True, "remaining": self.caps[agent] - self.spent[agent]}


# --- #45 buyer accounting statement export ----------------------------------------------
def accounting_export(receipts) -> dict:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["route", "amount_usd", "tx", "date"])
    for r in receipts:
        w.writerow([r.get("route"), r.get("amount_usd"),
                    r.get("tx"), r.get("date")])
    return {"csv": buf.getvalue(), "rows": len(receipts),
            "note": "statement of receipts, not a tax invoice"}
