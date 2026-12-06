"""Recheck Plus: POST /v1/recheck/plus ($0.03).

One tier above Recheck ($0.005): everything a Recheck call does —
probe the target WITHOUT paying it and diff its fingerprint against
the watch's stored state (BASELINE / UNCHANGED / CHANGED) — PLUS a
funding-source trace for the wallet behind the target.

The trace's wallet is the target's own payTo, read from the check's
own fingerprint (an x402 fingerprint carries the challenge's payTo
verbatim). The trace itself reuses the counterparty deep profile
(counterparty_deep.profile_snapshot — the same Blockscout transfer
sample the deep Counterparty Report reads): the wallet's first
activity, and its major inbound sources in the sample — the first
funders and largest senders — each cited with both flag sources
(OFAC exact-match, GoPlus live). A web-page target has no payTo:
the trace answers "not_applicable" and says why — the check itself
still delivers in full. A trace that cannot be read answers
"unavailable" with the reason; it never fabricates funders.
"""

from __future__ import annotations

import httpx

from ..blockscout import Blockscout
from ..rpc import Rpc
from . import counterparty_deep
from . import recheck as recheck_svc
from .indexfeed import IndexStore

PLUS_PRICE_UNITS = 30_000  # $0.03 — mirrors config.PRICE_UNITS
TOP_FUNDERS = 5


async def funding_trace(
    client: httpx.AsyncClient,
    rpc: Rpc,
    scout: Blockscout,
    index_store: IndexStore,
    wallet: str,
) -> dict:
    """Where this wallet's funds came from, from the deep profile's
    sampled inbound transfers: first funders (earliest in sample)
    and major inbound sources (largest sampled volume first)."""
    try:
        profile = await counterparty_deep.profile_snapshot(
            client, rpc, scout, index_store, wallet
        )
    except Exception as e:  # noqa: BLE001 — a failed trace is data
        return {
            "status": "unavailable",
            "wallet": wallet,
            "error": f"{type(e).__name__}: {e}"[:200],
        }
    sources = profile.get("funding_sources") or []

    def _volume(f: dict) -> int:
        total = 0
        for raw in (f.get("volumes_raw_by_token") or {}).values():
            try:
                total += int(raw)
            except (TypeError, ValueError):
                pass
        return total

    major = sorted(sources, key=_volume, reverse=True)[:TOP_FUNDERS]
    return {
        "status": "ok",
        "wallet": wallet,
        "first_activity": profile.get("first_activity"),
        "last_activity": profile.get("last_activity"),
        "wallet_age_days": profile.get("wallet_age_days"),
        "first_funders": sources[:TOP_FUNDERS],
        "major_inbound_sources": major,
        "funding_source_count_in_sample": len(sources),
        "coverage": profile.get("coverage"),
        "limits": (
            "Funding sources are the senders of incoming transfers "
            "in the deep profile's sampled window (the newest "
            f"{counterparty_deep.TRANSFER_SAMPLE_LIMIT} ERC-20 "
            "transfers Blockscout returns, stated in coverage) — "
            "the first funders OF THAT SAMPLE, not a full-history "
            "trace. Volumes are raw token units per token symbol."
        ),
    }


async def run_recheck_plus(
    client: httpx.AsyncClient,
    rpc: Rpc,
    scout: Blockscout,
    store: recheck_svc.WatchStore,
    index_store: IndexStore,
    url: str,
    watch_id: str | None = None,
) -> dict:
    """One Recheck plus its funding-source trace. The check runs
    first and is recorded exactly as a plain Recheck (same watch
    store, same baseline) — Plus is a read tier above it, not a
    separate watch."""
    result = await recheck_svc.recheck(
        client, store, url, watch_id, index_store=index_store
    )
    fingerprint = result.get("current") or {}
    pay_to = fingerprint.get("payTo")
    if result.get("kind") != "x402" or not pay_to:
        trace = {
            "status": "not_applicable",
            "wallet": None,
            "reason": (
                "This target's fingerprint carries no payTo (it is "
                "not an x402 resource), so there is no wallet to "
                "trace funding for."
            ),
        }
    else:
        trace = await funding_trace(client, rpc, scout, index_store, pay_to)
    return {
        **result,
        "tier": "plus",
        "plus": {"funding_trace": trace},
    }
