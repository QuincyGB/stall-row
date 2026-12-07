"""Comeback pricing: the repeat-buyer radar's win-back, in-band
(Next-20 Round 2, item 12).

The fleet's repeat-buyer radar (fleet-checker/repeat_buyer_radar.py)
flags two moments per external wallet: the SECOND purchase, and the
QUIET buyer — a previously active buyer whose last purchase is 14+
days ago. There is no outbound channel to those wallets (no inbox,
no webhook of theirs), so both follow-throughs ride the surfaces the
wallet already reads: the 402 challenge extensions and the paid
delivery's own ``verdict_row_loop`` block. This module owns the
comeback half; the second-purchase Fleet Pass offer lives in
services/loop_offer.py + discovery.fleet_pass_extension.

THE DISCOUNT, AND WHY IT IS SHAPED THIS WAY
-------------------------------------------
The x402 payment middleware builds every route's challenge from a
STATIC RouteConfig (one accepts list per route, generated at
startup, before any payer is known — an unpaid request carries no
verified payment, and the payer identity exists only AFTER
settlement, in the verified payload). A genuinely per-wallet
discounted challenge amount is therefore not expressible in the
current middleware without forking the SDK's verify/settle path,
and adding a discounted accept to the public challenge would give
the discount to EVERY payer (the exact scheme verifies amount /
asset / payTo, never the payer). So the discount ships in the
fleet's established alternate-funding shape — the same
reserve-then-run credential bypass as Fleet Pass debits,
entitlement credits and pack credits:

  * ELIGIBILITY (the radar's own definitions, evaluated on this
    stall's payer memory at the wallet's RETURN delivery): the
    wallet had >= 2 settled purchases at this stall before this
    delivery AND its previous purchase is >= QUIET_DAYS (14) days
    before this one — i.e. it is exactly a radar quiet-buyer flag
    clearing by returning.
  * ISSUANCE (in-band only): that return delivery's loop block
    carries a comeback CODE, minted into the store bound to the
    wallet (128-bit CSPRNG, single-use, CODE_TTL_DAYS expiry). Only
    the returning wallet's own delivery ever shows the code.
  * REDEMPTION: the wallet presents the code (``x-comeback-code``
    header or ``comeback_code`` body field) on POST /v1/recheck or
    POST /v1/recheck/plus. The middleware spends the code BEFORE
    the handler runs (a redemption row is the delivery ledger's
    funding ref, verified like a pass debit) and refunds it when
    the handler fails — never a charge for our failure, and a
    presented-but-invalid code is a plain refusal, NEVER a silent
    fallback to a per-call charge. The redeemed call is charged at
    the COMEBACK price (50% of list, below) against the comeback
    credit the code represents: no per-call payment is taken for
    that call, and the delivery is recorded — payer memory and the
    fleet delivery ledger alike — under the bound wallet at the
    comeback price with funding="comeback", so the radar sees the
    redemption attributed to the wallet it flagged.

Prices are DERIVED from config.PRICE_UNITS (the live list), never
restated: list /v1/recheck $0.005 -> comeback $0.0025; list
/v1/recheck/plus $0.03 -> comeback $0.015 (50%, integer micro-unit
halving — both list prices are even in micro-units, so the halving
is exact).
"""

from __future__ import annotations

from ..config import PRICE_UNITS

# The radar's quiet-buyer definition (fleet-checker
# repeat_buyer_radar.py QUIET_DAYS) and the task's eligibility
# floor: a quiet flag counts for the discount only after the buyer
# has bought at least twice (the radar's second-purchase line).
QUIET_DAYS = 14
MIN_PRIOR_PURCHASES = 2

CODE_TTL_DAYS = 30
CODE_HEADER = "x-comeback-code"
CODE_PREFIX = "comeback_"

# The routes the comeback price applies to: the radar's home
# routes — Recheck is the monitoring-loop product the quiet buyers
# were buying, and its Plus tier rides along.
COMEBACK_ROUTES = ("/v1/recheck", "/v1/recheck/plus")


def list_units(route: str) -> int:
    return PRICE_UNITS[route]


def comeback_units(route: str) -> int:
    """The comeback price for a route: exactly half its list price
    in micro-units (both recheck-family list prices halve exactly)."""
    return PRICE_UNITS[route] // 2


def is_comeback_route(route: str) -> bool:
    return route in COMEBACK_ROUTES


def eligible(pre_snapshot: dict | None, now_epoch: float) -> bool:
    """Radar-quiet eligibility from a payer-history snapshot taken
    BEFORE the return delivery is recorded: >= MIN_PRIOR_PURCHASES
    lifetime purchases at this stall and the most recent one at
    least QUIET_DAYS before `now_epoch`."""
    if not pre_snapshot:
        return False
    if int(pre_snapshot.get("calls") or 0) < MIN_PRIOR_PURCHASES:
        return False
    last_seen = pre_snapshot.get("last_seen_epoch")
    if last_seen is None:
        return False
    return (now_epoch - float(last_seen)) >= QUIET_DAYS * 86_400


def extension() -> dict:
    """The `comeback` 402-challenge extension for the recheck
    family: the standing in-band signal that returning quiet buyers
    get comeback pricing, and how a code is earned and spent. Every
    figure derives from PRICE_UNITS / the constants above."""
    from .recheck import usd_exact

    routes = {
        route: {
            "list_usd": usd_exact(list_units(route)),
            "comeback_usd": usd_exact(comeback_units(route)),
        }
        for route in COMEBACK_ROUTES
    }
    line = (
        "Comeback pricing for returning repeat buyers: if this "
        "wallet has bought at this stall at least "
        f"{MIN_PRIOR_PURCHASES} times before and its last purchase "
        f"was {QUIET_DAYS}+ days ago (the fleet repeat-buyer radar's "
        "quiet-buyer flag), its return delivery carries a one-call "
        "comeback code in its own paid delivery's repeat-buyer "
        f"block. Present the code in the {CODE_HEADER} header on "
        "POST /v1/recheck or "
        "POST /v1/recheck/plus and that call is charged at the "
        "comeback price — half list ($0.0025 instead of $0.005; "
        "$0.015 instead of $0.03) — paid from the comeback credit, "
        "no per-call payment for that call. Codes are bound to the "
        f"wallet they were issued to, single-use, {CODE_TTL_DAYS}-day "
        "expiry; an invalid code is refused, never silently charged "
        "at list."
    )
    return {
        "info": {
            "description": line,
            "product": "Comeback pricing (repeat-buyer radar win-back)",
            "header": CODE_HEADER,
            "routes": routes,
            "discount": "50% of list, one call, charged to the comeback credit",
            "eligibility": (
                f">= {MIN_PRIOR_PURCHASES} prior purchases at this stall "
                f"and last purchase >= {QUIET_DAYS} days before the return"
            ),
            "issuance": (
                "the code is minted into the returning wallet's own "
                "paid delivery, in the returning-payer section of "
                "its repeat-buyer block — there is no other channel"
            ),
            "ttl_days": CODE_TTL_DAYS,
            "single_use": True,
            "wallet_bound": True,
        }
    }
