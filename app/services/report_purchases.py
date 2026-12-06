"""Counterparty Report purchases + the refresh tier's eligibility.

POST /v1/counterparty-report/refresh ($0.05) is the repeat-buyer
price for POST /v1/counterparty-report ($0.10): a buyer who already
bought a counterparty report (standard or deep tier) for wallet X
within the last 7 days may re-run the standard report for X at
half price.

Payer identity is the identity the stall already extracts from a
verified payment — the EVM payer wallet (payload.authorization.from,
see main._payer_wallet). Purchases are recorded by the report
handlers themselves after a successful run, in one sqlite table,
`report_purchases`, in the service's existing persistent store
file — the same file the recheck WatchStore and the
CounterpartyWatchStore resolve (config.resolve_recheck_db), so
eligibility inherits exactly that store's measured durability.
One row per (payer, pay_to): the LATEST purchase epoch + route.
A refresh purchase is itself a report purchase, so the 7-day
window slides with each refresh — stated in the route's docs.

Eligibility is checked in the refresh handler BEFORE the report
runs; an ineligible call answers 403 and, per the fleet's
middleware contract, the payment does not settle. A call whose
payer cannot be identified (e.g. a Solana-railed payment, whose
payload carries no EVM authorization) answers 422 — the refresh
price cannot be verified for it, and it never silently falls back
to the full-price route.
"""

from __future__ import annotations

import sqlite3
import threading
import time

REFRESH_WINDOW_S = 7 * 86_400  # 7 days
REFRESH_PRICE_UNITS = 50_000  # $0.05 — mirrors config.PRICE_UNITS
REPORT_ROUTES = (
    "/v1/counterparty-report",
    "/v1/counterparty-report/deep",
    "/v1/counterparty-report/refresh",
)


def _iso(epoch: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(epoch))


class ReportPurchaseStore:
    def __init__(self, path: str):
        self._path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        with self._lock, self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS report_purchases (
                    payer TEXT NOT NULL,
                    pay_to TEXT NOT NULL,
                    route TEXT NOT NULL,
                    purchased_epoch REAL NOT NULL,
                    PRIMARY KEY (payer, pay_to)
                )
                """
            )

    def record(self, payer: str, pay_to: str, route: str, *, now_epoch: float | None = None) -> None:
        now = time.time() if now_epoch is None else now_epoch
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO report_purchases (payer, pay_to, route, purchased_epoch)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT(payer, pay_to) DO UPDATE SET"
                " route = excluded.route, purchased_epoch = excluded.purchased_epoch",
                (payer.lower(), pay_to.lower(), route, now),
            )

    def last_purchase(self, payer: str, pay_to: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT route, purchased_epoch FROM report_purchases"
                " WHERE payer = ? AND pay_to = ?",
                (payer.lower(), pay_to.lower()),
            ).fetchone()
        if row is None:
            return None
        return {
            "route": row[0],
            "purchased_epoch": row[1],
            "purchased_at": _iso(row[1]),
        }

    def eligibility(self, payer: str, pay_to: str, *, now_epoch: float | None = None) -> dict:
        """The refresh verdict for (payer, pay_to): eligible when a
        report purchase exists inside the 7-day window."""
        now = time.time() if now_epoch is None else now_epoch
        last = self.last_purchase(payer, pay_to)
        if last is None:
            return {
                "eligible": False,
                "reason": "no_prior_purchase",
                "last_purchase": None,
                "window_days": REFRESH_WINDOW_S // 86_400,
            }
        age = now - last["purchased_epoch"]
        if age <= REFRESH_WINDOW_S:
            return {
                "eligible": True,
                "reason": "prior_purchase_within_window",
                "last_purchase": last,
                "age_seconds": int(age),
                "window_days": REFRESH_WINDOW_S // 86_400,
            }
        return {
            "eligible": False,
            "reason": "prior_purchase_outside_window",
            "last_purchase": last,
            "age_seconds": int(age),
            "window_days": REFRESH_WINDOW_S // 86_400,
        }
