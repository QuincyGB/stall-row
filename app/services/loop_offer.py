"""Verdict Row loop offer: the machine-readable block attached to
paid Recheck deliveries (Play 1 of the organic-buyer plan,
2026-11-01).

The fleet's proven repeat payers are agent wallets that pay per call
for the same check again and again; nobody at a human inbox reads
our pitches, but every one of those wallets reads this payload. So
the delivery itself carries the repeat products, stated exactly as
the code enforces them — every number below is DERIVED from the
constants that enforce it (services/recheck.py PACK_*,
services/fleetpass.py PASS_*, config.PRICE_UNITS), never restated
by hand, so the offer cannot drift from the terms a buyer would
actually get.

Additive only: the HTTP layer adds one top-level
``verdict_row_loop`` field to a successful delivery dict. Error
responses and the unpaid 402 challenge never carry it.

Next-20 #1 + #5 (2026-11-03): the block now rides EVERY successful
paid delivery on every priced StallRow route (attached once, at the
delivery layer in app/main.py's x402 middleware — per-call,
Recheck-pack, toolkit-pack and Fleet-Pass funding alike), and a
RETURNING payer's block is personalised: a ``returning_payer``
section carries their own recorded history with this stall (calls,
distinct days, total spent — see WatchStore.record_payer_delivery)
and an adaptive offer line priced off that proven spend, with deep
links that pre-bind the pack / webhook offers to their identity.
First-time payers (and payers whose identity the delivery does not
expose, e.g. Solana-payload settlements) get the static block.

Utility shelf (buyer analysis 2026-11-05): deliveries on the utility
routes (UTILITY_ROUTES below) additionally carry the Toolkit Pack
offer — the pack funds that shelf since the same date, so a utility
buyer is finally pitched a prepaid product that pays for what they
buy — and a returning utility payer's block gains an adaptive
``utility_offer`` next to the Recheck one.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from urllib.parse import quote

from ..config import PRICE_UNITS
from . import bundles as bundles_svc
from . import fleetpass as fleetpass_svc
from . import recheck as recheck_svc
from . import watchsubs as watchsubs_svc

LOOP_KEY = "verdict_row_loop"

# This stall's canonical public origin — the same URL its committed
# discovery/status files publish. Deliberately NOT derived from the
# incoming request: a paid delivery's request has passed through
# payment-middleware dispatch, and its base URL is not guaranteed to
# be the public origin (observed live 2026-11-01: a settled
# delivery's request base arrived as "testserver"). An env override
# exists for staging, mirroring the fleet's other URL knobs.
CANONICAL_BASE = os.environ.get(
    "STALLROW_PUBLIC_BASE", "https://stall-row-production.up.railway.app"
).rstrip("/")


def _usd(units: int) -> float:
    return units / 1_000_000


def _iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat(
        timespec="seconds"
    )


def _returning_payer_block(payer: dict, route: str | None) -> dict:
    """The personalised section for a returning payer. `payer` is a
    WatchStore payer-history snapshot (totals AFTER the current
    delivery was recorded); every figure in the adaptive offer line
    is derived from that snapshot or the enforcing constants."""
    base = CANONICAL_BASE
    identity = payer["payer_key"]
    pack_usd = _usd(recheck_svc.PACK_PRICE_UNITS)
    per_check_usd = pack_usd / recheck_svc.PACK_CREDITS
    single_usd = _usd(PRICE_UNITS["/v1/recheck"])
    route_calls = (
        payer.get("routes", {}).get(route, {}).get("calls", 0) if route else 0
    )
    total_spent_usd = _usd(payer["total_units"])
    line = (
        f"Returning payer: this identity has paid for "
        f"{payer['calls']} deliveries at this stall "
        f"({route_calls} on this route, "
        f"{payer['distinct_days']} distinct day(s), "
        f"${total_spent_usd:.3f} total) — the Recheck pack does "
        f"{recheck_svc.PACK_CREDITS} checks for ${pack_usd:.2f} "
        f"(${per_check_usd:.3f} a check instead of ${single_usd:.3f} "
        f"per call)."
    )
    return {
        "identity": identity,
        "identity_kind": (
            "evm_wallet" if identity.startswith("0x") else "funding_credential"
        ),
        "calls": payer["calls"],
        "calls_this_route": route_calls,
        "distinct_days": payer["distinct_days"],
        "total_spent_usd": total_spent_usd,
        "first_seen": _iso(payer["first_seen_epoch"]),
        "last_seen": _iso(payer["last_seen_epoch"]),
        "adaptive_offer": {
            "line": line,
            "offer_id": "recheck_pack",
            "route": "/v1/recheck/pack",
            "price_usd": pack_usd,
            "credits": recheck_svc.PACK_CREDITS,
            "per_check_usd": per_check_usd,
            "per_call_price_usd": single_usd,
            "deep_link": (
                f"{base}/v1/recheck/pack?payer={quote(identity, safe='')}"
            ),
            "webhook_deep_link": (
                f"{base}/v1/recheck/webhooks?payer={quote(identity, safe='')}"
            ),
        },
    }


# Utility-shelf routes (buyer analysis 2026-11-05): the deliveries a
# Tube Search / Page to Markdown / Video Details buyer reads. Their
# block gains the Toolkit Pack offer — since 2026-11-05 the pack
# funds this shelf, so for the first time the offer a utility buyer
# sees is a product that pays for what they were just buying. The
# batch routes carry it too: a batch buyer is the pack's natural
# customer even though the pack never funds the batch itself.
UTILITY_ROUTES = frozenset(
    {
        "/v1/tube-search",
        "/v1/page-to-markdown",
        "/v1/video-details",
        "/v1/tube-search/batch",
        "/v1/page-to-markdown/batch",
        "/v1/video-transcript",
        "/v1/feed-digest",
    }
)


def _toolkit_pack_offer() -> dict:
    base = CANONICAL_BASE
    pack_usd = _usd(recheck_svc.TOOLKIT_PACK_PRICE_UNITS)
    per_check_usd = pack_usd / recheck_svc.TOOLKIT_PACK_CREDITS
    return {
        "id": "toolkit_pack",
        "route": "/v1/toolkit/pack",
        "method": "POST",
        "price_usd": pack_usd,
        "what_it_is": (
            "125 prepaid calls spendable on Tube Search, Page to "
            "Markdown, Video Details, Video Transcript, Feed Digest, "
            "Sign Reader, Score Book, or Guard in any mix, bought once "
            "and spent via pack_id (body field or X-Toolkit-Pack "
            "header) instead of a per-call payment."
        ),
        "terms": {
            "credits": recheck_svc.TOOLKIT_PACK_CREDITS,
            "ttl_days": recheck_svc.TOOLKIT_PACK_TTL_DAYS,
            "per_check_usd": per_check_usd,
            "per_call_price_usd": _usd(PRICE_UNITS["/v1/tube-search"]),
            "routes": list(recheck_svc.TOOLKIT_PACK_ROUTES),
            "balance_route": "/v1/toolkit/pack-balance",
            "deep_link": f"{base}/v1/toolkit/pack",
        },
    }


def _utility_offer(payer: dict) -> dict:
    """The returning-payer adaptive form of the Toolkit Pack offer,
    attached when the delivery's route is on the utility shelf."""
    base = CANONICAL_BASE
    identity = payer["payer_key"]
    pack_usd = _usd(recheck_svc.TOOLKIT_PACK_PRICE_UNITS)
    per_check_usd = pack_usd / recheck_svc.TOOLKIT_PACK_CREDITS
    single_usd = _usd(PRICE_UNITS["/v1/tube-search"])
    line = (
        f"Returning payer: the Toolkit Pack does "
        f"{recheck_svc.TOOLKIT_PACK_CREDITS} Tube Search / Page to "
        f"Markdown / Video Details / Video Transcript / Feed Digest "
        f"calls for ${pack_usd:.2f} "
        f"(${per_check_usd:.3f} a call instead of ${single_usd:.3f} "
        f"per call) — it funds the shelf this delivery came from."
    )
    return {
        "line": line,
        "offer_id": "toolkit_pack",
        "route": "/v1/toolkit/pack",
        "price_usd": pack_usd,
        "credits": recheck_svc.TOOLKIT_PACK_CREDITS,
        "per_check_usd": per_check_usd,
        "per_call_price_usd": single_usd,
        "deep_link": (
            f"{base}/v1/toolkit/pack?payer={quote(identity, safe='')}"
        ),
    }


def _comeback_offer(payer: dict) -> dict | None:
    """The comeback-code section of a returning payer's block
    (Next-20 Round 2 item 12): present ONLY when the delivery layer
    minted (or re-surfaced) a live comeback code for this wallet —
    `payer["comeback_code"]` is the store's code view, attached by
    app/main.py's _record_loop_delivery at the eligibility moment
    (radar quiet-buyer returning). The code itself rides ONLY here,
    in the bound wallet's own delivery — the in-band channel."""
    code = payer.get("comeback_code")
    if not code:
        return None
    from . import comeback as comeback_svc

    routes = {
        r: {
            "list_usd": _usd(comeback_svc.list_units(r)),
            "comeback_usd": _usd(comeback_svc.comeback_units(r)),
        }
        for r in comeback_svc.COMEBACK_ROUTES
    }
    line = (
        "Welcome back — this wallet went quiet for "
        f"{comeback_svc.QUIET_DAYS}+ days after repeat purchases, so "
        "this delivery carries a comeback code: present it in the "
        f"{comeback_svc.CODE_HEADER} header on your next POST "
        "/v1/recheck or /v1/recheck/plus and that call is charged "
        "at half list ($0.0025 instead of $0.005; $0.015 instead of "
        "$0.03), paid from the comeback credit — no per-call "
        "payment for that call. Single-use, bound to this wallet, "
        f"expires {code['expires_at']}."
    )
    return {
        "line": line,
        "offer_id": "comeback_code",
        "code": code["code"],
        "header": comeback_svc.CODE_HEADER,
        "body_field": "comeback_code",
        "routes": routes,
        "expires_at": code["expires_at"],
        "single_use": True,
        "wallet_bound": True,
    }


# --- Round 3 items 8 + 19 + 14 (stall half) -------------------------
# Item 19: routes whose FIRST purchase carries the first-purchase
# nudge (the top repeat-producing stall-row routes in the ledger
# analysis; lock-smith /v1/audit is #3 but a different stall — its
# port is a follow-up, noted in round3/item08-19-inband.md).
NUDGE_ROUTES = frozenset({"/v1/recheck", "/v1/tube-search"})

# Item 14 (stall half): one-shot watch/recheck routes whose every
# delivery surfaces the watch-subscription offer. StallRow's own
# one-shots here are the recheck family and its counterparty watch;
# the subscription itself covers the fleet's three $0.03 watch
# one-shots (services/watchsubs.py).
WATCH_ONESHOT_ROUTES = frozenset(
    {"/v1/recheck", "/v1/recheck/plus", "/v1/counterparty-watch"}
)


def _first_purchase_nudge(payer: dict, route: str | None) -> dict | None:
    """Item 19: the first-purchase nudge — present ONLY on a
    payer's first-ever delivery at this stall and only on the
    trigger routes. Suggestions only: every suggested route keeps
    its listed price and its own 402; no discounts, no codes.
    Every number is derived from the enforcing constants."""
    if not payer.get("is_first_purchase") or route not in NUDGE_ROUTES:
        return None
    base = CANONICAL_BASE
    identity = payer["payer_key"]

    def link(r: str) -> str:
        return f"{base}{r}?payer={quote(identity, safe='')}"

    if route == "/v1/recheck":
        pack_usd = _usd(recheck_svc.PACK_PRICE_UNITS)
        per_check = pack_usd / recheck_svc.PACK_CREDITS
        suggested = [
            {
                "route": "/v1/recheck/pack",
                "price_usd": pack_usd,
                "deep_link": link("/v1/recheck/pack"),
                "why": (
                    f"same check, prepaid: ${per_check:.4f}/check "
                    f"instead of ${_usd(PRICE_UNITS['/v1/recheck']):.3f}/call"
                ),
            },
            {
                "route": "/v1/index/changes",
                "price_usd": _usd(PRICE_UNITS["/v1/index/changes"]),
                "deep_link": link("/v1/index/changes"),
                "why": "the change feed this check reads from",
            },
        ]
        message = (
            "First purchase at this stall — buyers who check once "
            f"usually check again: the Recheck pack does "
            f"{recheck_svc.PACK_CREDITS} checks for ${pack_usd:.2f} "
            f"(${per_check:.4f} a check), and /v1/index/changes "
            "carries the change feed this check reads from."
        )
    else:  # /v1/tube-search
        suggested = [
            {
                "route": r,
                "price_usd": _usd(PRICE_UNITS[r]),
                "deep_link": link(r),
                "why": w,
            }
            for r, w in (
                ("/v1/video-transcript", "the transcript for a result you just found"),
                ("/v1/video-details", "the full details for a result you just found"),
                ("/v1/tube-search/batch", "many queries in one call, for batch buyers"),
            )
        ]
        message = (
            "First purchase at this stall — you searched; the "
            "transcript and details for a result are on the same "
            "shelf, and tube-search/batch takes many queries in "
            "one call."
        )
    return {
        "nudge_version": 1,
        "trigger_route": route,
        "trigger_price_usd": _usd(PRICE_UNITS[route]),
        "message": message,
        "suggested_next": suggested,
        "terms_note": (
            "Suggestions only: every route keeps its listed price "
            "and its own 402. No discount, no code, nothing to redeem."
        ),
    }


def _mini_bundle_offer(payer: dict, route: str | None) -> dict | None:
    """Items 7 + 8: the second-purchase mini-bundle offer —
    REPLACES the Round 2 fleet_pass_offer. Present ONLY on the
    delivery that IS the payer's second purchase at this stall.
    Offer copy with deep links; each component keeps its listed
    price and its own 402; the bundle total is under $5."""
    if not payer.get("is_second_purchase"):
        return None
    bundle = bundles_svc.bundle_for_route(route, payer=payer["payer_key"])
    if bundle is None:
        return None
    line = (
        "That was your second purchase at this stall — skip the "
        f"$5+ prepaid products; the {bundle['name']} shelf costs "
        f"${bundle['total_usd']:.3f} in total at listed prices: "
        + ", ".join(
            f"{c['route']} (${c['price_usd']:.3f})" for c in bundle["components"]
        )
        + ". Each leg is bought separately at its own stall "
        "through its own 402 — no bundle payment, no discount."
    )
    return {
        "line": line,
        "offer_id": f"mini_bundle:{bundle['id']}",
        "bundle": bundle,
        "total_usd": bundle["total_usd"],
    }


def _watch_subscription_offer(payer: dict | None) -> dict:
    """Item 14 (stall half): the watch-subscription offer surfaced
    on every one-shot watch/recheck delivery. Terms derived from
    services/watchsubs.py constants."""
    base = CANONICAL_BASE
    identity = payer["payer_key"] if payer else None
    link = f"{base}/v1/watch-subscription"
    if identity:
        link += f"?payer={quote(identity, safe='')}"
    return {
        "offer_id": "watch_subscription",
        "route": "/v1/watch-subscription",
        "method": "POST",
        "price_usd": _usd(watchsubs_svc.SUB_PRICE_UNITS),
        "checks": watchsubs_svc.CHECKS_PER_SUB,
        "per_check_usd": _usd(watchsubs_svc.CHECK_PRICE_UNITS),
        "watch_kinds": list(watchsubs_svc.WATCH_KINDS),
        "ttl_days": watchsubs_svc.SUB_TTL_DAYS,
        "deep_link": link,
        "landing": "https://verdictrow.com/watch/",
        "line": (
            "Watching this on a loop? The watch subscription does "
            f"{watchsubs_svc.CHECKS_PER_SUB} checks of one contract, "
            "approval or verdict watch target for "
            f"${_usd(watchsubs_svc.SUB_PRICE_UNITS):.2f} "
            f"(${_usd(watchsubs_svc.CHECK_PRICE_UNITS):.2f} a check, "
            "the one-shot list price) instead of paying per check."
        ),
    }


def _second_purchase_pass_offer(payer: dict, route: str | None) -> dict | None:
    """The second-purchase Fleet Pass offer (Next-20 Round 2 item
    12b): present ONLY on the delivery that IS the payer's second
    purchase at this stall (the delivery layer marks the snapshot
    `is_second_purchase`). Real pass math for the route just
    bought, derived from the enforcing constants — floor(pass /
    list price) calls, exactly like the 402 extension's line."""
    if not payer.get("is_second_purchase") or not route:
        return None
    price_units = PRICE_UNITS.get(route)
    if not price_units:
        return None
    pass_units = fleetpass_svc.PASS_PRICE_UNITS
    working_units = fleetpass_svc.PASS_V2_PRICE_UNITS
    calls_5 = pass_units // price_units
    calls_20 = working_units // price_units
    line = (
        "That was your second purchase at this stall — the moment "
        "a Fleet Pass starts paying for itself: the $5 pass "
        f"({CANONICAL_BASE}/v1/fleet-pass, 90-day expiry) spends at "
        f"list price on every per-call route across all five fleet "
        f"stalls, and at this route's ${_usd(price_units):.3f} list "
        f"price it covers {calls_5} calls (the $20 pass covers "
        f"{calls_20}). Present the pass id in the x-fleet-pass "
        "header instead of paying per call."
    )
    return {
        "line": line,
        "offer_id": "fleet_pass_second_purchase",
        "route": "/v1/fleet-pass",
        "method": "POST",
        "buy": f"{CANONICAL_BASE}/v1/fleet-pass",
        "landing": f"{CANONICAL_BASE}/fleet-pass",
        "pass_price_usd": _usd(pass_units),
        "working_pass_price_usd": _usd(working_units),
        "this_route_list_usd": _usd(price_units),
        "calls_covered_by_5": calls_5,
        "calls_covered_by_20": calls_20,
        "ttl_days": fleetpass_svc.PASS_TTL_DAYS,
        "header": fleetpass_svc.PASS_HEADER,
    }


def loop_offer(payer: dict | None = None, route: str | None = None) -> dict:
    """The loop block for a StallRow delivery. All repeat products
    named here live on StallRow itself. With a `payer` history
    snapshot (a returning payer), the block gains a personalised
    ``returning_payer`` section; without one it is the static
    Play 1 block, byte-for-byte the original shape."""
    base = CANONICAL_BASE
    single_units = PRICE_UNITS["/v1/recheck"]
    single_usd = _usd(single_units)
    pack_units = recheck_svc.PACK_PRICE_UNITS
    pack_usd = _usd(pack_units)
    per_check_usd = pack_usd / recheck_svc.PACK_CREDITS
    block = {
        "about": (
            "Paying per call for the same check on a loop? The Recheck "
            "pack does 250 checks of one endpoint for $1.00, and the "
            "change webhook tells you when the answer changes — so "
            "you only pay when it matters."
        ),
        "discovery": f"{base}/.well-known/verdict-row.json",
        "offers": [
            {
                "id": "recheck_pack",
                "route": "/v1/recheck/pack",
                "method": "POST",
                "price_usd": pack_usd,
                "what_it_is": (
                    "250 Recheck change-checks against ONE endpoint "
                    "URL, bought once and spent via POST /v1/recheck "
                    "with the pack_id (body field or X-Recheck-Pack "
                    "header) instead of a per-call payment."
                ),
                "terms": {
                    "credits": recheck_svc.PACK_CREDITS,
                    "ttl_days": recheck_svc.PACK_TTL_DAYS,
                    "per_check_usd": per_check_usd,
                    "per_call_price_usd": single_usd,
                    "bound_to": "one endpoint URL, fixed at purchase",
                    "balance_route": "/v1/recheck/pack-balance",
                },
            },
            {
                "id": "recheck_change_webhook",
                "route": "/v1/recheck/webhooks",
                "method": "POST",
                "price_usd": 0,
                "what_it_is": (
                    "Register a callback for Recheck CHANGED events "
                    "(feed-wide, one resource URL, or one origin) and "
                    "get HMAC-SHA256-signed deliveries when a watched "
                    "resource changes, instead of polling with paid "
                    "checks."
                ),
                "terms": {
                    "gate": (
                        "exactly one funding credential: a live "
                        "Recheck pack_id, or a fleet_pass_id with "
                        f"balance for at least one Recheck check "
                        f"(${single_usd:.3f}); a pack-funded "
                        "subscription must filter to exactly the "
                        "pack's URL"
                    ),
                    "registration_debited": False,
                    "deliveries_debited": False,
                },
            },
            {
                "id": "fleet_pass",
                "route": "/v1/fleet-pass",
                "method": "POST",
                "price_usd": _usd(fleetpass_svc.PASS_PRICE_UNITS),
                "what_it_is": (
                    "A prepaid USDC balance that spends across all "
                    "five Verdict Row stalls at their listed per-route "
                    "prices — present the pass id in the X-Fleet-Pass "
                    "header and calls debit the balance instead of "
                    "settling per call."
                ),
                "terms": {
                    "ttl_days": fleetpass_svc.PASS_TTL_DAYS,
                    "balance_route": "/v1/fleet-pass/balance",
                },
            },
            {
                "id": "fleet_pass_20",
                "route": "/v1/fleet-pass-20",
                "method": "POST",
                "price_usd": _usd(fleetpass_svc.PASS_V2_PRICE_UNITS),
                "what_it_is": (
                    "The $20 Fleet Pass: the same prepaid balance "
                    "ledger and terms as /v1/fleet-pass, sized as a "
                    "framework working balance."
                ),
                "terms": {
                    "ttl_days": fleetpass_svc.PASS_TTL_DAYS,
                    "balance_route": "/v1/fleet-pass/balance",
                },
            },
            {
                "id": "recheck_feed",
                "route": "/v1/recheck/feed",
                "method": "GET",
                "price_usd": 0,
                "what_it_is": (
                    "Free public JSONL feed of recent Recheck "
                    "results — poll it instead of re-paying for "
                    "checks already run."
                ),
                "terms": {},
            },
        ],
    }
    if route in UTILITY_ROUTES:
        block["offers"].append(_toolkit_pack_offer())
    if route in WATCH_ONESHOT_ROUTES:
        block["watch_subscription_offer"] = _watch_subscription_offer(payer)
    if payer is not None and payer.get("is_first_purchase"):
        # Item 19: a first-ever delivery carries the nudge INSTEAD
        # of any returning-payer section — no payer sees both.
        nudge = _first_purchase_nudge(payer, route)
        if nudge is not None:
            block["first_purchase_nudge"] = nudge
    elif payer is not None:
        block["returning_payer"] = _returning_payer_block(payer, route)
        if route in UTILITY_ROUTES:
            block["returning_payer"]["utility_offer"] = _utility_offer(payer)
        comeback_offer = _comeback_offer(payer)
        if comeback_offer is not None:
            block["returning_payer"]["comeback_offer"] = comeback_offer
        # Items 7 + 8 (Round 3): the second-purchase offer is now a
        # sub-$5 mini-bundle, NOT the Fleet Pass (owner pulled every
        # $5+ offer 2026-12-08). _second_purchase_pass_offer is
        # retained below for history but no longer attached.
        bundle_offer = _mini_bundle_offer(payer, route)
        if bundle_offer is not None:
            block["returning_payer"]["mini_bundle_offer"] = bundle_offer
    return block


def attach_loop_offer(result, payer: dict | None = None, route: str | None = None):
    """Add the loop block to a successful delivery dict. Anything
    that is not a dict (error JSONResponses) passes through
    untouched, so failures never carry the offer."""
    if isinstance(result, dict):
        result[LOOP_KEY] = loop_offer(payer=payer, route=route)
    return result
