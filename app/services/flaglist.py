"""Second flagged-list source: GoPlus Security address security.

The Counterparty Report's sanctions leg historically screened ONE
source: the bundled OFAC SDN digital-currency snapshot (in-repo,
exact-match). This module adds a genuinely INDEPENDENT second
source, consulted live per screened address:

  GoPlus Security — GET https://api.gopluslabs.io/api/v1/
  address_security/{address}?chain_id=8453

Independence evidence (verified live 2026-12-05):
  * Different operator and dataset: GoPlus Labs' address-security
    dataset, whose own responses name their upstream data sources
    ("data_source": "SlowMist,BlockSec" on flagged records) — not
    the U.S. Treasury SDN list the bundled snapshot vendors.
  * Live, no paid key: the endpoint answers unauthenticated
    (code=1, "ok") for Base (chain_id 8453) and Ethereum addresses;
    e.g. 0x8576acc5c05d6ce88f4e49bf65bdf0c62f91353c answered with
    sanctioned=1 / stealing_attack=1 / blacklist_doubt=1 while the
    fleet's own payTo answered all-zero flags. No API key is used
    or required by this module.

Honesty rules, same as every other leg in this service: any
failure (timeout, non-200, error code, malformed body) returns
status "unavailable" with the reason — never a fabricated
no_match. Successful answers are cached briefly (10 minutes) so
batch reports and repeat screens do not hammer a free API.
"""

from __future__ import annotations

import time

import httpx

GOPLUS_BASE_URL = "https://api.gopluslabs.io/api/v1"
BASE_CHAIN_ID = "8453"
ETHEREUM_CHAIN_ID = "1"
SOURCE_NAME = "goplus_address_security"
SOURCE_LABEL = (
    "GoPlus Security address-security dataset (independent of the "
    "OFAC SDN list; GoPlus reports its own upstream data sources, "
    "e.g. SlowMist / BlockSec, in each record's data_source field)"
)
_TIMEOUT_S = 12.0
_CACHE_TTL_S = 600.0

# GoPlus risk flags: the record's "1" values that mean the address
# is flagged for that behaviour. contract_address / data_source are
# metadata, not risk flags, and are reported separately.
RISK_FLAGS = (
    "cybercrime",
    "money_laundering",
    "financial_crime",
    "darkweb_transactions",
    "phishing_activities",
    "stealing_attack",
    "blackmail_activities",
    "sanctioned",
    "mixer",
    "honeypot_related_address",
    "malicious_mining_activities",
    "fake_kyc",
    "fake_token",
    "gas_abuse",
    "reinit",
    "fake_standard_interface",
    "blacklist_doubt",
)

_cache: dict[str, tuple[float, dict]] = {}


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))


def _unavailable(address: str, reason: str, chain_id: str = BASE_CHAIN_ID) -> dict:
    return {
        "source": SOURCE_NAME,
        "source_label": SOURCE_LABEL,
        "source_url": f"{GOPLUS_BASE_URL}/address_security/{address}?chain_id={chain_id}",
        "status": "unavailable",
        "matched": None,
        "flags": [],
        "data_source": None,
        "is_contract": None,
        "checked_at": _now_iso(),
        "error": reason[:200],
    }


def parse_goplus(address: str, body: dict, chain_id: str = BASE_CHAIN_ID) -> dict:
    """Shape one GoPlus address_security response body into the
    report's second-source record. Pure — unit-tested offline."""
    out = _unavailable(address, "unparsed", chain_id)
    out.pop("error")
    if not isinstance(body, dict) or body.get("code") != 1 or not isinstance(
        body.get("result"), dict
    ):
        out["status"] = "unavailable"
        out["error"] = f"goplus answered code={body.get('code') if isinstance(body, dict) else '?'}"
        return out
    result = body["result"]
    flags = [name for name in RISK_FLAGS if str(result.get(name)) == "1"]
    try:
        malicious_contracts = int(result.get("number_of_malicious_contracts_created") or 0)
    except (TypeError, ValueError):
        malicious_contracts = 0
    if malicious_contracts > 0:
        flags.append("malicious_contracts_created")
    out.update(
        {
            "status": "flagged" if flags else "no_match",
            "matched": bool(flags),
            "flags": flags,
            "data_source": result.get("data_source") or None,
            "is_contract": (
                True if str(result.get("contract_address")) == "1"
                else False if str(result.get("contract_address")) == "0"
                else None
            ),
            "checked_at": _now_iso(),
        }
    )
    return out


async def address_check(
    client: httpx.AsyncClient, address: str, *, chain_id: str = BASE_CHAIN_ID
) -> dict:
    """Screen one address against GoPlus. Never raises: every
    failure is an "unavailable" record with the reason."""
    key = f"{chain_id}:{address.lower()}"
    hit = _cache.get(key)
    if hit is not None and time.time() - hit[0] < _CACHE_TTL_S:
        return hit[1]
    url = f"{GOPLUS_BASE_URL}/address_security/{address}"
    try:
        resp = await client.get(
            url, params={"chain_id": chain_id}, timeout=_TIMEOUT_S
        )
    except Exception as e:  # noqa: BLE001 — an unreachable source is data
        return _unavailable(address, f"{type(e).__name__}: {e}", chain_id)
    if resp.status_code != 200:
        return _unavailable(address, f"goplus returned HTTP {resp.status_code}", chain_id)
    try:
        body = resp.json()
    except ValueError:
        return _unavailable(address, "goplus returned non-JSON", chain_id)
    out = parse_goplus(address, body, chain_id)
    if out["status"] != "unavailable":
        _cache[key] = (time.time(), out)
    return out
