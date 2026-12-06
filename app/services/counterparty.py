"""Counterparty Report: POST /v1/counterparty-report ($1.00).

One call about one seller, assembled from the legs that apply —
local legs read this service's own stores and chain reads; remote
legs reuse Orchestrate's fleet-internal fan-out (FLEET_INTERNAL_SECRET
header, never in discovery):

  wallet     — StallRow wallet snapshot of the payTo (local): ETH
               balance, top token holdings, activity window, nonce.
  sanctions  — the bundled OFAC SDN exact-match screen (local).
  index      — Verdict Index history for the payTo (local store):
               first seen, listings now, rotations in/out across
               the snapshots held.
  token_verdict — Token Verdict on a token contract, ONLY when the
               buyer names one (a seller is not always a token).
  locksmith  — LockSmith audit of the seller's service endpoint,
               ONLY when a service URL is given.
  listsmith  — ListSmith grade of the seller's listing/manifest,
               ONLY when a listing URL is given.

Honesty rules, same as Orchestrate's: a leg that was not requested
says "not_requested" (never silently omitted); a leg that ran and
failed says "failed" with the reason; a local leg whose data source
is empty says "unavailable". The report delivers when at least one
substantive leg delivered (wallet, index, or any requested remote
leg); when nothing delivered, the call raises UpstreamError and
the payment does not settle. Partial reports are the normal case
and are labelled with exactly which legs are missing.
"""

from __future__ import annotations

import asyncio
import os
import time

import httpx

from ..blockscout import Blockscout
from ..rpc import Rpc, UpstreamError
from . import flaglist as flaglist_svc
from . import orchestrate as orchestrate_svc
from . import pretrade as pretrade_svc
from . import reads as reads_svc
from . import verdict as verdict_svc
from .indexfeed import IndexStore

# --- multichain extension (Next-20 #3/#4) -------------------------
# The report routes accept a `chain` selector. "base" is the original
# behaviour (Base RPC + base.blockscout.com + GoPlus chain_id 8453).
# "ethereum" reads Ethereum mainnet instead: the handler builds the
# wallet/deep legs from the Ethereum RPC + eth.blockscout.com clients
# (see app/config.py) and the sanctions leg screens GoPlus with
# chain_id 1; the bundled OFAC snapshot is chain-agnostic exact-match
# (its entries are EVM addresses, valid on both EVM chains).
# "solana" is a different builder entirely (base58 subjects, Solana
# JSON-RPC) — see services/counterparty_solana.py; it is listed here
# so the routes validate one shared vocabulary.
CHAINS: dict[str, dict] = {
    "base": {
        "chain": "base",
        "label": "Base",
        "network": "eip155:8453",
        "chain_id": 8453,
        "goplus_chain_id": flaglist_svc.BASE_CHAIN_ID,
        "family": "evm",
    },
    "ethereum": {
        "chain": "ethereum",
        "label": "Ethereum mainnet",
        "network": "eip155:1",
        "chain_id": 1,
        "goplus_chain_id": flaglist_svc.ETHEREUM_CHAIN_ID,
        "family": "evm",
    },
    "solana": {
        "chain": "solana",
        "label": "Solana mainnet",
        "network": "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp",
        "chain_id": None,
        "goplus_chain_id": None,
        "family": "solana",
    },
}

_CHAIN_ALIASES = {
    "base": "base",
    "eip155:8453": "base",
    "8453": "base",
    "ethereum": "ethereum",
    "eth": "ethereum",
    "mainnet": "ethereum",
    "eip155:1": "ethereum",
    "1": "ethereum",
    "solana": "solana",
    "sol": "solana",
    "solana:5eykt4usfv8p8njdtrepy1vzqkqzkvdp": "solana",
}


def normalize_chain(raw: str | None) -> str | None:
    """Canonical chain name for a buyer-supplied selector, or None
    when the selector names no chain this report covers. Empty /
    missing means the historical default, Base."""
    if raw is None:
        return "base"
    key = str(raw).strip().lower()
    if not key:
        return "base"
    return _CHAIN_ALIASES.get(key.replace(" ", ""))


def chain_info(chain: str) -> dict:
    return CHAINS[chain]


LIMITS = (
    "Legs marked not_requested were not asked for and were not run. "
    "Legs marked failed or unavailable delivered nothing — the rest "
    "of the report stands on its own. Index history covers only the "
    "catalog snapshots this service holds (the newest 3, refreshed "
    "about every 6 hours). Sanctions/flag screening cites TWO "
    "independent sources per screened address: the bundled OFAC SDN "
    "snapshot (exact-address match) and the GoPlus Security "
    "address-security dataset consulted live (flag-based; a source "
    "that cannot be reached reports unavailable, never no_match). "
    "This is an automated report, not a guarantee about the "
    "counterparty."
)


def dual_source_screen(ofac_raw: dict, goplus_raw: dict) -> dict:
    """The sanctions leg's result: the OFAC record's own fields
    (unchanged shape — existing readers keep working) plus BOTH
    sources cited side by side and the list of sources that
    flagged the address."""
    sources = [
        {
            "source": "ofac_sdn",
            "source_label": (
                "OFAC SDN digital-currency address list (bundled "
                "snapshot of the official Treasury SDN data)"
            ),
            "source_url": ofac_raw.get("snapshot_source"),
            "status": ofac_raw.get("status"),
            "matched": ofac_raw.get("matched"),
            "snapshot_date": ofac_raw.get("snapshot_date"),
        },
        goplus_raw,
    ]
    flagged_by = []
    if ofac_raw.get("matched"):
        flagged_by.append("ofac_sdn")
    if goplus_raw.get("matched"):
        flagged_by.append(flaglist_svc.SOURCE_NAME)
    return {
        **ofac_raw,
        "sources": sources,
        "second_source": goplus_raw,
        "flagged_by": flagged_by,
        "flagged": bool(flagged_by),
    }


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))


async def _wallet_leg(client, rpc, scout, pay_to: str) -> dict:
    try:
        result = await reads_svc.wallet_snapshot(client, rpc, scout, pay_to)
    except Exception as e:  # noqa: BLE001 — a failed leg is data, not a crash
        return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
    return {"status": "ok", "result": result}


async def run_counterparty(
    client: httpx.AsyncClient,
    rpc: Rpc,
    scout: Blockscout,
    store: IndexStore,
    *,
    pay_to: str,
    token_address: str | None = None,
    chain: str = "base",
    service_url: str | None = None,
    listing_url: str | None = None,
    resource: str | None = None,
    secret: str | None = None,
) -> dict:
    chain = normalize_chain(chain) or "base"
    info = CHAINS[chain]
    if info["family"] != "evm":
        raise ValueError(
            f"chain {chain!r} is not an EVM chain — use the Solana report builder"
        )
    # --- local legs (no network beyond the wallet leg's chain reads) ---
    # Dual-source screen (Next-20 #5): the bundled OFAC SDN snapshot
    # AND the independent GoPlus address-security dataset, cited per
    # screened address in the leg's `sources` list. The leg is
    # unavailable only when BOTH sources are. GoPlus is screened with
    # THIS chain's id (8453 Base / 1 Ethereum mainnet).
    sanctions_raw = verdict_svc.sanctions_check(pay_to)
    goplus_raw = await flaglist_svc.address_check(
        client, pay_to, chain_id=info["goplus_chain_id"]
    )
    sanctions_result = dual_source_screen(sanctions_raw, goplus_raw)
    sanctions_leg = {
        "status": (
            "unavailable"
            if sanctions_raw["status"] == "unknown"
            and goplus_raw["status"] == "unavailable"
            else "ok"
        ),
        "result": sanctions_result,
    }
    index_raw = pretrade_svc.index_history(store, pay_to, resource or listing_url)
    index_leg = {
        "status": "ok" if index_raw["status"] == "ok" else "unavailable",
        "result": index_raw,
    }

    # --- legs that run concurrently --------------------------------------
    async def _not_requested() -> dict:
        return {"status": "not_requested"}

    wallet_coro = _wallet_leg(client, rpc, scout, pay_to)
    if secret is None:
        secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    token_coro = (
        orchestrate_svc._leg(
            client, secret, "token_verdict", "/v1/internal/verdict",
            {"address": token_address, "chain": chain},
        )
        if token_address
        else _not_requested()
    )
    locksmith_coro = (
        orchestrate_svc._leg(
            client, secret, "locksmith", "/v1/internal/audit",
            {"endpoint_url": service_url},
        )
        if service_url
        else _not_requested()
    )
    listsmith_coro = (
        orchestrate_svc._leg(
            client, secret, "listsmith", "/v1/internal/grade",
            {"resource_url": listing_url},
        )
        if listing_url
        else _not_requested()
    )
    wallet_leg, token_leg, locksmith_leg, listsmith_leg = await asyncio.gather(
        wallet_coro, token_coro, locksmith_coro, listsmith_coro
    )

    legs = {
        "wallet": wallet_leg,
        "sanctions": sanctions_leg,
        "index": index_leg,
        "token_verdict": token_leg,
        "locksmith": locksmith_leg,
        "listsmith": listsmith_leg,
    }
    delivered = [
        name
        for name in ("wallet", "index", "token_verdict", "locksmith", "listsmith")
        if legs[name]["status"] == "ok"
    ]
    if not delivered:
        raise UpstreamError(
            "counterparty report: no leg delivered ("
            + "; ".join(
                f"{n}: {legs[n].get('error', legs[n]['status'])}"
                for n in ("wallet", "index", "token_verdict", "locksmith", "listsmith")
                if legs[n]["status"] != "not_requested"
            )
            + ")"
        )
    limits = LIMITS
    if chain != "base":
        limits = (
            f"Chain: {info['label']} ({info['network']}). The wallet, "
            "transfer and screening legs read Ethereum mainnet data "
            "(Ethereum RPC + eth.blockscout.com; GoPlus screened with "
            "chain_id 1); the bundled OFAC snapshot is an exact-match "
            "address list and applies to EVM addresses on any chain. "
            "The Index leg reads this service's catalog snapshots, "
            "which track x402 listings network-wide, not only Base. "
            + LIMITS
        )
    return {
        "pay_to": pay_to,
        "chain": chain,
        "network": info["network"],
        "token_address": token_address,
        "service_url": service_url,
        "listing_url": listing_url,
        "generated_at": _now_iso(),
        "legs_ok": delivered,
        "legs_failed": [
            n for n, leg in legs.items() if leg["status"] == "failed"
        ],
        "legs_unavailable": [
            n for n, leg in legs.items() if leg["status"] == "unavailable"
        ],
        "legs_not_requested": [
            n for n, leg in legs.items() if leg["status"] == "not_requested"
        ],
        "legs": legs,
        "limits": limits,
    }
