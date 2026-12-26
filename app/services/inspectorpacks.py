"""Inspector packs (2026-12-25, inspector-wholesale items 1 + 2).

The fleet's paying traffic is inspectors, catalogues and probes
re-checking endpoints and wallets every day, one $0.03 single at a
time. These two routes sell that same work wholesale, in one call:

  POST /v1/inspector-daily-pack  $0.99 — a full sweep for one
      target: fleet-check (the target endpoint) + ListSmith grade
      (the target listing) + Token Verdict verdict (token/wallet) +
      wallet snapshot + allowance audit + receipt-verify (when a
      tx_hash is supplied). The six legs bought singly on the row
      and its siblings total $0.092 of list price (fleet-check
      $0.03 + grade $0.03 + verdict $0.02 + snapshot $0.005 +
      allowance $0.005 + receipt-verify $0.002, verified against
      the live price catalog 2026-12-25) and six separate
      payments; the pack is one payment, one report — a
      convenience bundle priced above the singles total, not a
      discount.
  POST /v1/morning-digest       $0.25 — one wallet's morning
      checkup: Token Verdict verdict + wallet snapshot + allowance
      audit + ListSmith grade-wallet (via ListSmith's fleet-internal
      grade-wallet path, added alongside this route).

Leg semantics are the fleet's pack semantics (Orchestrate / Watch
Pack): a leg whose input was not supplied is marked "skipped" with
the reason, a failed leg is marked "failed" with its reason and the
other legs still deliver, and only a total failure — every supplied
leg failed — raises UpstreamError, so the paid call 502s unsettled.
A call supplying no leg input at all is refused (ValueError -> 422)
before any engine runs.

Sibling legs ride the secret-gated fleet-internal paths
(FLEET_INTERNAL_SECRET, the Orchestrate mechanism): Token Verdict
POST /v1/internal/verdict {address, chain} and ListSmith
POST /v1/internal/grade {resource_url}. StallRow legs run
in-process through their own services (fleetcheck, reads,
receipts). Every delivered pack/digest carries a delivery receipt
from services/deliveryreceipt — signed when the stall env carries
DELIVERY_RECEIPT_SIGNING_KEY, honestly unsigned until then.
"""

from __future__ import annotations

import asyncio
import os

import httpx

from ..rpc import UpstreamError, is_address
from . import deliveryreceipt as receipt_svc
from . import fleetcheck as fleetcheck_svc
from . import reads as reads_svc
from . import receipts as receipts_svc

LEG_TIMEOUT_S = 60.0
DAILY_PACK_PRICE_UNITS = 990_000  # $0.99 — mirrors config._PRICE_CATALOG
DIGEST_PRICE_UNITS = 250_000  # $0.25 — mirrors config._PRICE_CATALOG

_DEFAULT_BASES = {
    "token_verdict": "https://token-verdict-production.up.railway.app",
    "listsmith": "https://list-smith-production.up.railway.app",
}

_ENV_KEYS = {
    "token_verdict": "INSPECTORPACK_TOKEN_VERDICT_URL",
    "listsmith": "INSPECTORPACK_LISTSMITH_URL",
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
    """One fleet-internal engine call. Any failure is data
    (status "failed" + reason), never an exception."""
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


async def _local_leg(coro) -> dict:
    try:
        result = await coro
    except Exception as e:  # noqa: BLE001 — a dead leg is data
        return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
    return {"status": "ok", "result": result}


def _finish(
    *,
    pack: str,
    price_units: int,
    route: str,
    pay_to: str,
    inputs: dict,
    legs: dict,
    note: str,
) -> dict:
    supplied = [n for n, leg in legs.items() if leg["status"] != "skipped"]
    ok = [n for n, leg in legs.items() if leg["status"] == "ok"]
    if supplied and not ok:
        raise UpstreamError(
            "every supplied leg failed: "
            + "; ".join(
                f"{n}: {legs[n].get('error', 'unknown')}" for n in supplied
            )
        )
    out = {
        "pack": pack,
        "price_units": price_units,
        **inputs,
        "legs": legs,
        "legs_ok": len(ok),
        "legs_failed": len(
            [n for n, leg in legs.items() if leg["status"] == "failed"]
        ),
        "legs_skipped": len(
            [n for n, leg in legs.items() if leg["status"] == "skipped"]
        ),
        "note": note,
    }
    out["delivery_receipt"] = receipt_svc.issue_receipt(
        route=route, price_units=price_units, pay_to=pay_to, result=out
    )
    return out


async def run_daily_pack(
    client: httpx.AsyncClient,
    *,
    rpc,
    scout,
    pay_to: str,
    endpoint_url: str | None = None,
    wallet_address: str | None = None,
    token_address: str | None = None,
    chain: str | None = None,
    tx_hash: str | None = None,
    listing_url: str | None = None,
    secret: str | None = None,
) -> dict:
    """The $0.99 full sweep. Raises ValueError for malformed or
    empty input (422, unsettled) and UpstreamError on total failure
    (502, unsettled)."""
    endpoint = (endpoint_url or "").strip() or None
    wallet = (wallet_address or "").strip() or None
    token = (token_address or "").strip() or None
    tx = (tx_hash or "").strip() or None
    listing = (listing_url or "").strip() or endpoint
    chain_v = (chain or "base").strip().lower() or "base"

    for field, value in (
        ("wallet_address", wallet),
        ("token_address", token),
    ):
        if value is not None and not is_address(value):
            raise ValueError(f"{field} must be a 0x EVM address")
    if chain_v not in VERDICT_CHAINS:
        raise ValueError(f"chain must be one of {', '.join(VERDICT_CHAINS)}")
    if tx is not None and not receipts_svc._TX_HASH_RE.match(tx):
        raise ValueError("tx_hash must be a 0x-prefixed 64-hex transaction hash")
    if endpoint is None and wallet is None and token is None and tx is None:
        raise ValueError(
            "supply at least one of endpoint_url (fleet-check + grade), "
            "wallet_address (snapshot + allowance), token_address "
            "(verdict), or tx_hash (receipt-verify)"
        )
    if secret is None:
        secret = _fleet_secret()

    async def fleet_check_leg() -> dict:
        if endpoint is None:
            return _skipped("no endpoint_url supplied")
        try:
            definition = await fleetcheck_svc.validate_definition(
                [endpoint], None
            )
        except ValueError as e:
            return {"status": "failed", "error": f"ValueError: {e}"[:200]}
        return await _local_leg(fleetcheck_svc.sweep(client, definition))

    async def grade_leg() -> dict:
        if listing is None:
            return _skipped("no endpoint_url or listing_url supplied")
        return await _sibling_leg(
            client, secret, "listsmith", "/v1/internal/grade",
            {"resource_url": listing},
        )

    async def verdict_leg() -> dict:
        target = token or wallet
        if target is None:
            return _skipped("no token_address or wallet_address supplied")
        return await _sibling_leg(
            client, secret, "token_verdict", "/v1/internal/verdict",
            {"address": target, "chain": chain_v},
        )

    async def snapshot_leg() -> dict:
        if wallet is None:
            return _skipped("no wallet_address supplied")
        return await _local_leg(reads_svc.wallet_snapshot(client, rpc, scout, wallet))

    async def allowance_leg() -> dict:
        if wallet is None:
            return _skipped("no wallet_address supplied")
        return await _local_leg(reads_svc.allowance_audit(client, rpc, scout, wallet))

    async def receipt_leg() -> dict:
        if tx is None:
            return _skipped("no tx_hash supplied")
        return await _local_leg(
            receipts_svc.verify_receipt(
                client, rpc, tx_hash=tx, fleet_pay_to=pay_to
            )
        )

    names = (
        "fleet_check", "grade", "verdict", "snapshot", "allowance",
        "receipt_verify",
    )
    results = await asyncio.gather(
        fleet_check_leg(), grade_leg(), verdict_leg(), snapshot_leg(),
        allowance_leg(), receipt_leg(),
    )
    legs = dict(zip(names, results))
    return _finish(
        pack="inspector-daily-pack",
        price_units=DAILY_PACK_PRICE_UNITS,
        route="/v1/inspector-daily-pack",
        pay_to=pay_to,
        inputs={
            "endpoint_url": endpoint,
            "wallet_address": wallet,
            "token_address": token,
            "chain": chain_v,
            "tx_hash": tx,
            "listing_url": listing,
        },
        legs=legs,
        note=(
            "One call, the fleet's full inspector sweep: fleet-check "
            "on the endpoint, ListSmith grade on the listing, Token "
            "Verdict on the token/wallet, plus StallRow's wallet "
            "snapshot, allowance audit and receipt-verify in-process "
            "— the same engines as the one-shots. A leg whose input "
            "was not supplied is marked skipped; a failed leg is "
            "marked failed with its reason and the other legs still "
            "deliver."
        ),
    )


async def run_morning_digest(
    client: httpx.AsyncClient,
    *,
    rpc,
    scout,
    pay_to: str,
    wallet_address: str,
    token_address: str | None = None,
    chain: str | None = None,
    listing_url: str | None = None,
    secret: str | None = None,
) -> dict:
    """The $0.25 morning checkup for one wallet: verdict +
    snapshot + allowance + grade-wallet. wallet_address is required
    (ValueError -> 422 when missing/malformed). listing_url is
    accepted for forward compatibility and echoed, not required."""
    wallet = (wallet_address or "").strip()
    if not wallet or not is_address(wallet):
        raise ValueError("wallet_address must be a 0x EVM address")
    token = (token_address or "").strip() or None
    if token is not None and not is_address(token):
        raise ValueError("token_address must be a 0x EVM address")
    listing = (listing_url or "").strip() or None
    chain_v = (chain or "base").strip().lower() or "base"
    if chain_v not in VERDICT_CHAINS:
        raise ValueError(f"chain must be one of {', '.join(VERDICT_CHAINS)}")
    if secret is None:
        secret = _fleet_secret()

    async def verdict_leg() -> dict:
        return await _sibling_leg(
            client, secret, "token_verdict", "/v1/internal/verdict",
            {"address": token or wallet, "chain": chain_v},
        )

    async def grade_leg() -> dict:
        # ListSmith's grade-wallet engine on the wallet itself, via
        # its fleet-internal path (added alongside this route).
        return await _sibling_leg(
            client, secret, "listsmith", "/v1/internal/grade-wallet",
            {"address": wallet},
        )

    names = ("verdict", "snapshot", "allowance", "grade")
    results = await asyncio.gather(
        verdict_leg(),
        _local_leg(reads_svc.wallet_snapshot(client, rpc, scout, wallet)),
        _local_leg(reads_svc.allowance_audit(client, rpc, scout, wallet)),
        grade_leg(),
    )
    legs = dict(zip(names, results))
    return _finish(
        pack="morning-digest",
        price_units=DIGEST_PRICE_UNITS,
        route="/v1/morning-digest",
        pay_to=pay_to,
        inputs={
            "wallet_address": wallet,
            "token_address": token,
            "chain": chain_v,
            "listing_url": listing,
        },
        legs=legs,
        note=(
            "One wallet's morning checkup in one call: Token Verdict "
            "verdict, StallRow wallet snapshot and allowance audit, "
            "and ListSmith grade-wallet — the same engines as the "
            "one-shots, at one flat $0.25 instead of four separate "
            "payments."
        ),
    )
