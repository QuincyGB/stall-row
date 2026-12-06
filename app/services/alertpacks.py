"""Alert Packs: POST /v1/alert-pack ($0.10 for a 10-alert pack).

The pay-once form of the Verdict Index change feed. Where an Index
Subscription debits a Fleet Pass per evaluation forever, an Alert
Pack is prepaid and finite: one $0.10 payment buys exactly 10
change alerts on ONE watched target —

  * target_kind "wallet": a payTo address — alerts fire on Index
    changes touching resources paid to that wallet (the
    subscription machinery's pay_to filter);
  * target_kind "token": a token contract address — alerts fire
    on Index changes whose resource URL names that token (the
    resource_contains filter).

Delivery rides StallRow's existing index-subscription machinery,
not a new channel: evaluations run in the same snapshot loop that
evaluates Index Subscriptions (main._run_rotation_alerts), compute
the SAME filtered diff (indexsub.filtered_diff) between the two
newest snapshots, and push to the pack's webhook with the same
SSRF-checked, recorded delivery. The first evaluation is a silent
baseline (it sets the watermark and consumes nothing — diffs that
predate the purchase are not the buyer's alerts). Each later
evaluation consumes ONE alert credit per change event in the
filtered diff, up to the pack's remaining balance; events beyond
the balance are not generated (the pack is exhausted and says so
in its status). Every generated alert is also recorded in the
store, so the free balance read (POST /v1/alert-pack/balance)
returns the full alert history — the poll shape for buyers who
register no webhook. Email is stored only (StallRow has no mail
transport, exactly as in Index Subscriptions). Packs expire 90
days after purchase, like every other pack in this store.
"""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from ..rpc import is_address
from . import fetch as fetch_svc
from . import indexsub as indexsub_svc
from . import recheck as recheck_svc
from .indexfeed import IndexStore

log = logging.getLogger("stall-row.alertpacks")

ALERTS_PER_PACK = 10
PACK_PRICE_UNITS = 100_000  # $0.10 — mirrors config.PRICE_UNITS
PACK_TTL_DAYS = 90
TARGET_KINDS = ("wallet", "token")


class AlertPackError(Exception):
    def __init__(self, message: str, http_status: int = 422):
        super().__init__(message)
        self.message = message
        self.http_status = http_status


def pack_filters(pack: dict) -> dict:
    """The indexsub reg-shaped filter dict for one pack."""
    base = {
        "resource_contains": None,
        "pay_to": None,
        "service_name": None,
        "network": None,
        "catalogue": None,
    }
    if pack["target_kind"] == "wallet":
        base["pay_to"] = pack["target"]
    else:
        base["resource_contains"] = pack["target"]
    return base


async def validate_buy(
    target_kind: str,
    target: str,
    webhook_url: str | None,
    email: str | None,
) -> tuple[str, str, str | None, str | None]:
    """Validate a pack purchase BEFORE it is stored (the handler
    runs after payment, so a refusal here answers >= 400 and the
    payment does not settle). Returns the normalized fields."""
    kind = (target_kind or "").strip().lower()
    if kind not in TARGET_KINDS:
        raise AlertPackError(
            f"target_kind must be one of {list(TARGET_KINDS)}"
        )
    target = (target or "").strip()
    if not is_address(target):
        raise AlertPackError("target must be a 0x EVM address")
    if kind == "wallet":
        target = target.lower()
    webhook_url = (webhook_url or "").strip() or None
    email = (email or "").strip() or None
    if webhook_url:
        try:
            await asyncio.to_thread(fetch_svc.ssrf_check, webhook_url)
        except ValueError as e:
            raise AlertPackError(str(e)) from e
    return kind, target, webhook_url, email


async def _deliver(
    client: httpx.AsyncClient,
    store: recheck_svc.WatchStore,
    pack: dict,
    alerts: list[dict],
    snapshot_id: int | None,
) -> bool:
    """Push one evaluation's alerts to the pack webhook, with the
    index-subscription delivery discipline (SSRF re-check at
    delivery time, no redirects, delivery recorded). No webhook —
    or a failed push — still leaves the alerts recorded for the
    poll read; the return value is recorded on the alert rows."""
    webhook = pack.get("webhook_url")
    if not webhook:
        return False
    payload = {
        "event": "alert_pack_alert",
        "pack_id": pack["pack_id"],
        "target_kind": pack["target_kind"],
        "target": pack["target"],
        "snapshot_id": snapshot_id,
        "alerts": alerts,
        "alerts_remaining_after": pack["alerts_remaining"] - len(alerts),
    }
    try:
        await asyncio.to_thread(fetch_svc.ssrf_check, webhook)
        resp = await client.post(webhook, json=payload, follow_redirects=False)
        store.record_delivery(pack["pack_id"], "alert_pack_alert", resp.status_code, None)
        return resp.status_code < 400
    except Exception as e:  # noqa: BLE001 — a dead receiver is recorded
        store.record_delivery(
            pack["pack_id"], "alert_pack_alert", None, type(e).__name__
        )
        log.warning("alert pack delivery failed for %s: %s", pack["pack_id"], e)
        return False


async def evaluate(
    client: httpx.AsyncClient,
    store: recheck_svc.WatchStore,
    index_store: IndexStore,
    pack: dict,
) -> dict:
    """One evaluation of one alert pack against the two newest
    snapshots. The first evaluation is the silent baseline; later
    evaluations turn filtered diff events into alerts at one
    credit each."""
    pair = index_store.latest_two()
    if pair is None:
        return {"pack_id": pack["pack_id"], "status": "waiting_for_snapshots", "alerts": 0}
    before, after = pair
    if pack["last_eval_snapshot_id"] is None:
        view = store.record_alert_pack_eval(
            pack["pack_id"], after["id"], "baseline", [], False
        )
        return {
            "pack_id": pack["pack_id"],
            "status": "baseline",
            "alerts": 0,
            "pack": view,
        }
    if pack["last_eval_snapshot_id"] >= after["id"]:
        return {"pack_id": pack["pack_id"], "status": "up_to_date", "alerts": 0}
    diff = indexsub_svc.filtered_diff(
        index_store, before, after, pack_filters(pack)
    )
    events = diff.get("events") or []
    alerts = [
        {
            "event": e,
            "baseline_at": diff.get("baseline_at"),
            "current_at": diff.get("current_at"),
            "generated_at": time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time())
            ),
        }
        for e in events[: pack["alerts_remaining"]]
    ]
    delivered = False
    if alerts:
        delivered = await _deliver(client, store, pack, alerts, after["id"])
    status = (
        "alerts_generated" if alerts
        else "no_changes" if events == []
        else "exhausted"
    )
    view = store.record_alert_pack_eval(
        pack["pack_id"], after["id"], status, alerts, delivered
    )
    return {
        "pack_id": pack["pack_id"],
        "status": status,
        "alerts": len(alerts),
        "webhook_delivered": delivered if alerts else None,
        "pack": view,
    }
