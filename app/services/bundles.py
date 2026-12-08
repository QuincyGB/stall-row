"""Sub-$5 mini-bundles (Next-20 Round 3 items 7 + 8).

Owner direction 2026-12-08: every $5+ offer is pulled — "no one
will buy those". The Fleet Pass pass-first pitch is replaced by
mini-bundles: OFFER COPY with deep links to the component routes
at their normal listed prices. A bundle is NOT a product and NOT
a payment: there is no bundle price to pay, no bundle credit, no
discount — each component route keeps its own listed price and
its own 402, exactly as the nudge guardrails (Round 3 item 19)
require. The "total" below is only the sum of the components'
listed prices, so a buyer can see the whole shelf costs less
than $5 — most bundles cost less than $1.

Every price is DERIVED from the enforcing constants at call time
(stall-row routes from config.PRICE_UNITS; the one cross-stall
component — LockSmith's approval-check — from its published list
price constant here, mirroring services/watchsubs.py's CHECK price
convention), never restated inside the offer copy strings.
"""

from __future__ import annotations

from urllib.parse import quote

from ..config import PRICE_UNITS

STALLROW_BASE = "https://stall-row-production.up.railway.app"
LOCKSMITH_BASE = "https://lock-smith-production.up.railway.app"

# LockSmith POST /v1/approval-check list price ($0.03) — the
# cross-stall bundle component. LockSmith is a separate stall with
# its own config; this is its published list price (fleet registry
# + its own discovery), stated once here as the cross-stall
# constant, the same way watchsubs states the $0.03 watch price.
LOCKSMITH_APPROVAL_CHECK_UNITS = 30_000

MAX_BUNDLE_TOTAL_UNITS = 5_000_000  # hard ceiling: strictly under $5


def _usd(units: int) -> float:
    return units / 1_000_000


def _sr(route: str) -> dict:
    return {
        "stall": "stall-row",
        "route": route,
        "method": "POST",
        "price_usd": _usd(PRICE_UNITS[route]),
        "price_units": PRICE_UNITS[route],
    }


def _ls(route: str, units: int) -> dict:
    return {
        "stall": "lock-smith",
        "route": route,
        "method": "POST",
        "price_usd": _usd(units),
        "price_units": units,
    }


# Bundle definitions: component routes only — prices are filled in
# from the constants above, so a price change updates every bundle.
_BUNDLE_DEFS = [
    {
        "id": "change-watcher-starter",
        "name": "Change-Watcher Starter",
        "why": (
            "One change check, the change feed it reads from, and "
            "ten scheduled watch checks — the whole monitoring loop "
            "for one target, each leg at its listed price."
        ),
        "components": [
            _sr("/v1/recheck"),
            _sr("/v1/index/changes"),
            _sr("/v1/watch-subscription"),
        ],
    },
    {
        "id": "video-shelf",
        "name": "Video Shelf",
        "why": (
            "Search YouTube, then pull the transcript and the full "
            "details for a result — the shelf the tube-search "
            "buyers already walk, priced leg by leg."
        ),
        "components": [
            _sr("/v1/tube-search"),
            _sr("/v1/video-transcript"),
            _sr("/v1/video-details"),
        ],
    },
    {
        "id": "wallet-safety-pair",
        "name": "Wallet Safety Pair (cross-stall)",
        "why": (
            "StallRow's counterparty report on a wallet, plus "
            "LockSmith's approval check on the same wallet — the "
            "report covers who they are, the check covers what "
            "they have approved. Two stalls, two listed prices, "
            "linked not merged: each leg is bought at its own "
            "stall through its own 402."
        ),
        "components": [
            _sr("/v1/counterparty-report"),
            _ls("/v1/approval-check", LOCKSMITH_APPROVAL_CHECK_UNITS),
        ],
    },
    {
        "id": "deep-research-pair",
        "name": "Deep Research Pair",
        "why": (
            "The deep orchestration run plus the full due-diligence "
            "pack on the same target — the fleet's two heaviest "
            "one-shot reads, together still under $0.50."
        ),
        "components": [
            _sr("/v1/orchestrate/deep"),
            _sr("/v1/due-diligence-pack"),
        ],
    },
]

_BASES = {"stall-row": STALLROW_BASE, "lock-smith": LOCKSMITH_BASE}


def mini_bundles(payer: str | None = None) -> list[dict]:
    """All mini-bundles with derived totals and deep links. When a
    payer identity is known, stall-row component links carry the
    existing ?payer= pre-binding the loop block already uses."""
    out = []
    for b in _BUNDLE_DEFS:
        components = []
        for c in b["components"]:
            link = f"{_BASES[c['stall']]}{c['route']}"
            if payer and c["stall"] == "stall-row":
                link += f"?payer={quote(payer, safe='')}"
            components.append({**c, "deep_link": link, "price_units": c["price_units"]})
        total_units = sum(c["price_units"] for c in components)
        assert total_units < MAX_BUNDLE_TOTAL_UNITS, b["id"]
        out.append(
            {
                "id": b["id"],
                "name": b["name"],
                "why": b["why"],
                "components": [
                    {k: v for k, v in c.items() if k != "price_units"}
                    for c in components
                ],
                "total_usd": _usd(total_units),
                "terms_note": (
                    "Offer copy only: there is no bundle payment and "
                    "no discount. Each component route charges its "
                    "own listed price through its own 402."
                ),
            }
        )
    return out


def bundle_for_route(route: str | None, payer: str | None = None) -> dict | None:
    """The bundle to offer a returning payer, chosen by the route
    they just bought: the bundle that contains that route (the
    change-watcher bundle for the recheck/watch shelf, the video
    bundle for the utility shelf, the research pair for deep
    routes), else the first bundle as the shelf default."""
    bundles = mini_bundles(payer=payer)
    if route:
        for b in bundles:
            if any(c["route"] == route for c in b["components"]):
                return b
    return bundles[0] if bundles else None
