"""Orchestrate Deep: POST /v1/orchestrate/deep ($0.25).

The premium tier of Orchestrate ($0.10): every stall's check on
ONE target, returned as ONE combined answer with an overall
verdict. The legs:

  token_verdict   Token Verdict on the token (fleet-internal path,
                  exactly as Orchestrate runs it)
  route_verdict   RouteVerdict on the service URL (internal)
  locksmith       LockSmith audit of the service URL (internal)
  listsmith       ListSmith grade of the listing URL (internal)
  counterparty    the full local Counterparty Report on the
                  counterparty wallet (pay_to, defaulting to the
                  token address): wallet snapshot, dual-source
                  flag screen (OFAC + GoPlus), Index history, and
                  the named fleet legs the report itself fans out

Verdict composition is deterministic and stated in the response:
  AVOID    — the counterparty screen flags the wallet on either
             flag source, or a sibling verdict leg returns an
             avoid-class verdict;
  CAUTION  — no avoid signal, but at least one leg failed, was
             unavailable, or was not requested, so the combined
             answer is partial;
  PROCEED  — every leg delivered and none flagged.
Every reason that moved the verdict is listed. Failure semantics
match Orchestrate's: failed legs are marked, and only a TOTAL
failure (no leg delivered) raises UpstreamError so the paid call
502s unsettled.
"""

from __future__ import annotations

import asyncio
import os

import httpx

from ..blockscout import Blockscout
from ..rpc import Rpc, UpstreamError
from . import counterparty as counterparty_svc
from . import orchestrate as orchestrate_svc
from .indexfeed import IndexStore

DEEP_PRICE_UNITS = 250_000  # $0.25 — mirrors config.PRICE_UNITS

_AVOID_VERDICTS = {"AVOID", "RISKY", "DANGER", "INSECURE", "CRITICAL", "FAIL", "SCAM"}


def _leg_verdict_word(leg: dict) -> str | None:
    result = leg.get("result") if isinstance(leg, dict) else None
    if not isinstance(result, dict):
        return None
    word = result.get("verdict") or result.get("grade") or result.get("status")
    return str(word).upper() if isinstance(word, str) else None


def compose_verdict(legs: dict) -> tuple[str, list[str]]:
    """(overall_verdict, reasons) from the delivered legs."""
    reasons: list[str] = []
    avoid = False
    partial = False
    cp = legs.get("counterparty") or {}
    if cp.get("status") == "ok":
        sanctions = (
            ((cp.get("result") or {}).get("legs") or {}).get("sanctions") or {}
        ).get("result") or {}
        if sanctions.get("flagged"):
            avoid = True
            reasons.append(
                "counterparty wallet flagged by "
                + ", ".join(sanctions.get("flagged_by") or ["a flag source"])
            )
    for name in ("token_verdict", "route_verdict", "locksmith", "listsmith"):
        leg = legs.get(name) or {}
        if leg.get("status") != "ok":
            partial = True
            reasons.append(f"{name} leg {leg.get('status', 'missing')}")
            continue
        word = _leg_verdict_word(leg)
        if word in _AVOID_VERDICTS:
            avoid = True
            reasons.append(f"{name} verdict is {word}")
    if cp.get("status") != "ok":
        partial = True
        reasons.append(f"counterparty leg {cp.get('status', 'missing')}")
    if avoid:
        return "AVOID", reasons
    if partial:
        return "CAUTION", reasons or ["the combined answer is partial"]
    return "PROCEED", ["every leg delivered and no leg flagged the target"]


async def run_orchestrate_deep(
    client: httpx.AsyncClient,
    rpc: Rpc,
    scout: Blockscout,
    index_store: IndexStore,
    *,
    address: str,
    chain: str = "base",
    service_url: str,
    listing_url: str,
    pay_to: str | None = None,
    secret: str | None = None,
) -> dict:
    if secret is None:
        secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    counterparty_wallet = pay_to or address

    legs_list = await asyncio.gather(
        orchestrate_svc._leg(
            client, secret, "token_verdict", "/v1/internal/verdict",
            {"address": address, "chain": chain},
        ),
        orchestrate_svc._leg(
            client, secret, "route_verdict", "/v1/internal/check",
            {"resource_url": service_url},
        ),
        orchestrate_svc._leg(
            client, secret, "locksmith", "/v1/internal/audit",
            {"endpoint_url": service_url},
        ),
        orchestrate_svc._leg(
            client, secret, "listsmith", "/v1/internal/grade",
            {"resource_url": listing_url},
        ),
    )
    legs = dict(
        zip(("token_verdict", "route_verdict", "locksmith", "listsmith"), legs_list)
    )
    try:
        report = await counterparty_svc.run_counterparty(
            client, rpc, scout, index_store,
            pay_to=counterparty_wallet,
            token_address=address,
            chain=chain,
            service_url=service_url,
            listing_url=listing_url,
            secret=secret,
        )
        legs["counterparty"] = {"status": "ok", "result": report}
    except Exception as e:  # noqa: BLE001 — a failed leg is data
        legs["counterparty"] = {
            "status": "failed",
            "error": f"{type(e).__name__}: {e}"[:200],
        }

    ok = [n for n, leg in legs.items() if leg["status"] == "ok"]
    if not ok:
        raise UpstreamError(
            "orchestrate/deep: every leg failed ("
            + "; ".join(
                f"{n}: {legs[n].get('error', legs[n]['status'])}" for n in legs
            )
            + ")"
        )
    verdict, reasons = compose_verdict(legs)
    return {
        "tier": "deep",
        "token": {"address": address, "chain": chain},
        "service_url": service_url,
        "listing_url": listing_url,
        "counterparty_wallet": counterparty_wallet,
        "overall_verdict": verdict,
        "verdict_reasons": reasons,
        "legs_ok": ok,
        "legs_failed": [n for n in legs if n not in ok],
        "legs": legs,
        "limits": (
            "The overall verdict is a deterministic composition of "
            "the legs in this response (rules stated in the route's "
            "documentation); a leg that failed or was unavailable "
            "caps the verdict at CAUTION, and the counterparty "
            "screen's dual-source flags are read from the "
            "counterparty leg itself."
        ),
    }
