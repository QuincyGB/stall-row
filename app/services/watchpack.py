"""Watch Pack: POST /v1/watch-pack ($0.10) — the fleet's watch
one-shots in one call (2026-12-25). NOT a discount: the four
one-shots bought singly total $0.095, so the pack carries a
$0.005 convenience premium for one payment and one report —
published as exactly that wherever the comparison appears.

The legs are the fleet's existing watch engines, called exactly the
way the fleet's compositions already call them — the sibling legs
through the secret-gated fleet-internal paths (the mechanism
Orchestrate and Watch Subscriptions use), the two StallRow legs
in-process through their own services:

  approval_watch      <- LockSmith    POST /v1/internal/approval-watch
                         {wallet_address}            (one-shot $0.03)
  verdict_watch       <- Token Verdict POST /v1/internal/verdict-watch
                         {address, chain}            (one-shot $0.03)
  counterparty_watch  <- StallRow services/counterparty_watch.run_watch
                         on wallet_address           (one-shot $0.03)
  recheck             <- StallRow services/recheck.recheck
                         on recheck_url              (one-shot $0.005)

The four one-shots bought singly total $0.095 ($0.03 + $0.03 +
$0.03 + $0.005); the pack is one $0.10 call — a $0.005 premium
over the singles — that runs every leg whose input the buyer
supplied. A leg whose input was
not supplied is reported "skipped" with the reason, never silently
dropped; a leg whose engine fails is reported "failed" with the
reason and the other legs still deliver (the fleet's partial-report
semantics, as in Orchestrate). Only a total failure — every
supplied leg failed — raises UpstreamError, so the paid call 502s
and never settles. A call supplying NO leg input at all is refused
422 before any engine runs.
"""

from __future__ import annotations

import asyncio
import os

import httpx

from ..rpc import UpstreamError, is_address
from . import counterparty_watch as counterparty_watch_svc
from . import recheck as recheck_svc

LEG_TIMEOUT_S = 60.0
PRICE_UNITS = 100_000  # $0.10 — mirrors config._PRICE_CATALOG

_DEFAULT_BASES = {
    "locksmith": "https://lock-smith-production.up.railway.app",
    "token_verdict": "https://token-verdict-production.up.railway.app",
}

_ENV_KEYS = {
    "locksmith": "WATCHPACK_LOCKSMITH_URL",
    "token_verdict": "WATCHPACK_TOKEN_VERDICT_URL",
}

VERDICT_CHAINS = ("base", "ethereum", "solana")


def _base(name: str) -> str:
    return (os.environ.get(_ENV_KEYS[name]) or _DEFAULT_BASES[name]).rstrip("/")


def _fleet_secret() -> str:
    return os.environ.get("FLEET_INTERNAL_SECRET", "")


async def _sibling_leg(
    client: httpx.AsyncClient,
    secret: str,
    sibling: str,
    path: str,
    payload: dict,
) -> dict:
    """One fleet-internal watch engine call. Any failure is data
    (status "failed" + reason), never an exception — the pack's
    partial-report semantics."""
    if not secret:
        return {
            "status": "failed",
            "error": "fleet internal secret is not configured on this stall",
        }
    try:
        resp = await client.post(
            _base(sibling) + path,
            json=payload,
            headers={"x-fleet-internal-secret": secret},
            timeout=LEG_TIMEOUT_S,
        )
    except Exception as e:  # noqa: BLE001 — a dead leg is data, not a crash
        return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
    if resp.status_code != 200:
        return {
            "status": "failed",
            "error": f"sibling returned HTTP {resp.status_code}",
            "http_status": resp.status_code,
        }
    try:
        result = resp.json()
    except ValueError:
        return {"status": "failed", "error": "sibling returned non-JSON"}
    if not isinstance(result, dict):
        return {"status": "failed", "error": "sibling returned a non-object"}
    return {"status": "ok", "result": result}


def _skipped(reason: str) -> dict:
    return {"status": "skipped", "reason": reason}


async def run_watch_pack(
    client: httpx.AsyncClient,
    *,
    rpc,
    scout,
    index_store,
    watch_store,
    recheck_store,
    wallet_address: str | None = None,
    contract_address: str | None = None,
    token_address: str | None = None,
    chain: str | None = None,
    recheck_url: str | None = None,
    watch_id: str | None = None,
    secret: str | None = None,
) -> dict:
    """Run every supplied watch leg and combine the results.

    Raises ValueError for malformed inputs (the handler answers
    422, unsettled) and UpstreamError when every supplied leg
    failed (502, unsettled)."""
    wallet = (wallet_address or "").strip() or None
    contract = (contract_address or "").strip() or None
    token = (token_address or "").strip() or None
    url = (recheck_url or "").strip() or None
    chain_v = (chain or "base").strip().lower() or "base"

    for field, value in (
        ("wallet_address", wallet),
        ("contract_address", contract),
        ("token_address", token),
    ):
        if value is not None and not is_address(value):
            raise ValueError(f"{field} must be a 0x EVM address")
    if chain_v not in VERDICT_CHAINS:
        raise ValueError(f"chain must be one of {', '.join(VERDICT_CHAINS)}")
    if wallet is None and token is None and contract is None and url is None:
        raise ValueError(
            "supply at least one of wallet_address (approval + "
            "counterparty watch), token_address or contract_address "
            "(verdict watch), or recheck_url (recheck)"
        )
    if secret is None:
        secret = _fleet_secret()

    legs: dict[str, dict] = {}

    async def approval_leg() -> dict:
        if wallet is None:
            return _skipped("no wallet_address supplied")
        return await _sibling_leg(
            client, secret, "locksmith", "/v1/internal/approval-watch",
            {"wallet_address": wallet},
        )

    async def verdict_leg() -> dict:
        # The verdict watch target is the token contract; an explicit
        # contract_address is the same kind of target and is used
        # when no token_address was supplied.
        target = token or contract
        if target is None:
            return _skipped("no token_address (or contract_address) supplied")
        return await _sibling_leg(
            client, secret, "token_verdict", "/v1/internal/verdict-watch",
            {"address": target, "chain": chain_v},
        )

    async def counterparty_leg() -> dict:
        if wallet is None:
            return _skipped("no wallet_address supplied")
        try:
            result = await counterparty_watch_svc.run_watch(
                client, rpc, scout, index_store, watch_store, wallet
            )
        except Exception as e:  # noqa: BLE001 — a dead leg is data
            return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
        return {"status": "ok", "result": result}

    async def recheck_leg() -> dict:
        if url is None:
            return _skipped("no recheck_url supplied")
        try:
            result = await recheck_svc.recheck(
                client, recheck_store, url, watch_id, index_store=index_store
            )
        except Exception as e:  # noqa: BLE001 — a dead leg is data
            return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
        return {"status": "ok", "result": result}

    names = ("approval_watch", "verdict_watch", "counterparty_watch", "recheck")
    results = await asyncio.gather(
        approval_leg(), verdict_leg(), counterparty_leg(), recheck_leg()
    )
    legs = dict(zip(names, results))

    supplied = [n for n, leg in legs.items() if leg["status"] != "skipped"]
    ok = [n for n, leg in legs.items() if leg["status"] == "ok"]
    if supplied and not ok:
        raise UpstreamError(
            "every supplied watch leg failed: "
            + "; ".join(
                f"{n}: {legs[n].get('error', 'unknown')}" for n in supplied
            )
        )
    return {
        "pack": "watch-pack",
        "price_units": PRICE_UNITS,
        "wallet_address": wallet,
        "contract_address": contract,
        "token_address": token,
        "chain": chain_v,
        "recheck_url": url,
        "legs": legs,
        "legs_ok": len(ok),
        "legs_failed": len(
            [n for n, leg in legs.items() if leg["status"] == "failed"]
        ),
        "legs_skipped": len(
            [n for n, leg in legs.items() if leg["status"] == "skipped"]
        ),
        "note": (
            "One call, the fleet's watch engines: LockSmith "
            "approval-watch and Token Verdict verdict-watch run "
            "through the fleet-internal paths, StallRow's "
            "counterparty-watch and recheck run in-process — the "
            "same engines and baselines as the one-shots ($0.03 + "
            "$0.03 + $0.03 + $0.005 bought singly). A leg whose "
            "input was not supplied is marked skipped; a failed leg "
            "is marked failed with its reason and the other legs "
            "still deliver."
        ),
    }
