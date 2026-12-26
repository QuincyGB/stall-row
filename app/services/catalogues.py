"""Live catalogue presence: is a resource listed, per catalogue?

Shared by Preflight (/v1/preflight) and Seller Check
(/v1/seller-check). The lookups mirror the fleet's documented
verification steps (the same public endpoints RouteVerdict's
catalog module and the fleet catalogue watcher use):

  CDP Bazaar — GET https://api.cdp.coinbase.com/platform/v2/x402/
    discovery/merchant?payTo=<wallet> (public, no keys; the merchant
    endpoint is the reliable check — the /discovery/resources and
    /discovery/search filters silently ignore their params,
    cdp-sdk issue #765). A resource counts as listed when one of
    the merchant's resources matches the checked URL.
  PayAI — GET https://facilitator.payai.network/discovery/
    listing-status?resource=<url>. 404 means "no catalog row",
    i.e. not listed (PayAI catalogs only its own settlements).
  Settled — GET https://settled.tools/v1/peek?url=<url> (the free
    public peek). A record with status "live" counts as listed;
    error "not_indexed" counts as not listed; a record with a
    non-live status is a stale record, reported as not listed
    with the status named.
  x402scan — no public per-resource lookup exists (presence there
  is crawl-based, keyed to recipient pages). This module reports
  it "not_covered" rather than guessing: absence of a lookup is
  stated, never converted into "not listed".

Honesty contract (the RouteVerdict rule): a failed lookup —
network error, 5xx, unparseable body — is "unknown", NEVER
"not listed". Absence of evidence is not evidence of absence,
and this service does not fabricate zeros.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

log = logging.getLogger("stall-row.catalogues")

CDP_MERCHANT_URL = (
    "https://api.cdp.coinbase.com/platform/v2/x402/discovery/merchant"
)
PAYAI_LISTING_STATUS_URL = (
    "https://facilitator.payai.network/discovery/listing-status"
)
SETTLED_PEEK_URL = "https://settled.tools/v1/peek"

_ACTIVITY_INT_KEYS = (
    "l30DaysUniquePayers", "uniquePayers30d", "unique_payers_30d",
    "uniquePayers",
)
_CALLS_INT_KEYS = (
    "l30DaysTotalCalls", "totalCalls30d", "total_calls_30d", "totalCalls",
)
_LAST_KEYS = ("lastCalledAt", "last_called_at", "lastActivityAt", "lastActivity")


def _unknown(detail: str) -> dict:
    return {
        "status": "unknown",
        "unique_payers_30d": None,
        "total_calls_30d": None,
        "last_called_at": None,
        "detail": detail,
    }


def _first(mapping: dict, keys: tuple[str, ...]):
    for k in keys:
        if k in mapping and mapping[k] is not None:
            return mapping[k]
    return None


def _activity(entry: dict) -> dict:
    payers = _first(entry, _ACTIVITY_INT_KEYS)
    calls = _first(entry, _CALLS_INT_KEYS)
    last = _first(entry, _LAST_KEYS)
    return {
        "unique_payers_30d": int(payers) if isinstance(payers, (int, float)) else None,
        "total_calls_30d": int(calls) if isinstance(calls, (int, float)) else None,
        "last_called_at": str(last) if last is not None else None,
    }


def _norm_url(url: str) -> str:
    return url.rstrip("/").lower()


async def cdp_presence(
    client: httpx.AsyncClient, pay_to: str | None, resource_url: str
) -> dict:
    """Is resource_url cataloged in the CDP Bazaar under this payTo?"""
    if not pay_to:
        return _unknown(
            "No payTo could be parsed from the challenge, so the CDP "
            "merchant lookup cannot run."
        )
    try:
        resp = await client.get(CDP_MERCHANT_URL, params={"payTo": pay_to})
    except Exception as e:  # noqa: BLE001 — ANY lookup failure is "unknown"
        return _unknown(f"CDP merchant lookup failed: {e}")
    if resp.status_code != 200:
        return _unknown(f"CDP merchant lookup returned HTTP {resp.status_code}.")
    try:
        body = resp.json()
    except ValueError:
        return _unknown("CDP merchant lookup returned a non-JSON body.")
    resources = body.get("resources") if isinstance(body, dict) else None
    if not isinstance(resources, list):
        return _unknown("CDP merchant lookup returned an unexpected shape.")
    for entry in resources:
        if not isinstance(entry, dict):
            continue
        entry_url = entry.get("resource")
        if isinstance(entry_url, str) and _norm_url(entry_url) == _norm_url(resource_url):
            return {
                "status": "listed",
                **_activity(entry),
                "detail": "Resource found in the CDP Bazaar under its payTo wallet.",
            }
    total = (body.get("pagination") or {}).get("total")
    return {
        "status": "not_listed",
        "unique_payers_30d": None,
        "total_calls_30d": None,
        "last_called_at": None,
        "detail": (
            f"payTo wallet has {total if total is not None else len(resources)} "
            "CDP Bazaar resources; this URL is not among them."
        ),
    }


async def payai_presence(
    client: httpx.AsyncClient, resource_url: str
) -> dict:
    """Does PayAI's index hold a catalog row for resource_url?"""
    try:
        resp = await client.get(
            PAYAI_LISTING_STATUS_URL, params={"resource": resource_url}
        )
    except Exception as e:  # noqa: BLE001
        return _unknown(f"PayAI listing-status lookup failed: {e}")
    if resp.status_code == 404:
        return {
            "status": "not_listed",
            "unique_payers_30d": None,
            "total_calls_30d": None,
            "last_called_at": None,
            "detail": (
                "PayAI reports no catalog row for this resource "
                "(it catalogs only its own facilitator's settlements)."
            ),
        }
    if resp.status_code != 200:
        return _unknown(f"PayAI listing-status returned HTTP {resp.status_code}.")
    try:
        body = resp.json()
    except ValueError:
        return _unknown("PayAI listing-status returned a non-JSON body.")
    if not isinstance(body, dict):
        return _unknown("PayAI listing-status returned an unexpected shape.")
    return {
        "status": "listed",
        **_activity(body),
        "detail": "PayAI holds a catalog row for this resource.",
    }


async def settled_presence(
    client: httpx.AsyncClient, resource_url: str
) -> dict:
    """Does Settled's vetted index hold a LIVE record for the URL?

    Peek contract (the fleet catalogue watcher's, verified against
    settled.tools): {"error": "not_indexed"} when absent; otherwise
    a record carrying status / quality / last_probe_at. Only a
    "live" status counts as listed — a non-live record is stale,
    reported not_listed with the status named."""
    try:
        resp = await client.get(SETTLED_PEEK_URL, params={"url": resource_url})
    except Exception as e:  # noqa: BLE001
        return _unknown(f"Settled peek failed: {e}")
    if resp.status_code >= 500:
        return _unknown(f"Settled peek returned HTTP {resp.status_code}.")
    try:
        body = resp.json()
    except ValueError:
        return _unknown("Settled peek returned a non-JSON body.")
    if not isinstance(body, dict):
        return _unknown("Settled peek returned an unexpected shape.")
    if body.get("error") == "not_indexed":
        return {
            "status": "not_listed",
            "unique_payers_30d": None,
            "total_calls_30d": None,
            "last_called_at": None,
            "detail": "Settled's index holds no record for this resource.",
        }
    status = body.get("status")
    if status:
        listed = status == "live"
        return {
            "status": "listed" if listed else "not_listed",
            "unique_payers_30d": None,
            "total_calls_30d": None,
            "last_called_at": body.get("last_probe_at"),
            "quality": body.get("quality"),
            "detail": (
                "Settled holds a live record for this resource."
                if listed
                else f"Settled holds a record with status {status!r} "
                "(not live) — counted not listed."
            ),
        }
    return _unknown("Settled peek returned an ambiguous record.")


def x402scan_presence() -> dict:
    """x402scan has no public per-resource lookup; presence there is
    crawl-based. Reported not_covered — never guessed."""
    return {
        "status": "not_covered",
        "unique_payers_30d": None,
        "total_calls_30d": None,
        "last_called_at": None,
        "detail": (
            "x402scan publishes no public per-resource lookup "
            "(presence is crawl-based, keyed to recipient pages), "
            "so this route does not report an x402scan status."
        ),
    }


async def presence_for(
    client: httpx.AsyncClient,
    *,
    pay_to: str | None,
    resource_url: str,
) -> dict:
    """All four catalogue answers for one resource, live. The three
    real lookups run concurrently; each carries its own honesty
    contract, so one catalogue being down degrades only its own
    entry to "unknown"."""
    cdp, payai, settled = await asyncio.gather(
        cdp_presence(client, pay_to, resource_url),
        payai_presence(client, resource_url),
        settled_presence(client, resource_url),
    )
    catalogues = {
        "cdp_bazaar": cdp,
        "payai": payai,
        "settled": settled,
        "x402scan": x402scan_presence(),
    }
    listed = [
        name for name, entry in catalogues.items()
        if entry.get("status") == "listed"
    ]
    return {
        "resource": resource_url,
        "catalogues": catalogues,
        "listed_in": listed,
        "listed_count": len(listed),
        "limits": (
            "Live lookups at call time against each catalogue's own "
            "public endpoint. A failed lookup reads unknown, never "
            "not listed. x402scan is not covered (no public "
            "per-resource lookup exists)."
        ),
    }
