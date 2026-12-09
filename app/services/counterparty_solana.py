"""Counterparty Report, Solana mainnet (Next-20 #4).

The Solana sibling of services/counterparty.py: the same report
envelope (legs wallet / sanctions / index / token_verdict /
locksmith / listsmith, the same legs_ok / legs_failed /
legs_unavailable / legs_not_requested bookkeeping, the same
deliver-only-when-a-substantive-leg-delivered rule), built from
Solana-native reads because a Solana subject is a base58 address,
not an EVM one:

  wallet     — public Solana JSON-RPC (free, no key): SOL balance
               (getBalance), account info (getAccountInfo), SPL
               token holdings (getTokenAccountsByOwner against BOTH
               the classic Token program and Token-2022), and the
               activity window from getSignaturesForAddress.
  transfers  — (deep tier) the newest sampled transactions fetched
               parsed (getTransaction, jsonParsed); counterparties
               and funding sources are aggregated from the balance
               deltas those transactions actually moved (SOL lamport
               deltas per account key, SPL deltas per token-balance
               owner) — never from instruction guessing.
  index      — the same Verdict Index history leg the EVM report
               reads (the catalog tracks Solana-network listings
               too; its payTo matching is case-normalised for EVM,
               so a mixed-case Solana payTo may not match — stated
               in the limits).
  token_verdict / locksmith / listsmith — the same fleet-internal
               legs, when named (the token leg passes chain=solana;
               Token Verdict already reads Solana mints).

SCREENING COVERAGE, stated plainly (never papered over): the OFAC
SDN snapshot now covers Solana-format addresses — its Solana
section is extracted from the official sdn_advanced.xml (the
dedicated "Digital Currency Address - SOL" feature type), NOT from
sdn.csv, whose truncated remarks fields silently drop Solana
addresses (verified 2026-12-06: 4 Solana addresses across 3 SDN
entries). Matching is exact and case-sensitive (base58). That is
sanctions-list screening only: GoPlus Security — the live second
source on the EVM reports — still exposes no Solana
address-security endpoint (the Solana address_security path
answers 404; verified live 2026-12-05), so the GoPlus entry stays
"unavailable" and is cited as such. When the Solana snapshot
section is missing/empty the leg reports "unavailable" — it never
reports a clean screen it did not run.
"""

from __future__ import annotations

import asyncio
import os
import time
from datetime import datetime, timezone

import httpx

from ..rpc import Rpc, UpstreamError
from . import counterparty as counterparty_svc
from . import orchestrate as orchestrate_svc
from . import pretrade as pretrade_svc
from . import verdict as verdict_svc
from .indexfeed import IndexStore

TOKEN_PROGRAM = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
SIGNATURE_WINDOW = 1000
TRANSFER_SAMPLE_LIMIT = 25
_TX_CONCURRENCY = 5

LIMITS = (
    "Chain: Solana mainnet (solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp). "
    "Wallet and transfer legs read the public Solana JSON-RPC "
    "(api.mainnet-beta.solana.com — free, rate-limited), so activity "
    "and transfer coverage is sampled, as stated per leg, never "
    "enumerated in full. SCREENING: Solana addresses are screened "
    "against the bundled OFAC SDN snapshot's Solana section "
    "(extracted from the official sdn_advanced.xml; exact, "
    "case-sensitive match; see the sanctions leg for its snapshot "
    "date) — sanctions-list screening only. GoPlus Security has no "
    "Solana address-security endpoint, so no second source covers "
    "Solana; a no_match means only that the address is not on that "
    "one dated list. Index history "
    "covers only the catalog snapshots this service holds, and its "
    "payTo matching is case-normalised for EVM addresses, so a "
    "mixed-case Solana payTo may not match its catalog entries. "
    "Token symbols/names are not supplied by the Solana RPC (mints "
    "are identified by address). This is an automated report, not a "
    "guarantee about the counterparty."
)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))


def _iso_from_epoch(epoch) -> str | None:
    if not isinstance(epoch, (int, float)) or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc).isoformat()


def _lamports_to_sol(lamports: int) -> str:
    whole = lamports // 10**9
    frac = lamports % 10**9
    if frac == 0:
        return str(whole)
    return f"{whole}.{frac:09d}".rstrip("0")


def _age_days(first_activity) -> int | None:
    if not isinstance(first_activity, str) or first_activity == "unknown":
        return None
    try:
        dt = datetime.fromisoformat(first_activity.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return max(0, int((datetime.now(timezone.utc) - dt).total_seconds() // 86400))


async def _call_or_none(rpc: Rpc, method: str, params: list):
    try:
        return await rpc.call(method, params)
    except UpstreamError:
        return None


async def solana_wallet_snapshot(
    client: httpx.AsyncClient, sol_rpc: Rpc, address: str
) -> dict:
    """SOL balance + account info + SPL holdings + activity window
    from the public Solana RPC. The SOL balance is the anchor read:
    if it cannot be read the snapshot raises (the leg fails); the
    remaining reads degrade per-field to "unknown"."""
    balance_result = await sol_rpc.call("getBalance", [address])
    lamports = None
    if isinstance(balance_result, dict) and isinstance(
        balance_result.get("value"), int
    ):
        lamports = balance_result["value"]
    if lamports is None:
        raise UpstreamError("solana getBalance: unexpected shape")

    account = await _call_or_none(
        sol_rpc, "getAccountInfo", [address, {"encoding": "jsonParsed"}]
    )
    account_value = account.get("value") if isinstance(account, dict) else None

    token_list: list[dict] | None = []
    token_source = "solana-rpc"
    for program in (TOKEN_PROGRAM, TOKEN_2022_PROGRAM):
        res = await _call_or_none(
            sol_rpc,
            "getTokenAccountsByOwner",
            [address, {"programId": program}, {"encoding": "jsonParsed"}],
        )
        if not isinstance(res, dict) or not isinstance(res.get("value"), list):
            token_list = None
            token_source = "unknown"
            break
        for entry in res["value"]:
            try:
                info = entry["account"]["data"]["parsed"]["info"]
                amount = info["tokenAmount"]
                token_list.append(
                    {
                        "mint": info["mint"],
                        "token_account": entry["pubkey"],
                        "program": program,
                        "decimals": amount["decimals"],
                        "balance": amount["uiAmountString"],
                        "balance_raw": str(amount["amount"]),
                    }
                )
            except (KeyError, TypeError):
                continue
    if token_list is not None:
        token_list.sort(
            key=lambda t: int(t["balance_raw"])
            if str(t["balance_raw"]).isdigit()
            else 0,
            reverse=True,
        )

    sigs = await _call_or_none(
        sol_rpc,
        "getSignaturesForAddress",
        [address, {"limit": SIGNATURE_WINDOW}],
    )
    sig_list = sigs if isinstance(sigs, list) else None
    last_activity = (
        _iso_from_epoch(sig_list[0].get("blockTime")) if sig_list else None
    )
    window_exhausted = sig_list is not None and len(sig_list) < SIGNATURE_WINDOW
    first_activity = (
        _iso_from_epoch(sig_list[-1].get("blockTime")) if window_exhausted and sig_list else None
    )

    return {
        "address": address,
        "chain": "solana",
        "sol_balance": _lamports_to_sol(lamports),
        "sol_balance_lamports": str(lamports),
        "sol_balance_source": "solana-rpc",
        "exists": account_value is not None,
        "is_program_account": (
            bool(account_value.get("executable"))
            if isinstance(account_value, dict)
            else "unknown"
        ),
        "owner_program": (
            account_value.get("owner") if isinstance(account_value, dict) else None
        ),
        "token_balances": token_list if token_list is not None else "unknown",
        "signatures_in_window": len(sig_list) if sig_list is not None else "unknown",
        "signature_window": SIGNATURE_WINDOW,
        "signature_window_exhausted": window_exhausted,
        "first_activity": first_activity if first_activity else "unknown",
        "last_activity": last_activity if last_activity else "unknown",
        "sources": {
            "sol_balance": "solana-rpc",
            "token_balances": token_source,
            "activity_window": "solana-rpc" if sig_list is not None else "unknown",
        },
        "note": (
            "First activity is only stated when the wallet's full "
            f"signature window fits in {SIGNATURE_WINDOW} signatures; "
            "for busier wallets it is unknown rather than guessed. "
            "Token entries are identified by mint — the Solana RPC "
            "does not supply token names or symbols."
        ),
    }


def solana_screening(address: str) -> dict:
    """The sanctions leg for a Solana subject: the OFAC SDN
    snapshot's Solana section screens the address (exact,
    case-sensitive base58 match, from sdn_advanced.xml); GoPlus —
    cited with its real coverage status — has no Solana address
    endpoint and stays unavailable. The leg is "ok" when the OFAC
    Solana screen answered; it is "unavailable" only when the
    Solana snapshot section is missing/empty, in which case
    `matched` stays None (never a fabricated no_match). The result
    is assembled through counterparty.dual_source_screen so Solana
    reports carry the same sources/flagged_by/flagged contract as
    EVM reports."""
    ofac_raw = verdict_svc.sanctions_check_solana(address)
    goplus_entry = {
        "source": "goplus_address_security",
        "source_label": (
            "GoPlus Security address-security dataset (EVM chains only)"
        ),
        "source_url": (
            "https://api.gopluslabs.io/api/v1/solana/address_security/"
            f"{address}"
        ),
        "status": "unavailable",
        "matched": None,
        "flags": [],
        "data_source": None,
        "is_contract": None,
        "checked_at": _now_iso(),
        "error": (
            "GoPlus Security exposes no Solana address-security "
            "endpoint (the Solana address_security path answers 404; "
            "verified live 2026-12-05)"
        ),
    }
    result = counterparty_svc.dual_source_screen(ofac_raw, goplus_entry)
    if ofac_raw["status"] == "unknown":
        # Nothing screened the address: flagged must stay None
        # (unknown), never False (a clean result that was not run).
        result["flagged"] = None
        return {"status": "unavailable", "result": result}
    return {"status": "ok", "result": result}


async def _wallet_leg(client, sol_rpc, address: str) -> dict:
    try:
        result = await solana_wallet_snapshot(client, sol_rpc, address)
    except Exception as e:  # noqa: BLE001 — a failed leg is data, not a crash
        return {"status": "failed", "error": f"{type(e).__name__}: {e}"[:200]}
    return {"status": "ok", "result": result}


async def run_counterparty_solana(
    client: httpx.AsyncClient,
    sol_rpc: Rpc,
    store: IndexStore,
    *,
    pay_to: str,
    token_address: str | None = None,
    service_url: str | None = None,
    listing_url: str | None = None,
    resource: str | None = None,
    secret: str | None = None,
) -> dict:
    """The standard Counterparty Report for a Solana subject — the
    same envelope and honesty rules as the EVM builder."""
    sanctions_leg = solana_screening(pay_to)
    index_raw = pretrade_svc.index_history(store, pay_to, resource or listing_url)
    index_leg = {
        "status": "ok" if index_raw["status"] == "ok" else "unavailable",
        "result": index_raw,
    }

    async def _not_requested() -> dict:
        return {"status": "not_requested"}

    if secret is None:
        secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    wallet_coro = _wallet_leg(client, sol_rpc, pay_to)
    token_coro = (
        orchestrate_svc._leg(
            client, secret, "token_verdict", "/v1/internal/verdict",
            {"address": token_address, "chain": "solana"},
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
            "counterparty report (solana): no leg delivered ("
            + "; ".join(
                f"{n}: {legs[n].get('error', legs[n]['status'])}"
                for n in ("wallet", "index", "token_verdict", "locksmith", "listsmith")
                if legs[n]["status"] != "not_requested"
            )
            + ")"
        )
    info = counterparty_svc.CHAINS["solana"]
    return {
        "pay_to": pay_to,
        "chain": "solana",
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
        "limits": LIMITS,
    }


# --- deep tier -------------------------------------------------------


def _token_delta_map(entries) -> dict[str, dict]:
    """{owner: {"mint": mint, "amount": int}} from a pre/post token
    balance list (amounts as raw ints; missing owner skipped)."""
    out: dict[str, dict] = {}
    if not isinstance(entries, list):
        return out
    for e in entries:
        if not isinstance(e, dict):
            continue
        owner = e.get("owner")
        amt = (e.get("uiTokenAmount") or {}).get("amount")
        if not owner or amt is None:
            continue
        try:
            out[owner] = {"mint": e.get("mint"), "amount": int(amt)}
        except (TypeError, ValueError):
            continue
    return out


async def solana_profile(
    client: httpx.AsyncClient, sol_rpc: Rpc, address: str
) -> dict:
    """The deep-tier Solana profile: wallet snapshot + counterparty
    and funding aggregation over the newest sampled transactions,
    derived from the balance deltas those transactions moved."""
    snap = await solana_wallet_snapshot(client, sol_rpc, address)
    sigs = await _call_or_none(
        sol_rpc,
        "getSignaturesForAddress",
        [address, {"limit": TRANSFER_SAMPLE_LIMIT}],
    )
    sigs_ok = isinstance(sigs, list)
    sig_list = [s for s in sigs if isinstance(s, dict) and s.get("signature")] \
        if sigs_ok else []

    sem = asyncio.Semaphore(_TX_CONCURRENCY)

    async def _fetch(sig: str):
        async with sem:
            # maxSupportedTransactionVersion 1: the public RPC now
            # serves v1 transactions and REJECTS them for clients
            # capped at 0 (error -32015, verified live 2026-12-05).
            return await _call_or_none(
                sol_rpc,
                "getTransaction",
                [sig, {"encoding": "jsonParsed",
                        "maxSupportedTransactionVersion": 1}],
            )

    txs = await asyncio.gather(*(_fetch(s["signature"]) for s in sig_list)) \
        if sig_list else []

    counterparties: dict[str, dict] = {}
    funding: dict[str, dict] = {}
    txs_read = 0

    def _entry(store_map: dict, other: str) -> dict:
        return store_map.setdefault(
            other,
            {
                "address": other,
                "tx_count": 0,
                "incoming_count": 0,
                "outgoing_count": 0,
                "volumes_raw_by_asset": {},
            },
        )

    def _add_volume(entry: dict, asset: str, raw: int) -> None:
        try:
            entry["volumes_raw_by_asset"][asset] = str(
                int(entry["volumes_raw_by_asset"].get(asset, "0")) + raw
            )
        except (TypeError, ValueError):
            pass

    for tx in txs:
        if not isinstance(tx, dict):
            continue
        txs_read += 1
        meta = tx.get("meta") or {}
        message = (tx.get("transaction") or {}).get("message") or {}
        keys = [
            k.get("pubkey") if isinstance(k, dict) else k
            for k in (message.get("accountKeys") or [])
        ]
        touched: set[str] = set()

        # --- SOL lamport deltas (only when the subject is an account
        # key; for pure SPL transfers the subject may appear only as a
        # token-balance owner, handled by the token section below) ---
        pre_b = meta.get("preBalances") or []
        post_b = meta.get("postBalances") or []
        my_delta = 0
        if address in keys:
            my_idx = keys.index(address)
            if my_idx < len(pre_b) and my_idx < len(post_b):
                my_delta = post_b[my_idx] - pre_b[my_idx]
        if my_delta != 0:
            for i, key in enumerate(keys):
                if key == address or i >= len(pre_b) or i >= len(post_b):
                    continue
                delta = post_b[i] - pre_b[i]
                if delta == 0 or (delta > 0) == (my_delta > 0):
                    continue  # only opposite-sign movers are counterparties
                direction = "incoming" if my_delta > 0 else "outgoing"
                entry = _entry(counterparties, key)
                if key not in touched:
                    entry["tx_count"] += 1
                    entry[f"{direction}_count"] += 1
                    touched.add(key)
                _add_volume(entry, "SOL", abs(delta))
                if direction == "incoming":
                    f = _entry(funding, key)
                    _add_volume(f, "SOL", abs(delta))

        # --- SPL token deltas (by owner) -----------------------------
        pre_t = _token_delta_map(meta.get("preTokenBalances"))
        post_t = _token_delta_map(meta.get("postTokenBalances"))
        owners = set(pre_t) | set(post_t)
        my_delta_by_mint: dict[str, int] = {}
        for owner in owners:
            pre_amt = pre_t.get(owner, {}).get("amount", 0)
            post_amt = post_t.get(owner, {}).get("amount", 0)
            mint = (post_t.get(owner) or pre_t.get(owner) or {}).get("mint")
            if owner == address and post_amt - pre_amt != 0 and mint:
                my_delta_by_mint[mint] = post_amt - pre_amt
        for owner in owners:
            if owner == address:
                continue
            pre_amt = pre_t.get(owner, {}).get("amount", 0)
            post_amt = post_t.get(owner, {}).get("amount", 0)
            delta = post_amt - pre_amt
            mint = (post_t.get(owner) or pre_t.get(owner) or {}).get("mint")
            if delta == 0 or not mint:
                continue
            my_delta = my_delta_by_mint.get(mint, 0)
            if my_delta == 0 or (delta > 0) == (my_delta > 0):
                continue
            direction = "incoming" if my_delta > 0 else "outgoing"
            entry = _entry(counterparties, owner)
            if owner not in touched:
                entry["tx_count"] += 1
                entry[f"{direction}_count"] += 1
                touched.add(owner)
            _add_volume(entry, mint, abs(delta))
            if direction == "incoming":
                f = _entry(funding, owner)
                _add_volume(f, mint, abs(delta))
        # A funder's tx_count is its incoming-transfer count in the
        # counterparty table (funding entries only accumulate volumes
        # above; counts live in exactly one place).
        for owner in funding:
            if counterparties.get(owner):
                funding[owner]["tx_count"] = counterparties[owner]["incoming_count"]

    # Screen the subject and every sampled counterparty against
    # the Solana OFAC set. flagged_ofac is None (not False) when the
    # snapshot section is missing — not covered, never a fake clean.
    sanctions = solana_screening(address)["result"]
    for cp in counterparties.values():
        cp_screen = verdict_svc.sanctions_check_solana(cp["address"])
        cp["flagged_ofac"] = (
            bool(cp_screen["matched"])
            if cp_screen["status"] != "unknown"
            else None
        )
        if cp_screen.get("sdn_entry"):
            cp["ofac_entry"] = cp_screen["sdn_entry"]
    flags: list[dict] = []
    if sanctions.get("matched"):
        flags.append({
            "type": "ofac_sdn_match", "address": address,
            "detail": "Wallet appears verbatim on the OFAC SDN digital-currency list (Solana section).",
        })
    for cp in counterparties.values():
        if cp.get("flagged_ofac"):
            flags.append({
                "type": "ofac_flagged_counterparty", "address": cp["address"],
                "detail": "Counterparty appears verbatim on the OFAC SDN digital-currency list (Solana section).",
            })

    return {
        "address": address,
        "chain": "solana",
        "generated_at": _now_iso(),
        "sol_balance_lamports": snap.get("sol_balance_lamports"),
        "is_program_account": snap.get("is_program_account"),
        "first_activity": snap.get("first_activity"),
        "last_activity": snap.get("last_activity"),
        "wallet_age_days": _age_days(snap.get("first_activity")),
        "token_mints": sorted(
            {t.get("mint") for t in (snap.get("token_balances") or [])
             if isinstance(t, dict) and t.get("mint")}
        ) if isinstance(snap.get("token_balances"), list) else [],
        "sanctions": sanctions,
        "counterparties": counterparties,
        "funding_sources": sorted(funding.values(), key=lambda f: f["address"]),
        "flags": flags,
        "coverage": {
            "transactions_sampled": len(sig_list),
            "transactions_read": txs_read,
            "transaction_sample_limit": TRANSFER_SAMPLE_LIMIT,
            "counterparty_window": (
                f"newest {len(sig_list)} signatures from the public "
                "Solana RPC; counterparties and funding sources are "
                "aggregated from the balance deltas of the "
                f"{txs_read} parsed transactions that could be read"
                if sigs_ok
                else "unavailable — the Solana RPC could not supply the signature list"
            ),
            "screening": (
                "OFAC SDN Solana section screened the subject and "
                "every sampled counterparty (exact, case-sensitive "
                "match against the bundled sdn_advanced.xml snapshot, "
                f"dated {verdict_svc.SNAPSHOT.get('solana_snapshot_date')}; "
                f"{verdict_svc.SNAPSHOT.get('solana_count')} Solana "
                "addresses listed) — an empty flagged list means "
                "screened-and-clear against that list. GoPlus remains "
                "unavailable for Solana (no address-security endpoint), "
                "so no second source was consulted."
                if verdict_svc.SNAPSHOT.get("solana_addresses")
                else (
                    "unavailable — the bundled snapshot's Solana "
                    "section is missing/empty, so no Solana screening "
                    "was run (GoPlus has no Solana address-security "
                    "endpoint either)"
                )
            ),
            "wallet_snapshot_sources": snap.get("sources"),
        },
    }


async def run_counterparty_solana_deep(
    client: httpx.AsyncClient,
    sol_rpc: Rpc,
    store: IndexStore,
    *,
    pay_to: str,
    token_address: str | None = None,
    service_url: str | None = None,
    listing_url: str | None = None,
    resource: str | None = None,
    secret: str | None = None,
) -> dict:
    """The full tier for a Solana subject: the standard Solana
    report plus the deep legs derived from the Solana profile."""
    base = await run_counterparty_solana(
        client, sol_rpc, store,
        pay_to=pay_to, token_address=token_address,
        service_url=service_url, listing_url=listing_url,
        resource=resource, secret=secret,
    )
    profile = await solana_profile(client, sol_rpc, pay_to)

    rug_signals: list[dict] = []
    if profile["sanctions"].get("matched"):
        rug_signals.append({
            "signal": "ofac_sdn_match",
            "detail": "Wallet appears verbatim on the OFAC SDN digital-currency list (Solana section).",
        })
    for f in profile["flags"]:
        if f["type"] == "ofac_flagged_counterparty":
            rug_signals.append({
                "signal": "transacts_with_ofac_flagged_address",
                "detail": f"Sampled transactions touch OFAC-listed Solana address {f['address']}.",
            })
    age = profile["wallet_age_days"]
    if age is not None and age < 30:
        rug_signals.append({
            "signal": "young_wallet",
            "detail": f"First observed activity {age} day(s) ago (Solana signature window).",
        })
    if profile["coverage"]["transactions_sampled"] == 0:
        rug_signals.append({
            "signal": "no_activity_in_window",
            "detail": "No signatures were returned for this wallet in the sampled window.",
        })

    deep = {
        "wallet_age": {
            "first_activity": profile["first_activity"],
            "last_activity": profile["last_activity"],
            "wallet_age_days": profile["wallet_age_days"],
            "source": "Solana RPC signature window via the wallet snapshot leg",
        },
        "funding_sources": profile["funding_sources"],
        "flagged_counterparty_links": [
            cp for cp in profile["counterparties"].values() if cp.get("flagged_ofac")
        ],
        "flagged_counterparty_links_second_source": [],
        "second_source": None,
        "counterparties": sorted(
            profile["counterparties"].values(), key=lambda c: c["address"]
        ),
        "rug_history_signals": rug_signals,
        "coverage": profile["coverage"],
    }
    return {
        **base,
        "tier": "deep",
        "deep": deep,
        "profile": profile,
        "limits": (
            base["limits"]
            + " Deep legs: funding sources and counterparty links "
            f"cover only the newest {TRANSFER_SAMPLE_LIMIT} sampled "
            "transactions (stated in deep.coverage) and are derived "
            "from balance deltas, not instruction parsing. Sampled "
            "counterparties are screened against the OFAC SDN "
            "Solana section, so an empty flagged-link list means "
            "screened-and-clear against that dated list (unless "
            "deep.coverage says the Solana snapshot section was "
            "missing, in which case nothing was screened)."
        ),
    }
