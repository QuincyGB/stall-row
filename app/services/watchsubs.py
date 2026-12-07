"""Watch Subscriptions: POST /v1/watch-subscription ($0.30 for 10
checks) — Next-20 Round 2 item 16.

The subscription form of the fleet's three watch one-shots:

  * watch_kind "contract" — LockSmith POST /v1/contract-watch
    ($0.03/call): proxy / owner / source-verification deltas of one
    Base contract;
  * watch_kind "approval" — LockSmith POST /v1/approval-watch
    ($0.03/call): new / changed ERC-20 approvals of one Base wallet;
  * watch_kind "verdict" — Token Verdict POST /v1/verdict-watch
    ($0.03/call): score / band / signal deltas of one token
    (chain: base | ethereum | solana).

Pricing is the alert-pack convention applied to watches: prepaid
and finite, pass-exempt like every prepaid product in this store.
One $0.30 payment buys exactly 10 engine checks — $0.03 each, the
one-shots' exact list price, no markup and no discount invented.
The first check is the free silent baseline (the alert-pack /
index-subscription convention: it establishes the engine baseline
and consumes nothing). Each later check consumes ONE credit
whether or not it finds a change — the engine call is the work
being bought — and only a CHANGED check generates a delivery.
Subscriptions expire 90 days after purchase, like every other
pack in this store. The one-shot routes are untouched and remain
the pay-per-call form.

The check engine is the sibling stalls' own watch handlers, called
the way the fleet's internal compositions already call siblings:
NOT by paying the public 402 routes, but through the secret-gated
fleet-internal paths (POST /v1/internal/contract-watch,
/v1/internal/approval-watch on LockSmith, /v1/internal/verdict-watch
on Token Verdict — the /v1/internal/* mechanism Orchestrate uses,
gated by FLEET_INTERNAL_SECRET in the x-fleet-internal-secret
header). A subscription check therefore IS a watch call: same
engine, same baseline store on the sibling, same delta shape.

Delivery rides StallRow's index-subscription machinery, not a new
channel: a changed check's delta is recorded in the store (the
free status read at POST /v1/watch-subscription/status is the poll
shape) and pushed to the subscription's webhook with the same
SSRF-checked, recorded delivery the alert packs use (the attempt
is also written to the shared watch_deliveries log via
store.record_delivery). No-change checks deliver nothing — there
is no heartbeat: unlike the Index feed, a watch buyer is paying
per check, and "nothing changed" is readable free on the status
read instead of pushed. A check whose engine call FAILS is
recorded as engine_failed with the reason and NO delta, consumes
no credit, and is retried at the next interval — a failure is
never dressed up as a change or as no-change. Email is stored
only (StallRow has no mail transport, exactly as in Index
Subscriptions and Alert Packs).
"""

from __future__ import annotations

import asyncio
import logging
import os
import time

import httpx

from ..rpc import is_address
from . import fetch as fetch_svc
from . import recheck as recheck_svc

log = logging.getLogger("stall-row.watchsubs")

CHECKS_PER_SUB = 10
SUB_PRICE_UNITS = 300_000  # $0.30 = 10 checks x $0.03, the one-shots' list price
CHECK_PRICE_UNITS = 30_000  # one engine check, = the one-shot list price
SUB_TTL_DAYS = 90
DEFAULT_INTERVAL_HOURS = 24
MIN_INTERVAL_HOURS = 1
MAX_INTERVAL_HOURS = 168  # one week
ENGINE_TIMEOUT_S = 60.0

WATCH_KINDS = ("contract", "approval", "verdict")
VERDICT_CHAINS = ("base", "ethereum", "solana")

# kind -> (sibling base-url env key, internal path, body builder key)
_ENGINES = {
    "contract": ("locksmith", "/v1/internal/contract-watch", "contract_address"),
    "approval": ("locksmith", "/v1/internal/approval-watch", "wallet_address"),
    "verdict": ("token_verdict", "/v1/internal/verdict-watch", "address"),
}

_DEFAULT_BASES = {
    "locksmith": "https://lock-smith-production.up.railway.app",
    "token_verdict": "https://token-verdict-production.up.railway.app",
}

_ENV_KEYS = {
    "locksmith": "WATCHSUB_LOCKSMITH_URL",
    "token_verdict": "WATCHSUB_TOKEN_VERDICT_URL",
}


def _base(name: str) -> str:
    return (os.environ.get(_ENV_KEYS[name]) or _DEFAULT_BASES[name]).rstrip("/")


class WatchSubError(Exception):
    def __init__(self, message: str, http_status: int = 422):
        super().__init__(message)
        self.message = message
        self.http_status = http_status


async def validate_buy(
    watch_kind: str,
    target: str,
    chain: str | None,
    interval_hours: int | None,
    webhook_url: str | None,
    email: str | None,
) -> tuple[str, str, str | None, int, str | None, str | None]:
    """Validate a subscription purchase BEFORE it is stored (the
    handler runs after payment, so a refusal here answers >= 400
    and the payment does not settle). Returns the normalized
    fields: (kind, target, chain, interval_hours, webhook, email)."""
    kind = (watch_kind or "").strip().lower()
    if kind not in WATCH_KINDS:
        raise WatchSubError(f"watch_kind must be one of {list(WATCH_KINDS)}")
    target = (target or "").strip()
    if not is_address(target):
        raise WatchSubError("target must be a 0x EVM address")
    target = target.lower()
    chain_v: str | None = None
    if kind == "verdict":
        chain_v = (chain or "base").strip().lower()
        if chain_v not in VERDICT_CHAINS:
            raise WatchSubError(
                f"chain must be one of {list(VERDICT_CHAINS)} for verdict watches"
            )
    interval = DEFAULT_INTERVAL_HOURS if interval_hours is None else interval_hours
    if not isinstance(interval, int) or isinstance(interval, bool):
        raise WatchSubError("interval_hours must be an integer")
    if interval < MIN_INTERVAL_HOURS or interval > MAX_INTERVAL_HOURS:
        raise WatchSubError(
            f"interval_hours must be between {MIN_INTERVAL_HOURS} "
            f"and {MAX_INTERVAL_HOURS}"
        )
    webhook_url = (webhook_url or "").strip() or None
    email = (email or "").strip() or None
    if webhook_url:
        try:
            await asyncio.to_thread(fetch_svc.ssrf_check, webhook_url)
        except ValueError as e:
            raise WatchSubError(str(e)) from e
    return kind, target, chain_v, interval, webhook_url, email


def engine_request(sub: dict) -> tuple[str, dict]:
    """The (URL, JSON body) of one engine check for this
    subscription — the sibling's internal watch path with the
    body its paid route's own handler accepts."""
    sibling, path, field = _ENGINES[sub["watch_kind"]]
    body: dict = {field: sub["target"]}
    if sub["watch_kind"] == "verdict":
        body["chain"] = sub.get("chain") or "base"
    return _base(sibling) + path, body


async def _call_engine(
    client: httpx.AsyncClient, sub: dict, secret: str
) -> dict:
    """One engine check. Raises WatchSubError on any failure —
    transport, non-200, or a body that is not a watch result —
    so the caller records engine_failed and fabricates nothing."""
    url, body = engine_request(sub)
    try:
        resp = await client.post(
            url,
            json=body,
            headers={"x-fleet-internal-secret": secret},
            timeout=ENGINE_TIMEOUT_S,
        )
    except Exception as e:  # noqa: BLE001 — a dead engine is data
        raise WatchSubError(
            f"engine call failed: {type(e).__name__}: {e}"[:200], 502
        ) from e
    if resp.status_code != 200:
        raise WatchSubError(
            f"engine returned HTTP {resp.status_code}", 502
        )
    try:
        result = resp.json()
    except ValueError as e:
        raise WatchSubError("engine returned non-JSON", 502) from e
    if not isinstance(result, dict) or result.get("status") not in (
        "baseline_established",
        "delta",
    ):
        raise WatchSubError("engine returned an unexpected watch result", 502)
    return result


async def _deliver(
    client: httpx.AsyncClient,
    store: recheck_svc.WatchStore,
    sub: dict,
    delta: dict,
    engine_result: dict,
) -> bool:
    """Push one changed check's delta to the subscription webhook,
    with the alert-pack delivery discipline (SSRF re-check at
    delivery time, no redirects, delivery recorded both on the
    run row and in the shared watch_deliveries log). No webhook —
    or a failed push — still leaves the delta recorded for the
    poll read; the return value is recorded on the run row."""
    webhook = sub.get("webhook_url")
    if not webhook:
        return False
    payload = {
        "event": "watch_subscription_delta",
        "sub_id": sub["sub_id"],
        "watch_kind": sub["watch_kind"],
        "target": sub["target"],
        "chain": sub.get("chain"),
        "baseline_at": engine_result.get("baseline_at"),
        "delta": delta,
        "checks_remaining_after": sub["checks_remaining"] - 1,
        "generated_at": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time())
        ),
    }
    try:
        await asyncio.to_thread(fetch_svc.ssrf_check, webhook)
        resp = await client.post(webhook, json=payload, follow_redirects=False)
        store.record_delivery(
            sub["sub_id"], "watch_subscription_delta", resp.status_code, None
        )
        return resp.status_code < 400
    except Exception as e:  # noqa: BLE001 — a dead receiver is recorded
        store.record_delivery(
            sub["sub_id"], "watch_subscription_delta", None, type(e).__name__
        )
        log.warning(
            "watch subscription delivery failed for %s: %s", sub["sub_id"], e
        )
        return False


async def evaluate(
    client: httpx.AsyncClient,
    store: recheck_svc.WatchStore,
    sub: dict,
    secret: str | None = None,
    now_epoch: float | None = None,
) -> dict:
    """One check of one watch subscription against its engine.

    Outcomes:
      * baseline — the engine's first call for this target: the
        baseline is established, nothing is consumed or delivered;
      * no_change — engine delta says nothing changed: one credit
        consumed, nothing delivered;
      * changed — engine delta with changes: one credit consumed,
        the delta recorded and pushed to the webhook if any;
      * engine_failed — the sibling call failed: NOTHING consumed,
        the failure recorded with its reason and no delta, next
        run stays one interval out;
      * inactive / expired / exhausted — no engine call at all.
    """
    now = time.time() if now_epoch is None else now_epoch
    if not sub.get("active", True) or sub.get("cancelled"):
        return {"sub_id": sub["sub_id"], "status": "inactive", "delivered": False}
    if sub.get("expired"):
        return {"sub_id": sub["sub_id"], "status": "expired", "delivered": False}
    baselined = sub.get("checks_used", 0) > 0 or sub.get("last_status") in (
        "baseline",
        "no_change",
        "changed",
    )
    if baselined and sub["checks_remaining"] <= 0:
        return {"sub_id": sub["sub_id"], "status": "exhausted", "delivered": False}
    if secret is None:
        secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    try:
        result = await _call_engine(client, sub, secret)
    except WatchSubError as e:
        view = store.record_watch_sub_run(
            sub["sub_id"], "engine_failed", None, False, False,
            error=e.message, now_epoch=now,
        )
        return {
            "sub_id": sub["sub_id"],
            "status": "engine_failed",
            "error": e.message,
            "delivered": False,
            "subscription": view,
        }
    if result["status"] == "baseline_established":
        view = store.record_watch_sub_run(
            sub["sub_id"], "baseline", None, False, False, now_epoch=now
        )
        return {
            "sub_id": sub["sub_id"],
            "status": "baseline",
            "baseline_at": result.get("baseline_at"),
            "delivered": False,
            "subscription": view,
        }
    delta = result.get("delta") or {}
    if not delta.get("changed"):
        view = store.record_watch_sub_run(
            sub["sub_id"], "no_change", None, False, True, now_epoch=now
        )
        return {
            "sub_id": sub["sub_id"],
            "status": "no_change",
            "delivered": False,
            "subscription": view,
        }
    delivered = await _deliver(client, store, sub, delta, result)
    view = store.record_watch_sub_run(
        sub["sub_id"], "changed", delta, delivered, True, now_epoch=now
    )
    return {
        "sub_id": sub["sub_id"],
        "status": "changed",
        "delta": delta,
        "baseline_at": result.get("baseline_at"),
        "webhook_delivered": delivered,
        "delivered": True,
        "subscription": view,
    }
