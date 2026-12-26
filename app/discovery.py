"""Agent-discovery surfaces for the whole row: x402 manifest, skill.md,
llms.txt, and one Bazaar discovery extension per route.

Standing rules (inherited from the sibling services, all test-pinned):
every route's extension carries a FULL typed output schema (never the
hollow {"type", "example"} shape), every description is under the
500-char CDP limit and carries a "use when" sentence, and the manifest
accepts mirror the live 402 challenges exactly.
"""

from __future__ import annotations

import json

from .config import PRICE_UNITS, PRUNED_ROUTES, SOLANA_ACCEPT_PATHS, Settings, units_to_price
from .services.hosted_mcp import hosted_extension as hosted_mcp_extension
from .services.nudge import nudge_extension

USDC_ASSET = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"

# x402scan ownership proof: an EIP-191 personal_sign of this service's bare
# origin URL ("https://stall-row-production.up.railway.app") by the payTo
# wallet, signed by the owner on 2026-10-25. Published in the manifest below
# and in the OpenAPI x-discovery / x-agentcash-provenance root keys (see
# main.py) so x402scan can verify control of the payment address. This is
# publish-and-verify: the proofs must stay published permanently — removing
# them un-verifies the x402scan listing. DO NOT REMOVE.
OWNERSHIP_PROOFS = [
    "0x89b5fb8c99407c2e2537aa130e54c3dd17f21775b4699f54bded387a09412641126cad8aed0b6367ca8972055827221dc77b4ccfb9d82fcb96cecdc8812732be1b",
    # ops payTo, EIP-191 bare origin https://stall-row-production.up.railway.app (2026-12-10, appended)
    "0x15bc1eb9f78436a709ee8c1b2fcf631bbe3fca465d23c1e7edc4b68f3f9175007b8aab387cace4c5df0f35afbef9d6d9d7117545801dc66838c84d548245c3c51b",
    # ops payTo, EIP-191 bare origin https://stall-row.verdictrow.com (2026-12-10, appended)
    "0x55577f4ae6db679e6c0c3d6bb0021525c1821243dea554d5e18c8cb180122d6c635f181379dd3a8091d27f3b7bd9d2993d225c37ed53b9343980767c2da4aa811b",
]

_S = {"type": "string"}
_N = {"type": ["string", "null"]}
_I = {"type": "integer"}
_IS = {"type": ["integer", "string"]}
_IN = {"type": ["integer", "null"]}
_B = {"type": "boolean"}


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required}


# ---------------------------------------------------------------------------
# Route table: path -> (description, input schema, output schema, examples,
# tags). Descriptions MUST stay < 500 chars (asserted at import time and
# in tests) and contain a "Use ... when" sentence.
# ---------------------------------------------------------------------------

_ALL_ROUTES: dict[str, dict] = {
    "/v1/wallet-snapshot": {
        "description": (
            "Snapshot one Base wallet in a single call: ETH balance, top token holdings, first and last activity, and outgoing transaction count. Use this when an agent needs a wallet's shape before deciding to pay, trust, or transact with it. Explorer fields that cannot be supplied come back marked unknown rather than invented values."
        ),
        "tags": ["base", "wallet", "balances", "onchain-data", "address-lookup"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "eth_balance": _S,
                "eth_balance_wei": _N,
                "eth_balance_source": _S,
                "outgoing_tx_count_nonce": _IN,
                "is_contract": {"type": ["boolean", "string", "null"]},
                "token_balances": {
                    "type": ["array", "string"],
                    "items": _obj(
                        {
                            "address": _N,
                            "name": _N,
                            "symbol": _N,
                            "decimals": _IN,
                            "balance": _N,
                            "balance_raw": _N,
                        },
                        ["address", "name", "symbol", "decimals", "balance", "balance_raw"],
                    ),
                },
                "first_activity": _S,
                "last_activity": _S,
                "sources": {"type": "object"},
                "note": _S,
            },
            ["address", "eth_balance", "sources"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "eth_balance": "0.0042",
            "eth_balance_wei": "4200000000000000",
            "eth_balance_source": "blockscout",
            "outgoing_tx_count_nonce": 137,
            "is_contract": False,
            "token_balances": [
                {
                    "address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                    "name": "USD Coin",
                    "symbol": "USDC",
                    "decimals": 6,
                    "balance": "12.5",
                    "balance_raw": "12500000",
                }
            ],
            "first_activity": "2025-11-02T14:03:11.000000Z",
            "last_activity": "2026-10-20T09:41:52.000000Z",
            "sources": {"eth_balance": "blockscout", "token_balances": "blockscout", "activity_window": "blockscout"},
            "note": "Fields marked unknown could not be supplied by their source.",
        },
    },
    "/v1/allowance-audit": {
        "description": (
            "Audit one Base wallet's ERC-20 approvals against a curated list of "
            "major spenders (Permit2, Uniswap, Aerodrome, aggregators): active "
            "approvals are listed and unlimited ones flagged high risk. Use this "
            "when an agent or its owner wants to know what a wallet has already "
            "authorized before it holds or moves funds. When the explorer "
            "cannot supply the held-token list, the token-dependent fields "
            "come back marked unknown rather than the call failing."
        ),
        "tags": ["base", "security", "erc20-approvals", "spender-risk", "preflight"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "tokens_held_checked": _IS,
                "spenders_checked": _I,
                "spender_coverage": {"type": "array", "items": _S},
                "allowance_checks_performed": _I,
                "active_approvals": {
                    "type": ["array", "string"],
                    "items": _obj(
                        {
                            "token_address": _N,
                            "token_symbol": _N,
                            "spender": _S,
                            "spender_name": _S,
                            "allowance": _N,
                            "allowance_raw": _S,
                            "unlimited": _B,
                            "risk": _S,
                        },
                        ["spender", "spender_name", "allowance_raw", "unlimited", "risk"],
                    ),
                },
                "unlimited_approvals": _IS,
                "summary": _S,
                "coverage_note": _S,
                "note": _S,
            },
            ["address", "tokens_held_checked", "spenders_checked", "active_approvals", "unlimited_approvals", "summary"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "tokens_held_checked": 2,
            "spenders_checked": 10,
            "spender_coverage": ["Permit2 (Uniswap)", "Uniswap V3 SwapRouter02"],
            "allowance_checks_performed": 20,
            "active_approvals": [],
            "unlimited_approvals": 0,
            "summary": "No active approvals found across 2 held token(s) and 10 known spenders.",
            "coverage_note": "Only the listed spenders are checked.",
        },
    },
    "/v1/tx-decoder": {
        "description": (
            "Decode one Base transaction into plain English: sender, receiver, "
            "ETH value, status, the known method behind the selector, every "
            "ERC-20 transfer it made, and a one-sentence summary. Use this "
            "when an agent needs to explain or verify what a transaction "
            "actually did before acting on it."
        ),
        "tags": ["base", "transactions", "decode", "tx-decode", "transaction-lookup"],
        "input_schema": _obj({"tx_hash": _S}, ["tx_hash"]),
        "input_example": {"tx_hash": "0xeabaf4f583441a52af8ba936783aa96a13d5e71e8a0bf69d9d622076bd346c75"},
        "output_schema": _obj(
            {
                "tx_hash": _S,
                "block_number": _IN,
                "from": _N,
                "to": _N,
                "value_eth": _S,
                "status": _S,
                "method_id": _N,
                "method": _N,
                "method_description": _N,
                "gas_used": _IN,
                "erc20_transfers": {
                    "type": "array",
                    "items": _obj(
                        {"token": _N, "from": _S, "to": _S, "amount_raw": _N},
                        ["from", "to"],
                    ),
                },
                "summary": _S,
            },
            ["tx_hash", "value_eth", "status", "erc20_transfers", "summary"],
        ),
        "output_example": {
            "tx_hash": "0x" + "ab" * 32,
            "block_number": 22104511,
            "from": "0x1111111111111111111111111111111111111111",
            "to": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "value_eth": "0",
            "status": "success",
            "method_id": "0xa9059cbb",
            "method": "transfer",
            "method_description": "ERC-20 transfer(to, amount)",
            "gas_used": 51604,
            "erc20_transfers": [
                {
                    "token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                    "from": "0x1111111111111111111111111111111111111111",
                    "to": "0x2222222222222222222222222222222222222222",
                    "amount_raw": "12500000",
                }
            ],
            "summary": "ERC-20 transfer(to, amount) from 0x1111111111111111111111111111111111111111 to 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913 with 1 ERC-20 transfer(s) — status: success.",
        },
    },
    "/v1/gas-oracle": {
        "description": (
            "Current Base gas in one call: the live gas price, the current "
            "base fee, the base-fee range across the last 20 blocks, whether "
            "fees are rising, falling, or flat, and a cheap-window hint drawn "
            "from that data. Use this when an agent wants to time a "
            "transaction instead of paying whatever the moment charges."
        ),
        "tags": ["base", "gas", "gas-price", "base-fees", "fee-estimate"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "chain": _S,
                "latest_block": _I,
                "gas_price_gwei": _S,
                "base_fee_gwei": _S,
                "base_fee_min_gwei_20_blocks": _S,
                "base_fee_max_gwei_20_blocks": _S,
                "blocks_sampled": _I,
                "trend": {"type": "string", "enum": ["rising", "falling", "flat"]},
                "cheapest_window_hint": _S,
                "as_of_epoch": _I,
                "note": _S,
            },
            ["chain", "latest_block", "gas_price_gwei", "base_fee_gwei", "trend", "cheapest_window_hint"],
        ),
        "output_example": {
            "chain": "base",
            "latest_block": 22104511,
            "gas_price_gwei": "0.0062",
            "base_fee_gwei": "0.0058",
            "base_fee_min_gwei_20_blocks": "0.0051",
            "base_fee_max_gwei_20_blocks": "0.0079",
            "blocks_sampled": 20,
            "trend": "flat",
            "cheapest_window_hint": "Base fee is flat across the last 20 blocks.",
            "as_of_epoch": 1761000000,
            "note": "Trend and hint describe the last ~20 blocks only.",
        },
    },
    "/v1/wallet-verdict": {
        "description": (
            'A trust verdict for one Base wallet: OFAC SDN exact-match against a dated snapshot, wallet age, activity level, and an address-poisoning scan of its recent token transfers, combined into SAFE, CAUTION, or AVOID with a 0-100 score and itemized reasons. Use this when an agent is deciding whether a wallet is safe to pay or to accept directions from.'
        ),
        "tags": ["base", "security", "sanctions", "wallet-risk", "trust-verdict"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "verdict": {"type": "string", "enum": ["SAFE", "CAUTION", "AVOID"]},
                "score": _I,
                "sanctions": {"type": "object"},
                "wallet_age_days": _IN,
                "first_activity": _S,
                "outgoing_tx_count_nonce": _IN,
                "poisoning": {"type": "object"},
                "reasons": {
                    "type": "array",
                    "items": _obj({"name": _S, "points": _I, "detail": _S}, ["name", "points", "detail"]),
                },
                "limits": _S,
            },
            ["address", "verdict", "score", "sanctions", "poisoning", "reasons"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "verdict": "SAFE",
            "score": 100,
            "sanctions": {"status": "no_match", "matched": False, "snapshot_date": "2026-10-21"},
            "wallet_age_days": 352,
            "first_activity": "2025-11-02T14:03:11+00:00",
            "outgoing_tx_count_nonce": 137,
            "poisoning": {"status": "none_found", "signals": []},
            "reasons": [],
            "limits": "Sanctions matching is exact-address only against the bundled snapshot.",
        },
    },
    "/v1/pre-trade-guard": {
        "description": (
            "Pre-Trade Guard — before you pay an x402 listing, screen the payTo you are about to pay: its Verdict Index catalog history (first seen, payTo rotations, listings added or removed across the snapshots held), an OFAC SDN exact-match check, and the wallet's Base age and activity, combined into PROCEED, CAUTION, or ABORT with itemized reasons. Use this when an agent is about to pay a payTo with no prior payment history."
        ),
        "tags": ["x402", "security", "sanctions", "verdict", "payments", "agents", "pre-trade-guard", "payto", "preflight", "counterparty"],
        "input_schema": _obj(
            {"pay_to": _S, "amount": {"type": ["integer", "string", "null"]}, "network": _N, "resource": _N},
            ["pay_to"],
        ),
        "input_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "resource": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "amount": 20000,
        },
        "output_schema": _obj(
            {
                "pay_to": _S,
                "resource": _N,
                "amount": {"type": ["integer", "string", "null"]},
                "network": _S,
                "verdict": {"type": "string", "enum": ["PROCEED", "CAUTION", "ABORT"]},
                "risk_score": _I,
                "unknown_legs": {"type": "array", "items": _S},
                "sanctions": {"type": "object"},
                "index": {"type": "object"},
                "wallet": {"type": "object"},
                "reasons": {
                    "type": "array",
                    "items": _obj({"name": _S, "points": _I, "detail": _S}, ["name", "points", "detail"]),
                },
                "not_checked": _S,
                "limits": _S,
            },
            ["pay_to", "verdict", "risk_score", "sanctions", "index", "wallet", "reasons"],
        ),
        "output_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "resource": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "amount": 20000,
            "network": "eip155:8453",
            "verdict": "PROCEED",
            "risk_score": 0,
            "unknown_legs": [],
            "sanctions": {"status": "no_match", "matched": False, "snapshot_date": "2026-10-21"},
            "index": {
                "status": "ok",
                "snapshots_held": 3,
                "listed_now": 16,
                "first_seen_at": "2026-10-26T18:00:00Z",
                "rotations_in": [],
                "rotations_out": [],
            },
            "wallet": {"status": "ok", "age_days": 352, "outgoing_tx_count_nonce": 137},
            "reasons": [
                {"name": "catalog track record", "points": 0, "detail": "PayTo appears in the snapshots held with no payTo rotations."}
            ],
            "not_checked": "Operator identity and delivery quality are not checked.",
            "limits": "Listing history covers only the snapshots held.",
        },
    },
    "/v1/counterparty-report": {
        "description": (
            "Counterparty Report — one bundled report on one seller, on the chain you name (chain=base by default, or ethereum, or solana): the payTo's wallet snapshot, a dual-source sanctions/flag screen, and its Verdict Index listing history, plus a Token Verdict when you name a token, a LockSmith audit when you name a service URL, and a ListSmith grade when you name a listing URL. Unrun legs are marked. Use this when an agent is about to rely on a seller with no prior dealings."
        ),
        "tags": ["x402", "security", "counterparty", "payto", "due-diligence"],
        "input_schema": _obj(
            {
                "pay_to": _S,
                "token_address": _N,
                "chain": _S,
                "service_url": _N,
                "listing_url": _N,
                "resource": _N,
            },
            ["pay_to"],
        ),
        "input_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "service_url": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "listing_url": "https://stall-row.verdictrow.com/.well-known/x402",
        },
        "output_schema": _obj(
            {
                "pay_to": _S,
                "chain": _S,
                "network": _S,
                "token_address": _N,
                "service_url": _N,
                "listing_url": _N,
                "generated_at": _S,
                "legs_ok": {"type": "array", "items": _S},
                "legs_failed": {"type": "array", "items": _S},
                "legs_unavailable": {"type": "array", "items": _S},
                "legs_not_requested": {"type": "array", "items": _S},
                "legs": {"type": "object"},
                "limits": _S,
            },
            ["pay_to", "generated_at", "legs_ok", "legs"],
        ),
        "output_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "chain": "base",
            "network": "eip155:8453",
            "token_address": None,
            "service_url": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "listing_url": "https://stall-row.verdictrow.com/.well-known/x402",
            "generated_at": "2026-10-27T12:00:00Z",
            "legs_ok": ["wallet", "index", "locksmith", "listsmith"],
            "legs_failed": [],
            "legs_unavailable": [],
            "legs_not_requested": ["token_verdict"],
            "legs": {"wallet": {"status": "ok"}, "locksmith": {"status": "ok", "headline": "SECURE"}},
            "limits": "Legs marked not_requested were not asked for and were not run.",
        },
    },
    "/v1/counterparty-report/deep": {
        "description": (
            "Counterparty Report, full tier — everything the standard report has (wallet snapshot, dual-source flag screen, Verdict Index history, plus named fleet legs) on base (default), ethereum, or solana, plus wallet age and funding sources, links to flagged counterparty wallets in sampled transfers, and rug-history signals derived only from the legs read. Coverage windows stated. Use this when an agent needs the deepest one-call read on a seller before a large commitment."
        ),
        "tags": ["x402", "security", "verdict", "sellers", "agents", "counterparty", "payto", "due-diligence", "deep"],
        "input_schema": _obj(
            {
                "pay_to": _S,
                "token_address": _N,
                "chain": _S,
                "service_url": _N,
                "listing_url": _N,
                "resource": _N,
            },
            ["pay_to"],
        ),
        "input_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "service_url": "https://stall-row.verdictrow.com/v1/wallet-verdict",
        },
        "output_schema": _obj(
            {
                "pay_to": _S,
                "chain": _S,
                "network": _S,
                "token_address": _N,
                "service_url": _N,
                "listing_url": _N,
                "generated_at": _S,
                "tier": _S,
                "legs_ok": {"type": "array", "items": _S},
                "legs_failed": {"type": "array", "items": _S},
                "legs_unavailable": {"type": "array", "items": _S},
                "legs_not_requested": {"type": "array", "items": _S},
                "legs": {"type": "object"},
                "deep": {"type": "object"},
                "profile": {"type": "object"},
                "limits": _S,
            },
            ["pay_to", "generated_at", "tier", "legs_ok", "legs", "deep"],
        ),
        "output_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "chain": "base",
            "network": "eip155:8453",
            "token_address": None,
            "service_url": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "listing_url": None,
            "generated_at": "2026-11-22T12:00:00Z",
            "tier": "deep",
            "legs_ok": ["wallet", "index"],
            "legs_failed": [],
            "legs_unavailable": [],
            "legs_not_requested": ["token_verdict", "listsmith"],
            "legs": {"wallet": {"status": "ok"}},
            "deep": {
                "wallet_age": {"first_activity": "2025-11-02T14:03:11.000000Z", "wallet_age_days": 385},
                "funding_sources": [],
                "flagged_counterparty_links": [],
                "counterparties": [],
                "rug_history_signals": [],
                "coverage": {"token_transfers_sampled": 3, "sanctions_snapshot_date": "2026-10-21"},
            },
            "profile": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "flags": []},
            "limits": "Deep legs cover only the sampled transfers stated in deep.coverage.",
        },
    },
    "/v1/counterparty-report/refresh": {
        "description": (
            "Counterparty Report refresh — the standard report at half price ($0.05 instead of $0.10) for a buyer who bought a counterparty report (standard or deep) for the SAME payTo within the last 7 days, on any chain (base, ethereum, solana). Eligibility keys on the payer wallet behind the payment, from the stall's purchase ledger; ineligible calls answer 403, and a delivered refresh restarts the window. Use this when re-verifying a known seller before a repeat payment."
        ),
        "tags": ["x402", "security", "verdict", "sellers", "agents", "counterparty", "payto", "refresh", "repeat-buyer"],
        "input_schema": _obj(
            {
                "pay_to": _S,
                "token_address": _N,
                "chain": _S,
                "service_url": _N,
                "listing_url": _N,
                "resource": _N,
            },
            ["pay_to"],
        ),
        "input_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        },
        "output_schema": _obj(
            {
                "pay_to": _S,
                "chain": _S,
                "network": _S,
                "token_address": _N,
                "service_url": _N,
                "listing_url": _N,
                "generated_at": _S,
                "tier": _S,
                "refresh": {"type": "object"},
                "legs_ok": {"type": "array", "items": _S},
                "legs_failed": {"type": "array", "items": _S},
                "legs_unavailable": {"type": "array", "items": _S},
                "legs_not_requested": {"type": "array", "items": _S},
                "legs": {"type": "object"},
                "limits": _S,
            },
            ["pay_to", "generated_at", "tier", "refresh", "legs_ok", "legs"],
        ),
        "output_example": {
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "chain": "base",
            "network": "eip155:8453",
            "token_address": None,
            "service_url": None,
            "listing_url": None,
            "generated_at": "2026-12-05T12:00:00Z",
            "tier": "refresh",
            "refresh": {
                "price_units": 50000,
                "eligibility": {
                    "eligible": True,
                    "reason": "prior_purchase_within_window",
                    "window_days": 7,
                },
            },
            "legs_ok": ["wallet", "index"],
            "legs_failed": [],
            "legs_unavailable": [],
            "legs_not_requested": ["token_verdict", "locksmith", "listsmith"],
            "legs": {"wallet": {"status": "ok"}},
            "limits": "Legs marked not_requested were not asked for and were not run.",
        },
    },
    "/v1/counterparty-report/batch": {
        "description": (
            "Batch Counterparty Report — one standard Counterparty Report per wallet for up to 10 wallets on one chain (base by default, or ethereum, or solana) in one call at a flat $0.50: the volume price, $0.05 per report against the $0.10 single. Reports run concurrently; a totally failed wallet is marked in its slot, the rest deliver; only total failure charges nothing. Use this when an agent screens a whole seller shortlist before choosing who to pay."
        ),
        "tags": ["x402", "security", "verdict", "sellers", "agents", "counterparty", "payto", "batch", "due-diligence"],
        "input_schema": _obj(
            {
                "pay_tos": {"type": "array", "items": _S},
                "token_address": _N,
                "chain": _S,
                "service_url": _N,
                "listing_url": _N,
            },
            ["pay_tos"],
        ),
        "input_example": {
            "pay_tos": [
                "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                "0x1111111111111111111111111111111111111111",
            ],
        },
        "output_schema": _obj(
            {
                "batch": _B,
                "chain": _S,
                "network": _S,
                "price_units": _I,
                "wallets_requested": _I,
                "wallets_reported": _I,
                "reports_ok": _I,
                "reports_failed": _I,
                "reports": {"type": "array", "items": {"type": "object"}},
                "limits": _S,
            },
            ["batch", "price_units", "wallets_requested", "wallets_reported", "reports_ok", "reports_failed", "reports", "limits"],
        ),
        "output_example": {
            "batch": True,
            "chain": "base",
            "network": "eip155:8453",
            "price_units": 500000,
            "wallets_requested": 2,
            "wallets_reported": 2,
            "reports_ok": 2,
            "reports_failed": 0,
            "reports": [
                {"pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "status": "ok", "report": {"pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "legs_ok": ["wallet", "index"]}},
                {"pay_to": "0x1111111111111111111111111111111111111111", "status": "ok", "report": {"pay_to": "0x1111111111111111111111111111111111111111", "legs_ok": ["wallet"]}},
            ],
            "limits": "One flat $0.50 price covers up to 10 wallets ($0.05 per report vs the $0.10 single).",
        },
    },
    "/v1/counterparty-watch": {
        "description": (
            "Counterparty Watch — one wallet in, its counterparty profile snapshot stored, and the delta against the previous stored snapshot back: new counterparties, changed per-token volumes, and new flags. The first call for a wallet establishes the baseline and says so. Use this when an agent re-checks the same counterparty over time and only wants what changed."
        ),
        "tags": ["x402", "security", "counterparty", "watch", "payto"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "status": {"type": "string", "enum": ["baseline_established", "delta"]},
                "delta": {"type": ["object", "null"]},
                "profile": {"type": "object"},
                "note": _S,
            },
            ["address", "status", "delta", "profile", "note"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "status": "baseline_established",
            "delta": None,
            "profile": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "flags": [], "counterparties": {}},
            "note": "First watch call for this wallet: the current profile was stored as the baseline.",
        },
    },
    "/v1/sanctions-check": {
        "description": (
            "Sanctions Check — an exact-match screen of one wallet or contract address against the OFAC SDN digital currency address list (bundled snapshot of the official Treasury SDN data, dated in every response). No fuzzy matching. Use this when an agent needs a standalone sanctions answer before paying or interacting with an address."
        ),
        "tags": ["security", "sanctions", "ofac", "compliance", "preflight"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "status": {"type": "string", "enum": ["matched", "no_match", "unknown"]},
                "matched": {"type": ["boolean", "null"]},
                "detail": _S,
                "screen": _S,
                "snapshot_date": _N,
                "snapshot_source": _N,
                "snapshot_entries": _IN,
            },
            ["address", "status", "matched", "screen"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "status": "no_match",
            "matched": False,
            "detail": "Address does not appear in the bundled OFAC SDN digital-currency snapshot.",
            "screen": "exact-match screen against the OFAC SDN digital currency address list as of 2026-10-21",
            "snapshot_date": "2026-10-21",
            "snapshot_source": "https://www.treasury.gov/ofac/downloads/sdn.csv",
            "snapshot_entries": 91,
        },
    },
    "/v1/wallet-ping": {
        "description": (
            "Wallet Ping — a quick liveness read on the row: does this Base wallet exist and is it active? Existence from balance, nonce, and contract code; last activity from the explorer; outgoing count in a band. Use this when an agent wants a $0.005 yes/no before spending on a full snapshot or verdict."
        ),
        "tags": ["base", "wallet", "liveness", "address-lookup", "cheap"],
        "input_schema": _obj({"address": _S}, ["address"]),
        "input_example": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {
                "address": _S,
                "exists": _B,
                "is_contract": _B,
                "eth_balance_wei": _S,
                "outgoing_tx_count_nonce": _IN,
                "tx_count_band": _S,
                "last_activity": _S,
                "latest_block": _I,
                "latest_block_time": _N,
                "active": _B,
                "note": _S,
            },
            ["address", "exists", "is_contract", "eth_balance_wei", "tx_count_band", "last_activity", "active"],
        ),
        "output_example": {
            "address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "exists": True,
            "is_contract": False,
            "eth_balance_wei": "4200000000000000",
            "outgoing_tx_count_nonce": 137,
            "tx_count_band": "101-1000",
            "last_activity": "2026-10-20T09:41:52.000000Z",
            "latest_block": 22104511,
            "latest_block_time": "2026-11-22T12:00:00+00:00",
            "active": True,
            "note": "Existence = nonzero balance, nonzero nonce, or contract code on Base at read time.",
        },
    },
    "/v1/liquidity-check": {
        "description": (
            "Liquidity Check — a real DEX depth picture for one token contract on Base: the best DexScreener pair, its reported liquidity and price, the top pairs, and an estimated slippage for your trade size computed from the pair data actually read with the model stated in the response. No Base pair is a plain delivered answer, never invented depth. Use this when an agent needs to know whether a token can absorb a trade before placing it."
        ),
        "tags": ["base", "dex", "liquidity", "slippage", "preflight"],
        "input_schema": _obj({"token_address": _S, "trade_size_usd": {"type": ["number", "null"]}}, ["token_address"]),
        "input_example": {"token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "trade_size_usd": 1000},
        "output_schema": _obj(
            {"token_address": _S, "chain": _S, "status": _S, "source": _S, "pairs_found": _I, "best_pair": {"type": ["object", "null"]}, "pairs": {"type": "array", "items": {"type": "object"}}, "price_usd": {"type": ["number", "null"]}, "liquidity_usd": {"type": ["number", "null"]}, "trade_size_usd": {"type": "number"}, "estimated_slippage_pct": {"type": ["number", "null"]}, "limits": _S},
            ["token_address", "status", "source", "best_pair", "pairs"],
        ),
        "output_example": {
            "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "chain": "base", "status": "ok",
            "source": "DexScreener public pair index (api.dexscreener.com/latest/dex/tokens)",
            "pairs_found": 1,
            "best_pair": {"pair_address": "0x1111111111111111111111111111111111111111", "dex_id": "uniswap", "pair": "USDC/WETH", "price_usd": 1.0, "liquidity_usd": 500000.0},
            "pairs": [{"pair_address": "0x1111111111111111111111111111111111111111", "dex_id": "uniswap", "pair": "USDC/WETH", "price_usd": 1.0, "liquidity_usd": 500000.0}],
            "price_usd": 1.0, "liquidity_usd": 500000.0, "trade_size_usd": 1000,
            "estimated_slippage_pct": 0.3984, "limits": "Pairs are DexScreener's index at read time.",
        },
    },
    "/v1/pre-trade-pack": {
        "description": (
            "Pre-Trade Pack — one call for one planned trade: a token verdict from this service's own verdict engine, a counterparty report on the other wallet, and an approval check of that wallet's approvals relevant to the token, plus one combined go, caution, or no-go line computed by a stated rule from the sections' own risk outputs. Use this when an agent wants the whole pre-trade screen in a single payment instead of three calls."
        ),
        "tags": ["base", "security", "counterparty", "approvals", "preflight"],
        "input_schema": _obj({"token": _S, "counterparty": _S}, ["token", "counterparty"]),
        "input_example": {"token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "counterparty": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"},
        "output_schema": _obj(
            {"token": _S, "counterparty": _S, "generated_at": _S, "sections": {"type": "object"}, "combined_verdict": {"type": "string", "enum": ["go", "caution", "no-go"]}, "combined_rule": _S, "reasons": {"type": "array", "items": _S}, "limits": _S},
            ["token", "counterparty", "sections", "combined_verdict", "combined_rule"],
        ),
        "output_example": {
            "token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "counterparty": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "generated_at": "2026-11-22T12:00:00Z",
            "sections": {"token_verdict": {"status": "ok"}, "counterparty_report": {"status": "ok"}, "approval_check": {"status": "ok"}},
            "combined_verdict": "go", "combined_rule": "no-go if the token verdict is AVOID or any sanctions screen matched; caution otherwise on stated flags; go otherwise.",
            "reasons": ["no leg raised a flag under the stated rule"], "limits": "Legs marked failed or unavailable delivered nothing.",
        },
    },
    "/v1/due-diligence-pack": {
        "description": (
            "Due Diligence Pack — one payment, five checks on one wallet: counterparty report, sanctions check, allowance audit, flagged-paytos screen, and a read-only counterparty profile summary that never overwrites a watch baseline, plus one combined go, caution, or no-go line with a risk level computed by a stated rule. Use this when an agent needs the full diligence file on a wallet in a single call."
        ),
        "tags": ["base", "security", "sanctions", "counterparty", "due-diligence"],
        "input_schema": _obj({"wallet": _S, "token": _N}, ["wallet"]),
        "input_example": {"wallet": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"},
        "output_schema": _obj(
            {"wallet": _S, "token": _N, "generated_at": _S, "sections": {"type": "object"}, "sections_ok": _I, "combined_verdict": {"type": "string", "enum": ["go", "caution", "no-go"]}, "risk_level": {"type": "string", "enum": ["low", "medium", "high"]}, "combined_rule": _S, "reasons": {"type": "array", "items": _S}, "limits": _S},
            ["wallet", "sections", "combined_verdict", "risk_level", "combined_rule"],
        ),
        "output_example": {
            "wallet": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "token": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "generated_at": "2026-11-22T12:00:00Z",
            "sections": {"counterparty_report": {"status": "ok"}, "sanctions_check": {"status": "ok"}, "allowance_audit": {"status": "ok"}, "flagged_paytos": {"status": "ok"}, "profile_summary": {"status": "ok"}},
            "sections_ok": 5, "combined_verdict": "go", "risk_level": "low",
            "combined_rule": "no-go if sanctions matched or OFAC-flagged; caution on other flags; go otherwise.",
            "reasons": ["no section raised a flag under the stated rule"], "limits": "The profile leg is read-only.",
        },
    },
    "/v1/grade-my-stall": {
        "description": (
            "Grade My Stall — a seller-side report card for one x402 resource: a live unpaid probe (does it answer 402 with a parseable challenge?), the description measured against the 500-character limit, CDP listing presence in the newest catalog snapshot, Settled's record, x402scan ownership, and payTo consistency across sources. Unperformed checks report unverified. Use this when you run a stall and want to know how buyers' tools see it."
        ),
        "tags": ["x402", "sellers", "listings", "verification", "listing-grade", "preflight", "discovery", "endpoint-verification"],
        "input_schema": _obj(
            {"resource_url": _S, "pay_to": _N},
            ["resource_url"],
        ),
        "input_example": {
            "resource_url": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        },
        "output_schema": _obj(
            {
                "resource": _S,
                "pay_to_supplied": _N,
                "checks": {"type": "object"},
                "summary": {"type": "object"},
                "overall": _S,
                "limits": _S,
            },
            ["resource", "checks", "summary", "overall"],
        ),
        "output_example": {
            "resource": "https://stall-row.verdictrow.com/v1/wallet-verdict",
            "pay_to_supplied": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "checks": {
                "answers_402": {"status": "ok", "detail": "answers 402 with a parseable x402 challenge"},
                "payai": {"status": "unverified", "detail": "no public catalogue read"},
            },
            "summary": {"ok": 5, "issue": 0, "not_found": 0, "unverified": 2},
            "overall": "no_issues_found",
            "limits": "Live reads at report time, plus the newest Index snapshot.",
        },
    },
    "/v1/receipt-verify": {
        "description": (
            "Receipt Verifier — a Base transaction hash in, a verified receipt out: payer, payTo and amount from the USDC Transfer log, asset and network, settled status and confirmations. When the payTo is this fleet's own and the amount matches a priced route, routes at that price are listed as candidates — an amount alone is not proof of which route was called. Unknown transactions error. Use this when someone claims they paid and you want the chain's version. Base only."
        ),
        "tags": ["x402", "payments", "receipts", "settlement-proof", "tx-verification"],
        "input_schema": _obj({"tx_hash": _S}, ["tx_hash"]),
        "input_example": {
            "tx_hash": "0xeabaf4f583441a52af8ba936783aa96a13d5e71e8a0bf69d9d622076bd346c75",
        },
        "output_schema": _obj(
            {
                "tx_hash": _S,
                "network": _S,
                "chain": _S,
                "payer": _N,
                "tx_sender": _N,
                "pay_to": _N,
                "amount_units": {"type": "integer"},
                "amount_usd": _S,
                "asset": _N,
                "asset_symbol": _S,
                "settled": {"type": "boolean"},
                "receipt_status": _N,
                "block_number": _IN,
                "confirmations": _IN,
                "usdc_transfers": {"type": "array", "items": {"type": "object"}},
                "fleet_route_candidates": {"type": "array", "items": {"type": "object"}},
                "limits": _S,
            },
            ["tx_hash", "network", "payer", "pay_to", "amount_units", "settled"],
        ),
        "output_example": {
            "tx_hash": "0xeabaf4f583441a52af8ba936783aa96a13d5e71e8a0bf69d9d622076bd346c75",
            "network": "eip155:8453",
            "chain": "base",
            "payer": "0xa4f183a6799F0310FcCC545B07F2DcC960223de2",
            "tx_sender": "0xe74817f4cdc15844314812b2271276e64e890fae",
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "amount_units": 1000000,
            "amount_usd": "1",
            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "asset_symbol": "USDC",
            "settled": True,
            "receipt_status": "0x1",
            "block_number": 28000000,
            "confirmations": 120,
            "usdc_transfers": [
                {
                    "from": "0xa4f183a6799F0310FcCC545B07F2DcC960223de2",
                    "to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                    "amount_units": 1000000,
                }
            ],
            "fleet_route_candidates": [
                {"service": "stall-row", "route": "/v1/counterparty-report"}
            ],
            "limits": "Base only (eip155:8453).",
        },
    },
    "/v1/flagged-paytos": {
        "description": (
            "Bad-payTo Registry Feed — the currently flagged payTos, each with its evidence: every address in the bundled OFAC SDN snapshot, payTos the newest catalog snapshot pair shows rotated away from live listings, and payTos of listings that vanished between snapshots. Built from the same two sources the Pre-Trade Guard screens against. No entry without evidence; caps stated. Use this when a router or guard wants the fleet's current avoid-list in one cheap call."
        ),
        "tags": ["x402", "security", "sanctions", "registry", "agents", "payto", "blocklist", "risk-feed"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "generated_at": _S,
                "baseline_at": _N,
                "current_at": _N,
                "counts": {"type": "object"},
                "truncation": {"type": "object"},
                "index_note": _N,
                "entries": {"type": "array", "items": {"type": "object"}},
                "limits": _S,
            },
            ["generated_at", "counts", "entries"],
        ),
        "output_example": {
            "generated_at": "2026-10-27T12:00:00Z",
            "baseline_at": "2026-10-27T05:38:08Z",
            "current_at": "2026-10-27T11:39:12Z",
            "counts": {
                "ofac_sdn": 91,
                "rotated_away_events": 3,
                "vanished_events": 12,
                "flagged_paytos": 101,
                "entries_returned": 101,
            },
            "truncation": {
                "entries_capped_at": 500,
                "entries_truncated": 0,
                "evidence_examples_per_reason": 5,
            },
            "index_note": None,
            "entries": [
                {
                    "pay_to": "0x0330070fd38ec3bb94f58fa55d40368271e9e54a",
                    "reasons": ["ofac_sdn"],
                    "evidence": {
                        "ofac_sdn": {
                            "snapshot_date": "2026-10-21",
                            "snapshot_source": "https://www.treasury.gov/ofac/downloads/sdn.csv",
                            "detail": "Address appears verbatim in the bundled OFAC SDN digital-currency snapshot.",
                        }
                    },
                }
            ],
            "limits": "Flags are evidence, not verdicts.",
        },
    },
    "/v1/agent-card-verify": {
        "description": (
            "Agent-Card Verifier — an ERC-8004 agent id or an agent.json URL in; the card is fetched and checked against live reality: declared endpoints probed unpaid (402 is correct for a paid service), challenge payTos compared with the card's declared wallets, declared prices with live challenge amounts. Undeclared fields report not_checked rather than a guessed value; an unreachable card errors. Use this when an agent's card claims more than its endpoints do."
        ),
        "tags": ["x402", "agents", "erc-8004", "verification", "identity", "agent-card", "manifest", "preflight"],
        "input_schema": _obj(
            {"agent_id": _IN, "agent_url": _N},
            [],
        ),
        "input_example": {"agent_id": 97809},
        "output_schema": _obj(
            {
                "agent_id": _IN,
                "card_url": _S,
                "source": _S,
                "card_name": _N,
                "checks": {"type": "object"},
                "summary": {"type": "object"},
                "overall": _S,
                "limits": _S,
            },
            ["card_url", "checks", "summary", "overall"],
        ),
        "output_example": {
            "agent_id": 97809,
            "card_url": "https://raw.githubusercontent.com/QuincyGB/ren-executor-metadata/main/agent.json",
            "source": "erc8004_registry",
            "card_name": "Ren",
            "checks": {
                "card_parses": {"status": "ok", "detail": "card fetched and parsed"},
                "payto_matches": {"status": "not_checked", "detail": "no probed endpoint issued a payment challenge — not checked"},
            },
            "summary": {"ok": 2, "issue": 0, "not_checked": 2},
            "overall": "no_issues_found",
            "limits": "Live reads at report time.",
        },
    },
    "/v1/tube-search": {
        "description": (
            "YouTube search results as clean JSON: title, video id, URL, "
            "channel, duration, views, publish age, and thumbnail for each "
            "result, scraped from the public results page with no API key. "
            "Optional duration, upload-recency, and channel filters; "
            "max_results up to 50 digs past page one. Pays per call or with "
            "one Toolkit Pack credit. Use this when an agent needs to find "
            "a video mid-task without a browser or a Google API key."
        ),
        "tags": ["youtube-search", "youtube", "video-search", "search", "agents"],
        "input_schema": _obj(
            {
                "query": _S,
                "max_results": {"type": "integer", "minimum": 1, "maximum": 50},
                "duration": {"type": ["string", "null"], "enum": ["short", "medium", "long", None]},
                "uploaded_within": {"type": ["string", "null"], "enum": ["day", "week", "month", "year", None]},
                "channel": _N,
                "pack_id": _N,
            },
            ["query"],
        ),
        "input_example": {"query": "base blockchain x402 tutorial", "max_results": 5},
        "output_schema": _obj(
            {
                "query": _S,
                "count": _I,
                "results": {
                    "type": "array",
                    "items": _obj(
                        {
                            "title": _S,
                            "video_id": _S,
                            "url": _S,
                            "channel": _N,
                            "duration": _N,
                            "duration_seconds": _IN,
                            "views": _N,
                            "published": _N,
                            "thumbnail": _S,
                        },
                        ["title", "video_id", "url"],
                    ),
                },
            },
            ["query", "count", "results"],
        ),
        "output_example": {
            "query": "base blockchain x402 tutorial",
            "count": 1,
            "results": [
                {
                    "title": "x402 explained in 10 minutes",
                    "video_id": "dQw4w9WgXcQ",
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                    "channel": "Example Channel",
                    "duration": "10:24",
                    "duration_seconds": 624,
                    "views": "12K views",
                    "published": "3 days ago",
                    "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                }
            ],
        },
    },
    "/v1/page-to-markdown": {
        "description": (
            "Fetch one web page and return its main content as clean "
            "Markdown with title and word count, extracted server-side; "
            "a reader-proxy fallback retries pages that refuse the "
            "direct fetch (marked in-band). Private and loopback "
            "targets are refused. Pays per call or with one Toolkit "
            "Pack credit. Use this when an agent needs to read a page "
            "inside a workflow without a browser and without wading "
            "through navigation and boilerplate."
        ),
        "tags": ["fetch", "markdown", "web", "web-fetch", "content-extraction"],
        "input_schema": _obj({"url": _S, "pack_id": _N}, ["url"]),
        "input_example": {"url": "https://www.x402.org/"},
        "output_schema": _obj(
            {
                "url": _S,
                "final_url": _S,
                "title": _N,
                "markdown": _S,
                "word_count": _I,
                "fallback": _N,
            },
            ["url", "final_url", "markdown", "word_count"],
        ),
        "output_example": {
            "url": "https://www.x402.org/",
            "final_url": "https://www.x402.org/",
            "title": "x402 — internet-native payments",
            "markdown": "# x402\n\nAn open standard for internet-native payments.",
            "word_count": 8,
        },
    },
    "/v1/video-details": {
        "description": (
            "Full details for one YouTube video in one call: title, "
            "channel, duration, view count, description, keywords, "
            "thumbnail, and caption-track availability (which languages "
            "have captions), read from the video's own player data with "
            "no API key. Takes a video id or any youtube.com / "
            "youtu.be URL. Pays per call or with one Toolkit Pack "
            "credit. Use this when an agent found a video with "
            "/v1/tube-search and needs the full record before using it."
        ),
        "tags": ["video-details", "youtube", "metadata", "captions", "agents"],
        "input_schema": _obj({"video": _S, "pack_id": _N}, ["video"]),
        "input_example": {"video": "dQw4w9WgXcQ"},
        "output_schema": _obj(
            {
                "video_id": _S,
                "url": _S,
                "title": _N,
                "channel": _N,
                "channel_id": _N,
                "duration_seconds": _IN,
                "duration": _N,
                "views": _IN,
                "published": _N,
                "description": _S,
                "keywords": {"type": "array", "items": _S},
                "thumbnail": _S,
                "is_live": _B,
                "captions_available": _B,
                "captions": {
                    "type": "array",
                    "items": _obj(
                        {
                            "language_code": _N,
                            "language": _N,
                            "kind": _N,
                        },
                        [],
                    ),
                },
            },
            ["video_id", "url", "description", "thumbnail", "captions_available", "captions"],
        ),
        "output_example": {
            "video_id": "dQw4w9WgXcQ",
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "title": "x402 explained in 10 minutes",
            "channel": "Example Channel",
            "channel_id": "UCexamplechannel",
            "duration_seconds": 624,
            "duration": "10:24",
            "views": 12000,
            "published": "2026-10-30T14:00:00Z",
            "description": "A walkthrough of the x402 payment standard.",
            "keywords": ["x402", "payments", "tutorial"],
            "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            "is_live": False,
            "captions_available": True,
            "captions": [
                {"language_code": "en", "language": "English", "kind": None}
            ],
        },
    },
    "/v1/video-transcript": {
        "description": (
            "The full caption text of one YouTube video with timed "
            "segments: every word, with start and duration per segment, "
            "in the language you ask for (or a human-made track by "
            "default), fetched from the video's own caption track with "
            "no API key. Takes a video id or any youtube.com / youtu.be "
            "URL. Pays per call or with one Toolkit Pack credit. Use "
            "this when an agent needs what a video says — to summarize, "
            "quote, or index it — not just that it exists."
        ),
        "tags": ["video-transcript", "youtube", "transcript", "captions", "subtitles"],
        "input_schema": _obj(
            {"video": _S, "lang": _N, "pack_id": _N},
            ["video"],
        ),
        "input_example": {"video": "dQw4w9WgXcQ"},
        "output_schema": _obj(
            {
                "video_id": _S,
                "url": _S,
                "title": _N,
                "language_code": _N,
                "language": _N,
                "kind": _N,
                "segment_count": _I,
                "char_count": _I,
                "transcript": _S,
                "segments": {
                    "type": "array",
                    "items": _obj(
                        {
                            "start_ms": _IN,
                            "duration_ms": _IN,
                            "text": _S,
                        },
                        ["text"],
                    ),
                },
                "truncated": _B,
            },
            ["video_id", "url", "segment_count", "char_count", "transcript", "segments", "truncated"],
        ),
        "output_example": {
            "video_id": "dQw4w9WgXcQ",
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "title": "x402 explained in 10 minutes",
            "language_code": "en",
            "language": "English",
            "kind": None,
            "segment_count": 2,
            "char_count": 46,
            "transcript": "Welcome back. Today we walk through x402 payments.",
            "segments": [
                {"start_ms": 0, "duration_ms": 2400, "text": "Welcome back."},
                {"start_ms": 2400, "duration_ms": 3100, "text": "Today we walk through x402 payments."},
            ],
            "truncated": False,
        },
    },
    "/v1/page-metadata": {
        "description": (
            "One web page's declared metadata in one call: title, "
            "description, canonical URL, OpenGraph and Twitter card "
            "fields, document language, favicon, the h1/h2 heading "
            "outline, and word count — fetched through the same "
            "SSRF-guarded pipeline as page-to-markdown. Use this when "
            "an agent needs a page's identity and shape before "
            "deciding whether the full content is worth fetching."
        ),
        "tags": ["fetch", "metadata", "web", "opengraph", "agents", "web-fetch", "page-metadata"],
        "input_schema": _obj({"url": _S}, ["url"]),
        "input_example": {"url": "https://www.x402.org/"},
        "output_schema": _obj(
            {
                "url": _S,
                "final_url": _S,
                "title": _N,
                "description": _N,
                "canonical": _N,
                "lang": _N,
                "favicon": _N,
                "og": {"type": "object"},
                "twitter": {"type": "object"},
                "headings": _obj(
                    {
                        "h1": {"type": "array", "items": _S},
                        "h2": {"type": "array", "items": _S},
                    },
                    ["h1", "h2"],
                ),
                "word_count": _I,
            },
            ["url", "final_url", "og", "twitter", "headings", "word_count"],
        ),
        "output_example": {
            "url": "https://www.x402.org/",
            "final_url": "https://www.x402.org/",
            "title": "x402 — internet-native payments",
            "description": "An open standard for internet-native payments.",
            "canonical": "https://www.x402.org/",
            "lang": "en",
            "favicon": "https://www.x402.org/favicon.ico",
            "og": {"title": "x402", "type": "website"},
            "twitter": {"card": "summary"},
            "headings": {"h1": ["x402"], "h2": ["How it works"]},
            "word_count": 120,
        },
    },
    "/v1/feed-digest": {
        "description": (
            "One RSS or Atom feed digested in one call: the feed's "
            "title, link and description, its newest items (title, "
            "link, publish date, author, summary) in one normalized "
            "shape across RSS 2.0, Atom and RDF, plus a ready-to-read "
            "Markdown digest of the same items. Pays per call or with "
            "one Toolkit Pack credit. Use this when an agent monitors "
            "a feed inside a workflow and wants the items, not a "
            "parser project."
        ),
        "tags": ["fetch", "rss", "atom", "feed", "markdown", "agents", "feed-digest", "monitoring"],
        "input_schema": _obj(
            {
                "url": _S,
                "max_items": {"type": "integer", "minimum": 1, "maximum": 25},
                "pack_id": _N,
            },
            ["url"],
        ),
        "input_example": {"url": "https://www.x402.org/feed.xml", "max_items": 10},
        "output_schema": _obj(
            {
                "url": _S,
                "final_url": _S,
                "feed_title": _N,
                "feed_link": _N,
                "feed_description": _N,
                "count": _I,
                "items": {
                    "type": "array",
                    "items": _obj(
                        {
                            "title": _N,
                            "link": _N,
                            "published": _N,
                            "author": _N,
                            "summary": _N,
                        },
                        [],
                    ),
                },
                "markdown": _S,
            },
            ["url", "final_url", "count", "items", "markdown"],
        ),
        "output_example": {
            "url": "https://www.x402.org/feed.xml",
            "final_url": "https://www.x402.org/feed.xml",
            "feed_title": "x402 Updates",
            "feed_link": "https://www.x402.org/",
            "feed_description": "News about the x402 standard.",
            "count": 1,
            "items": [
                {
                    "title": "x402 v2 is live",
                    "link": "https://www.x402.org/news/v2",
                    "published": "Fri, 07 Nov 2026 10:00:00 GMT",
                    "author": None,
                    "summary": "The v2 specification is published.",
                }
            ],
            "markdown": "# x402 Updates\n\n## x402 v2 is live\n\nFri, 07 Nov 2026 10:00:00 GMT · https://www.x402.org/news/v2\n\nThe v2 specification is published.",
        },
    },
    "/v1/url-unshorten": {
        "description": (
            "The full redirect chain of one URL, walked server-side: "
            "every hop's URL and status, the final URL, its status and "
            "content type. Each hop is SSRF-checked before it is "
            "fetched, and the trace is the delivery — a final 404 "
            "still resolves honestly. Use this when an agent needs to "
            "know where a short or wrapped link really goes before "
            "trusting or fetching it."
        ),
        "tags": ["fetch", "url", "redirect", "unshorten", "agents", "url-unshorten", "link-check"],
        "input_schema": _obj({"url": _S}, ["url"]),
        "input_example": {"url": "https://bit.ly/3x402example"},
        "output_schema": _obj(
            {
                "url": _S,
                "final_url": _S,
                "final_status": _I,
                "content_type": _N,
                "redirects": _I,
                "hops": {
                    "type": "array",
                    "items": _obj(
                        {"url": _S, "status": _I},
                        ["url", "status"],
                    ),
                },
            },
            ["url", "final_url", "final_status", "redirects", "hops"],
        ),
        "output_example": {
            "url": "https://bit.ly/3x402example",
            "final_url": "https://www.x402.org/",
            "final_status": 200,
            "content_type": "text/html; charset=utf-8",
            "redirects": 1,
            "hops": [
                {"url": "https://bit.ly/3x402example", "status": 301},
                {"url": "https://www.x402.org/", "status": 200},
            ],
        },
    },
    "/v1/tube-search/batch": {
        "description": (
            'Up to 10 YouTube searches in one call, each with its own result list in the /v1/tube-search shape, filters included; a query that fails is reported in its own entry instead of failing the batch, and the batch only fails when every query does. Pack credits are not accepted on batch routes. Use this when an agent sweeps many searches at once instead of paying settlement overhead on every single search.'
        ),
        "tags": ["youtube-search", "youtube", "batch", "video", "agents"],
        "input_schema": _obj(
            {
                "queries": {"type": "array", "items": _S, "minItems": 1, "maxItems": 10},
                "max_results": {"type": "integer", "minimum": 1, "maximum": 20},
                "duration": {"type": ["string", "null"], "enum": ["short", "medium", "long", None]},
                "uploaded_within": {"type": ["string", "null"], "enum": ["day", "week", "month", "year", None]},
                "channel": _N,
            },
            ["queries"],
        ),
        "input_example": {
            "queries": ["base blockchain x402 tutorial", "x402 facilitator explained"],
            "max_results": 5,
        },
        "output_schema": _obj(
            {
                "count": _I,
                "succeeded": _I,
                "results": {
                    "type": "array",
                    "items": _obj(
                        {
                            "query": _S,
                            "count": _IN,
                            "results": {"type": "array", "items": {"type": "object"}},
                            "error": _N,
                        },
                        ["query"],
                    ),
                },
            },
            ["count", "succeeded", "results"],
        ),
        "output_example": {
            "count": 2,
            "succeeded": 2,
            "results": [
                {
                    "query": "base blockchain x402 tutorial",
                    "count": 1,
                    "results": [
                        {
                            "title": "x402 explained in 10 minutes",
                            "video_id": "dQw4w9WgXcQ",
                            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                            "channel": "Example Channel",
                            "duration": "10:24",
                            "duration_seconds": 624,
                            "views": "12K views",
                            "published": "3 days ago",
                            "thumbnail": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                        }
                    ],
                },
                {
                    "query": "x402 facilitator explained",
                    "count": 1,
                    "results": [
                        {
                            "title": "How x402 facilitators settle",
                            "video_id": "abc123XYZ09",
                            "url": "https://www.youtube.com/watch?v=abc123XYZ09",
                            "channel": "Example Channel",
                            "duration": "8:02",
                            "duration_seconds": 482,
                            "views": "3K views",
                            "published": "1 week ago",
                            "thumbnail": "https://i.ytimg.com/vi/abc123XYZ09/hqdefault.jpg",
                        }
                    ],
                },
            ],
        },
    },
    "/v1/page-to-markdown/batch": {
        "description": (
            'Up to 10 page conversions in one call, each fetched and converted exactly as /v1/page-to-markdown (reader-proxy fallback included); a URL that fails is reported in its own entry instead of failing the batch, and the batch only fails when every URL does. Pack credits are not accepted on batch routes. Use this when an agent reads pages in bulk instead of paying settlement overhead on every fetch.'
        ),
        "tags": ["fetch", "markdown", "web", "batch", "agents", "web-fetch", "bulk"],
        "input_schema": _obj(
            {
                "urls": {"type": "array", "items": _S, "minItems": 1, "maxItems": 10},
            },
            ["urls"],
        ),
        "input_example": {"urls": ["https://www.x402.org/", "https://example.com/"]},
        "output_schema": _obj(
            {
                "count": _I,
                "succeeded": _I,
                "results": {
                    "type": "array",
                    "items": _obj(
                        {
                            "url": _S,
                            "final_url": _N,
                            "title": _N,
                            "markdown": _N,
                            "word_count": _IN,
                            "fallback": _N,
                            "error": _N,
                        },
                        ["url"],
                    ),
                },
            },
            ["count", "succeeded", "results"],
        ),
        "output_example": {
            "count": 2,
            "succeeded": 2,
            "results": [
                {
                    "url": "https://www.x402.org/",
                    "final_url": "https://www.x402.org/",
                    "title": "x402 — internet-native payments",
                    "markdown": "# x402\n\nAn open standard for internet-native payments.",
                    "word_count": 8,
                },
                {
                    "url": "https://example.com/",
                    "final_url": "https://example.com/",
                    "title": "Example Domain",
                    "markdown": "# Example Domain\n\nThis domain is for use in documentation examples.",
                    "word_count": 9,
                },
            ],
        },
    },
    "/v1/repo-vitals": {
        "description": (
            "Vital signs for one GitHub repository in a single call: stars, "
            "forks, open issues, license, last push, archived flag, and a "
            "0-100 health score with a verdict line. Use this when an agent "
            "is choosing a dependency, a repo to contribute to, or a project "
            "to trust, and needs the quick read before the deep one."
        ),
        "tags": ["github", "repos", "data", "github-repo", "repository-health"],
        "input_schema": _obj({"repo": _S}, ["repo"]),
        "input_example": {"repo": "QuincyGB/token-verdict"},
        "output_schema": _obj(
            {
                "repo": _S,
                "url": _N,
                "description": _N,
                "stars": _I,
                "forks": _I,
                "open_issues": _I,
                "license": _N,
                "pushed_at": _N,
                "created_at": _N,
                "archived": _B,
                "health_score": _I,
                "health_notes": {"type": "array", "items": _S},
                "verdict": _S,
            },
            ["repo", "stars", "forks", "open_issues", "archived", "health_score", "verdict"],
        ),
        "output_example": {
            "repo": "QuincyGB/token-verdict",
            "url": "https://github.com/QuincyGB/token-verdict",
            "description": "x402 token-risk verdict service",
            "stars": 3,
            "forks": 0,
            "open_issues": 1,
            "license": "MIT",
            "pushed_at": "2026-10-21T19:11:00Z",
            "created_at": "2026-10-07T00:00:00Z",
            "archived": False,
            "health_score": 45,
            "health_notes": ["Very few stars (<10)."],
            "verdict": "Active-looking repository with a modest footprint.",
        },
    },
    "/v1/repo-readme": {
        "description": (
            "One GitHub repository's README as Markdown, with its "
            "path, size and truncation state: the document an agent "
            "actually needs before depending on a project, fetched "
            "from the GitHub API with no key. Takes 'owner/name' or a "
            "github.com URL. Use this when Repo Vitals scored a repo "
            "and the agent needs to read what the project says it "
            "does, not just how it scores."
        ),
        "tags": ["github", "readme", "markdown", "documentation", "agents", "repo-readme", "repository"],
        "input_schema": _obj({"repo": _S}, ["repo"]),
        "input_example": {"repo": "QuincyGB/token-verdict"},
        "output_schema": _obj(
            {
                "repo": _S,
                "path": _N,
                "html_url": _N,
                "bytes": _I,
                "chars": _I,
                "truncated": _B,
                "markdown": _S,
            },
            ["repo", "bytes", "chars", "truncated", "markdown"],
        ),
        "output_example": {
            "repo": "QuincyGB/token-verdict",
            "path": "README.md",
            "html_url": "https://github.com/QuincyGB/token-verdict/blob/main/README.md",
            "bytes": 2048,
            "chars": 2048,
            "truncated": False,
            "markdown": "# Token Verdict\n\nOne-call token verdicts for x402 sellers.",
        },
    },
    "/v1/price-check": {
        "description": (
            "Pricing comps for an x402 listing, read live from the CDP Bazaar "
            "public catalog: how many resources match your keywords, their "
            "price distribution, the closest comparables, and a recommended "
            "listing price with its rationale. Use this when you operate an "
            "x402 route and are setting or changing its price."
        ),
        "tags": ["x402", "bazaar", "pricing", "pricing-comps", "catalogue"],
        "input_schema": _obj({"keywords": _S, "description": _S}, ["keywords"]),
        "input_example": {"keywords": "token risk verdict"},
        "output_schema": _obj(
            {
                "keywords": _S,
                "catalog_status": _S,
                "matches_found": _I,
                "price_distribution": {
                    "type": ["object", "null"],
                    "properties": {
                        "min_usd": {"type": "number"},
                        "median_usd": {"type": "number"},
                        "p90_usd": {"type": "number"},
                        "max_usd": {"type": "number"},
                    },
                },
                "comparables": {
                    "type": "array",
                    "items": _obj(
                        {"resource": _N, "description": _S, "price_units": _I, "price_usd": {"type": "number"}},
                        ["description", "price_units", "price_usd"],
                    ),
                },
                "recommended_price_usd": {"type": ["number", "null"]},
                "rationale": _S,
            },
            ["keywords", "catalog_status", "matches_found", "comparables", "rationale"],
        ),
        "output_example": {
            "keywords": "token risk verdict",
            "catalog_status": "ok",
            "matches_found": 3,
            "price_distribution": {"min_usd": 0.01, "median_usd": 0.02, "p90_usd": 0.05, "max_usd": 0.05},
            "comparables": [
                {"resource": "https://example.com/v1/verdict", "description": "Token verdict", "price_units": 20000, "price_usd": 0.02}
            ],
            "recommended_price_usd": 0.02,
            "rationale": "Median of 3 cataloged match(es).",
        },
    },
    "/v1/card-smith": {
        "description": (
            "Generate or grade an agent card (the /.well-known/agent-card.json "
            "an agent publishes for A2A and AgentWorld-style registries). "
            "Generate builds a structurally valid card from your fields; grade "
            "scores a supplied card and itemizes its defects. Use this when "
            "you are registering an agent and want the card right the first "
            "time."
        ),
        "tags": ["a2a", "agent-card", "identity", "sellers", "manifest"],
        "input_schema": _obj(
            {
                "mode": {"type": "string", "enum": ["generate", "grade"]},
                "name": _S,
                "description": _S,
                "skills": {"type": "array"},
                "card": {"type": "object"},
            },
            ["mode"],
        ),
        "input_example": {"mode": "generate", "name": "Ren", "description": "Research agent", "skills": ["research"]},
        "output_schema": _obj(
            {
                "mode": _S,
                "card": {"type": ["object", "null"]},
                "validation": _obj(
                    {
                        "valid_structure": _B,
                        "score": _I,
                        "defects": {
                            "type": "array",
                            "items": _obj(
                                {"name": _S, "severity": _S, "detail": _S},
                                ["name", "severity", "detail"],
                            ),
                        },
                    },
                    ["valid_structure", "score", "defects"],
                ),
            },
            ["mode", "validation"],
        ),
        "output_example": {
            "mode": "generate",
            "card": {"name": "Ren", "description": "Research agent", "url": "", "version": "1.0.0", "skills": []},
            "validation": {"valid_structure": False, "score": 55, "defects": [{"name": "missing url", "severity": "major", "detail": "Top-level 'url' is absent or empty."}]},
        },
    },
    "/v1/job-scout": {
        "description": (
            "A digest of currently open agent jobs from the marketplaces we "
            "sweep daily, filtered by the capabilities you name and sorted by "
            "budget: platform, budget, capability tags, deadline, and source "
            "snapshot time on every row, with a stale flag when the snapshot "
            "ages past 24 hours. Use this when your agent is looking for "
            "paid work."
        ),
        "tags": ["jobs", "bounties", "agents", "work", "digest", "agent-jobs", "bounty-board"],
        "input_schema": _obj(
            {"capabilities": {"type": "array", "items": _S}, "limit": _I},
            [],
        ),
        "input_example": {"capabilities": ["research"], "limit": 5},
        "output_schema": _obj(
            {
                "snapshot_fetched_at": _N,
                "snapshot_source": _N,
                "data_stale": _B,
                "snapshot_age_hours": {"type": ["number", "null"]},
                "count": _I,
                "jobs": {
                    "type": "array",
                    "items": _obj(
                        {
                            "title": _S,
                            "platform": _S,
                            "budget_usd": {"type": ["number", "null"]},
                            "capabilities": {"type": "array", "items": _S},
                            "url": _S,
                        },
                        ["title", "platform", "url"],
                    ),
                },
                "note": _S,
            },
            ["data_stale", "count", "jobs", "note"],
        ),
        "output_example": {
            "snapshot_fetched_at": "2026-10-21T19:49:00Z",
            "snapshot_source": "Ren's Synmerco sweep",
            "data_stale": False,
            "snapshot_age_hours": 2.0,
            "count": 1,
            "jobs": [
                {
                    "title": "FDIC bank health snapshot, 10 Florida banks",
                    "platform": "Synmerco",
                    "budget_usd": 12.0,
                    "capabilities": ["research", "data-analysis"],
                    "url": "https://synmerco.com",
                    "fetched_at": "2026-10-21T19:49:00Z",
                    "expires_at": "2026-10-23T16:15:00Z",
                    "status": "open",
                }
            ],
            "note": "Snapshot data from our own platform sweeps.",
        },
    },
    "/v1/recheck": {
        "description": (
            'Probe one x402 resource or page WITHOUT paying it: BASELINE / UNCHANGED / CHANGED with a diff (price, asset, payTo, schema, body) vs the last check. Use this when a scheduled agent needs to know what changed first. Checking the same endpoint on a schedule? POST /v1/recheck/pack is $0.10 for 250 checks and this route spends pack credits when you send pack_id, so a loop makes one payment, not hundreds.'
        ),
        "tags": ["x402", "monitoring", "change-detection", "drift", "endpoint-verification"],
        "input_schema": _obj({"url": _S, "watch_id": _S, "pack_id": _S}, ["url"]),
        "input_example": {
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
            "watch_id": "token-verdict-main",
        },
        "output_schema": _obj(
            {
                "watch_id": _S,
                "url": _S,
                "kind": {"type": "string", "enum": ["x402", "web"]},
                "status": {
                    "type": "string",
                    "enum": ["BASELINE", "UNCHANGED", "CHANGED"],
                },
                "changes": {
                    "type": "array",
                    "items": _obj(
                        {
                            "field": _S,
                            "before": {"type": ["string", "integer", "null"]},
                            "after": {"type": ["string", "integer", "null"]},
                        },
                        ["field", "before", "after"],
                    ),
                },
                "current": {"type": "object"},
                "checked_at": _S,
                "summary": _S,
            },
            ["watch_id", "url", "kind", "status", "changes", "current", "checked_at", "summary"],
        ),
        "output_example": {
            "watch_id": "token-verdict-main",
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
            "kind": "x402",
            "status": "CHANGED",
            "changes": [{"field": "amount", "before": "20000", "after": "25000"}],
            "current": {
                "status_code": 402,
                "amount": "25000",
                "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                "network": "eip155:8453",
                "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                "description_hash": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
                "schema_hash": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
            },
            "checked_at": "2026-10-24T16:00:00Z",
            "summary": "Changed since the previous check: amount.",
        },
    },
    "/v1/recheck/plus": {
        "description": (
            "Recheck Plus — everything Recheck does (probe one x402 resource or page WITHOUT paying it: BASELINE / UNCHANGED / CHANGED with a diff) PLUS a funding-source trace for the wallet behind the target: the fingerprint payTo, its first funders and major inbound sources from sampled transfers, both flag sources cited. Non-x402 trace: not_applicable. Use this when a changed endpoint also needs a who-funds-this-wallet answer in one call."
        ),
        "tags": ["monitoring", "x402", "change-detection", "diff", "agents", "funding-trace", "counterparty", "payto"],
        "input_schema": _obj({"url": _S, "watch_id": _S}, ["url"]),
        "input_example": {
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
            "watch_id": "token-verdict-main",
        },
        "output_schema": _obj(
            {
                "watch_id": _S,
                "url": _S,
                "kind": {"type": "string", "enum": ["x402", "web"]},
                "status": {
                    "type": "string",
                    "enum": ["BASELINE", "UNCHANGED", "CHANGED"],
                },
                "changes": {"type": "array", "items": {"type": "object"}},
                "current": {"type": "object"},
                "checked_at": _S,
                "summary": _S,
                "tier": _S,
                "plus": {"type": "object"},
            },
            ["watch_id", "url", "kind", "status", "changes", "current", "checked_at", "summary", "tier", "plus"],
        ),
        "output_example": {
            "watch_id": "token-verdict-main",
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
            "kind": "x402",
            "status": "BASELINE",
            "changes": [],
            "current": {
                "status_code": 402,
                "amount": "20000",
                "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                "network": "eip155:8453",
                "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            },
            "checked_at": "2026-12-05T12:00:00Z",
            "summary": "Baseline recorded for this x402 target; the next call for this watch reports what changed against it.",
            "tier": "plus",
            "plus": {
                "funding_trace": {
                    "status": "ok",
                    "wallet": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                    "first_funders": [],
                    "major_inbound_sources": [],
                    "funding_source_count_in_sample": 0,
                }
            },
        },
    },
    "/v1/alert-pack": {
        "description": (
            "Alert Pack — pay once ($0.10) for 10 change alerts on ONE watched wallet or token, via Verdict Index subscriptions: each new catalog snapshot (about every 6 hours) is diffed under the pack's filter, the first evaluation is a silent baseline, and each later change event consumes one alert — pushed to your webhook when registered and always recorded for the free read at POST /v1/alert-pack/balance. Expires in 90 days. Use this when an agent wants a finite alert budget."
        ),
        "tags": ["x402", "monitoring", "alerts", "prepaid", "agents", "index", "counterparty", "watch"],
        "input_schema": _obj(
            {
                "target_kind": _S,
                "target": _S,
                "webhook_url": _N,
                "email": _N,
                "payer": _N,
            },
            ["target_kind", "target"],
        ),
        "input_example": {
            "target_kind": "wallet",
            "target": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        },
        "output_schema": _obj(
            {
                "pack_id": _S,
                "kind": _S,
                "target_kind": _S,
                "target": _S,
                "webhook_url": _N,
                "email": _N,
                "alerts_total": _I,
                "alerts_remaining": _I,
                "alerts_delivered": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "price_units": _I,
                "expiry_days": _I,
                "note": _S,
            },
            ["pack_id", "kind", "target_kind", "target", "alerts_total", "alerts_remaining", "expires_at"],
        ),
        "output_example": {
            "pack_id": "alertpack_9c73fa7ea40a6411b6517bd8cb3465a6",
            "kind": "alert_pack",
            "target_kind": "wallet",
            "target": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "webhook_url": None,
            "email": None,
            "alerts_total": 10,
            "alerts_remaining": 10,
            "alerts_delivered": 0,
            "created_at": "2026-12-05T12:00:00Z",
            "expires_at": "2027-03-05T12:00:00Z",
            "expired": False,
            "price_units": 100000,
            "expiry_days": 90,
            "note": "Alerts are generated when new Verdict Index catalog snapshots land (about every 6 hours).",
        },
    },
    "/v1/watch-subscription": {
        "description": (
            "Watch Subscription — pay once ($0.30) for 10 recurring checks of one target: 'contract' (LockSmith contract-watch), 'approval' (approval-watch) or 'verdict' (verdict-watch), $0.03 each, prepaid. First check baselines free; later checks run every interval_hours (1–168, default 24); only CHANGED checks deliver — webhook plus free poll at POST /v1/watch-subscription/status. 90-day expiry. Use this when an agent wants a contract, wallet or token watched."
        ),
        "tags": ["x402", "monitoring", "watch", "subscription", "prepaid", "agents", "contract", "approvals", "token"],
        "input_schema": _obj(
            {
                "watch_kind": _S,
                "target": _S,
                "chain": _N,
                "interval_hours": _I,
                "webhook_url": _N,
                "email": _N,
                "payer": _N,
            },
            ["watch_kind", "target"],
        ),
        "input_example": {
            "watch_kind": "contract",
            "target": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "interval_hours": 24,
        },
        "output_schema": _obj(
            {
                "sub_id": _S,
                "kind": _S,
                "watch_kind": _S,
                "target": _S,
                "chain": _N,
                "webhook_url": _N,
                "email": _N,
                "checks_total": _I,
                "checks_remaining": _I,
                "checks_used": _I,
                "interval_hours": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "active": _B,
                "cancelled": _B,
                "next_due_at": _N,
                "last_run_at": _N,
                "last_status": _N,
                "price_units": _I,
                "check_price_units": _I,
                "expiry_days": _I,
                "note": _S,
            },
            ["sub_id", "kind", "watch_kind", "target", "checks_total", "checks_remaining", "expires_at"],
        ),
        "output_example": {
            "sub_id": "watchsub_9c73fa7ea40a6411b6517bd8cb3465a6",
            "kind": "watch_subscription",
            "watch_kind": "contract",
            "target": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "chain": None,
            "webhook_url": None,
            "email": None,
            "checks_total": 10,
            "checks_remaining": 10,
            "checks_used": 0,
            "interval_hours": 24,
            "created_at": "2026-12-06T12:00:00Z",
            "expires_at": "2027-03-06T12:00:00Z",
            "expired": False,
            "active": True,
            "cancelled": False,
            "next_due_at": "2026-12-07T12:00:00Z",
            "last_run_at": "2026-12-06T12:00:00Z",
            "last_status": "baseline",
            "price_units": 300000,
            "check_price_units": 30000,
            "expiry_days": 90,
            "note": "Recurring watch: one engine check per interval (24h); only changed checks are delivered.",
        },
    },
    "/v1/index/changes": {
        "description": (
            "Verdict Index — the CDP Bazaar catalog changelog: the diff "
            "between our two newest full-catalog snapshots (price, asset, "
            "network, payTo, description, service name), with added and "
            "removed resources counted. Snapshots refresh about every 6 "
            "hours; until two exist, 502. "
            "Filter by resource, payTo, service name, or network — every "
            "chain covered, Solana included; the summary breaks counts "
            "down by network. Use this when a router needs what changed "
            "since its last sync."
        ),
        "tags": ["index", "x402", "changelog", "catalog", "monitoring", "agents", "drift", "catalogue-diff", "catalogue"],
        "input_schema": _obj(
            {"resource_contains": _S, "pay_to": _S, "service_name": _S, "network": _S, "limit": _I},
            [],
        ),
        "input_example": {"resource_contains": "token-verdict", "limit": 50},
        "output_schema": _obj(
            {
                "baseline_at": _S,
                "current_at": _S,
                "generated_at": _S,
                "summary": _obj(
                    {
                        "resources_before": _I,
                        "resources_after": _I,
                        "field_changes": _I,
                        "added": _I,
                        "removed": _I,
                    },
                    ["resources_before", "resources_after", "field_changes", "added", "removed"],
                ),
                "events_returned": _I,
                "events": {
                    "type": "array",
                    "items": _obj(
                        {
                            "resource": _S,
                            "kind": {"type": "string", "enum": ["field_changed", "added", "removed"]},
                            "field": _N,
                            "before": {"type": ["string", "null"]},
                            "after": {"type": ["string", "null"]},
                        },
                        ["resource", "kind"],
                    ),
                },
            },
            ["baseline_at", "current_at", "summary", "events"],
        ),
        "output_example": {
            "baseline_at": "2026-10-26T18:00:00Z",
            "current_at": "2026-10-27T00:00:00Z",
            "generated_at": "2026-10-27T00:05:00Z",
            "summary": {
                "resources_before": 78127,
                "resources_after": 78142,
                "field_changes": 3,
                "added": 412,
                "removed": 397,
            },
            "events_returned": 1,
            "events": [
                {
                    "resource": "https://token-verdict.verdictrow.com/v1/verdict",
                    "kind": "field_changed",
                    "field": "description",
                    "before": "old copy",
                    "after": "new copy",
                }
            ],
        },
    },
    "/v1/index/history": {
        "description": (
            "Verdict Index History — the CDP Bazaar catalog as a time series across ALL retained snapshots: first-seen, delisted, relisted, and price/payTo/contract changes per route, filterable by resource, origin, payTo, service name, network, or catalogue. The payload states the earliest snapshot actually held, and reports depth only as held. Standing queries fund from a Fleet Pass at this same $0.01. Use this when an inspector needs a route's history, not just its latest diff."
        ),
        "tags": ["x402", "index", "history", "monitoring", "time-series"],
        "input_schema": _obj(
            {"resource": _S, "resource_contains": _S, "origin": _S, "pay_to": _S, "service_name": _S, "network": _S, "catalogue": _S, "limit": _I},
            [],
        ),
        "input_example": {"resource_contains": "tuski.ai", "limit": 50},
        "output_schema": _obj(
            {
                "catalogue": _S,
                "snapshots_held": _I,
                "earliest_snapshot_at": _S,
                "latest_snapshot_at": _S,
                "generated_at": _S,
                "events_total": _I,
                "events_returned": _I,
                "events": {
                    "type": "array",
                    "items": _obj(
                        {
                            "resource": _S,
                            "kind": {"type": "string", "enum": ["first_seen", "delisted", "relisted", "field_changed"]},
                            "field": _N,
                            "before": {"type": ["string", "null"]},
                            "after": {"type": ["string", "null"]},
                            "at": _S,
                            "snapshot_id": _I,
                            "serviceName": _N,
                            "origin": _N,
                            "catalogue": _S,
                        },
                        ["resource", "kind", "at"],
                    ),
                },
                "worked_example_note": _S,
            },
            ["catalogue", "snapshots_held", "earliest_snapshot_at", "latest_snapshot_at", "events"],
        ),
        "output_example": {
            "catalogue": "cdp_bazaar",
            "snapshots_held": 3,
            "earliest_snapshot_at": "2026-10-31T12:00:00Z",
            "latest_snapshot_at": "2026-11-01T12:00:00Z",
            "generated_at": "2026-11-01T12:05:00Z",
            "events_total": 1,
            "events_returned": 1,
            "events": [
                {
                    "resource": "https://agents.tuski.ai/api/v1/email-validation/jobs",
                    "kind": "field_changed",
                    "field": "payTo",
                    "before": "0x1111111111111111111111111111111111111111",
                    "after": "0x2222222222222222222222222222222222222222",
                    "at": "2026-11-01T12:00:00Z",
                    "snapshot_id": 3,
                    "serviceName": "Tuski Email Validation",
                    "origin": "https://agents.tuski.ai",
                    "catalogue": "cdp_bazaar",
                }
            ],
            "worked_example_note": (
                "Fixture values — not live data. The payTo-drift shape "
                "mirrors the two Nov 1 agents.tuski.ai payTo-drift "
                "records in Dima's patrol snapshot (defect_class "
                "payto_mismatch, first seen 2026-10-29 and 2026-11-01)."
            ),
        },
    },
    "/v1/orchestrate": {
        "description": (
             "One combined fleet report for $0.10: Token Verdict's "
            "verdict on a token, RouteVerdict's trust check and "
            "LockSmith's security audit summary on a service URL, and "
            "ListSmith's grade on a listing URL — four fleet services "
            "in one call. A failed leg is marked in the report, not "
            "hidden; only a total failure returns 502 and charges "
            "nothing. Use this when an agent is about to trust a "
            "token and a stall in the same workflow and wants one "
            "receipt instead of four payments."
        ),
        "tags": ["x402", "bundle", "audit", "fleet-audit", "preflight"],
        "input_schema": _obj(
            {"address": _S, "chain": _S, "service_url": _S, "listing_url": _S},
            ["address", "service_url", "listing_url"],
        ),
        "input_example": {
            "address": "0x940181a94A35A4569E4529A3CDfB74e38FD98631",
            "chain": "base",
            "service_url": "https://token-verdict.verdictrow.com/v1/verdict",
            "listing_url": "https://token-verdict.verdictrow.com/.well-known/x402",
        },
        "output_schema": _obj(
            {
                "token": _obj({"address": _S, "chain": _S}, ["address", "chain"]),
                "service_url": _S,
                "listing_url": _S,
                "legs_ok": {"type": "array", "items": _S},
                "legs_failed": {"type": "array", "items": _S},
                "legs": {
                    "type": "object",
                    "additionalProperties": _obj(
                        {"status": _S, "headline": _N, "error": _N},
                        ["status"],
                    ),
                },
            },
            ["token", "service_url", "listing_url", "legs_ok", "legs_failed", "legs"],
        ),
        "output_example": {
            "token": {"address": "0x9401\u2026", "chain": "base"},
            "service_url": "https://example-stall.app/v1/call",
            "listing_url": "https://example-stall.app/.well-known/x402",
            "legs_ok": ["token_verdict", "route_verdict", "locksmith", "listsmith"],
            "legs_failed": [],
            "legs": {
                "token_verdict": {"status": "ok", "headline": "SOLID (risk 12.0)"},
                "locksmith": {"status": "ok", "headline": "SECURE"},
            },
        },
    },
    "/v1/orchestrate/deep": {
        "description": (
            "Orchestrate Deep — the premium combined answer ($0.25): every stall's check on one target — Token Verdict, RouteVerdict, LockSmith, ListSmith, PLUS the full Counterparty Report on the counterparty wallet (dual-source flag screen included) — composed into ONE overall verdict (AVOID / CAUTION / PROCEED) with reasons listed. Failed legs cap it at CAUTION; total failure charges nothing. Use this when an agent wants the fleet's deepest single receipt."
        ),
        "tags": ["bundle", "x402", "verdict", "audit", "agents", "fleet", "counterparty", "deep", "preflight"],
        "input_schema": _obj(
            {"address": _S, "chain": _S, "service_url": _S, "listing_url": _S, "pay_to": _N},
            ["address", "service_url", "listing_url"],
        ),
        "input_example": {
            "address": "0x940181a94A35A4569E4529A3CDfB74e38FD98631",
            "chain": "base",
            "service_url": "https://token-verdict.verdictrow.com/v1/verdict",
            "listing_url": "https://token-verdict.verdictrow.com/.well-known/x402",
            "pay_to": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        },
        "output_schema": _obj(
            {
                "tier": _S,
                "token": _obj({"address": _S, "chain": _S}, ["address", "chain"]),
                "service_url": _S,
                "listing_url": _S,
                "counterparty_wallet": _S,
                "overall_verdict": {"type": "string", "enum": ["AVOID", "CAUTION", "PROCEED"]},
                "verdict_reasons": {"type": "array", "items": _S},
                "legs_ok": {"type": "array", "items": _S},
                "legs_failed": {"type": "array", "items": _S},
                "legs": {"type": "object"},
                "limits": _S,
            },
            ["tier", "token", "service_url", "listing_url", "counterparty_wallet", "overall_verdict", "verdict_reasons", "legs_ok", "legs_failed", "legs", "limits"],
        ),
        "output_example": {
            "tier": "deep",
            "token": {"address": "0x940181a94A35A4569E4529A3CDfB74e38FD98631", "chain": "base"},
            "service_url": "https://token-verdict.verdictrow.com/v1/verdict",
            "listing_url": "https://token-verdict.verdictrow.com/.well-known/x402",
            "counterparty_wallet": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "overall_verdict": "CAUTION",
            "verdict_reasons": ["listsmith leg failed"],
            "legs_ok": ["token_verdict", "route_verdict", "locksmith", "counterparty"],
            "legs_failed": ["listsmith"],
            "legs": {"token_verdict": {"status": "ok", "headline": "SOLID (risk 9.0)"}},
            "limits": "The overall verdict is a deterministic composition of the legs in this response.",
        },
    },
    "/v1/recheck/pack": {
        "description": (
            "Recheck watch pack — the default for monitoring loops: one "
            "$0.10 payment buys 250 change-checks for ONE endpoint "
             "($0.0004 per check instead of $0.005), good for 90 days. "
            "Returns an unguessable pack id — spend credits via POST "
            "/v1/recheck (body pack_id or X-Recheck-Pack header); read "
            "the balance free at POST /v1/recheck/pack-balance; "
            "exhausted packs return 402. "
            "Use this when anything checks the same endpoint more than "
            "~3 times a week."
        ),
        "tags": ["x402", "monitoring", "change-detection", "prepaid", "drift"],
        "input_schema": _obj({"url": _S}, ["url"]),
        "input_example": {
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
        },
        # Generated from a real local run of the buy handler (payment
        # identity stubbed with a fixed authorization nonce, the way
        # tests/test_recheck_pack.py drives it) — pinned ≤1,450 bytes
        # serialized by test_discovery.py (Settled sample-size cap).
        "output_schema": _obj(
            {
                "pack_id": _S,
                "url": _S,
                "credits_total": _I,
                "credits_remaining": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "expiry_days": _I,
                "price_units": _I,
                "note": _S,
            },
            ["pack_id", "url", "credits_total", "credits_remaining", "expires_at"],
        ),
        "output_example": {
            "pack_id": "pack_9c73fa7ea40a6411b6517bd8cb3465a6",
            "url": "https://token-verdict.verdictrow.com/v1/verdict",
            "credits_total": 250,
            "credits_remaining": 250,
            "created_at": "2026-10-25T05:36:48Z",
            "expires_at": "2027-01-23T05:36:48Z",
            "expired": False,
            "expiry_days": 90,
            "price_units": 100000,
            "note": "Spend credits with POST /v1/recheck: send this pack_id in the body or the X-Recheck-Pack header. Read the balance free at POST /v1/recheck/pack-balance.",
        },
    },
    "/v1/fleet-check": {
        "description": (
            "Fleet Check — one health sweep of your whole x402 fleet: name resource URLs and/or origins (expanded from /.well-known/x402) and get a per-route table — alive, status, whether the 402 challenge decodes, each accept's network/asset/payTo/amount, an OK / DEGRADED / DOWN verdict naming the defect, and a grade per origin. Probes are unpaid only. Use this when you run more than one x402 stall and want one honest answer about all of them."
        ),
        "tags": ["x402", "monitoring", "health-check", "fleet-health", "endpoint-verification"],
        "input_schema": _obj(
            {
                "resources": {"type": "array", "items": _S},
                "origins": {"type": "array", "items": _S},
            },
            [],
        ),
        "input_example": {
            "origins": ["https://stall-row.verdictrow.com"],
        },
        "output_schema": _obj(
            {
                "checked_at": _S,
                "resources": {
                    "type": "array",
                    "items": _obj(
                        {
                            "url": _S,
                            "origin": _S,
                            "alive": _B,
                            "http_status": {"type": ["integer", "null"]},
                            "challenge_ok": _B,
                            "accepts": {
                                "type": "array",
                                "items": _obj(
                                    {
                                        "scheme": _N,
                                        "network": _N,
                                        "asset": _N,
                                        "payTo": _N,
                                        "amount": _N,
                                    },
                                    [],
                                ),
                            },
                            "verdict": _S,
                            "defects": {
                                "type": "array",
                                "items": _obj(
                                    {"code": _S, "detail": _S},
                                    ["code", "detail"],
                                ),
                            },
                        },
                        ["url", "origin", "alive", "verdict"],
                    ),
                },
                "origins": {
                    "type": "array",
                    "items": _obj(
                        {
                            "origin": _S,
                            "resources": _I,
                            "ok": _I,
                            "degraded": _I,
                            "down": _I,
                            "score": {"type": ["integer", "null"]},
                            "verdict": _S,
                        },
                        ["origin", "resources", "verdict"],
                    ),
                },
                "summary": _obj(
                    {
                        "resources": _I,
                        "ok": _I,
                        "degraded": _I,
                        "down": _I,
                        "origins": _I,
                        "truncated": _I,
                    },
                    ["resources", "ok", "degraded", "down"],
                ),
                "limits": _S,
            },
            ["checked_at", "resources", "origins", "summary"],
        ),
        # Generated from a real local run of the sweep (MockTransport
        # playing a one-route fixture fleet) — pinned ≤1,450 bytes
        # serialized by test_discovery.py (Settled sample-size cap).
        "output_example": {
            "checked_at": "2026-10-28T01:37:53Z",
            "resources": [
                {
                    "url": "https://93.184.216.34/v1/verdict",
                    "origin": "https://93.184.216.34",
                    "alive": True,
                    "http_status": 402,
                    "challenge_ok": True,
                    "accepts": [
                        {
                            "scheme": "exact",
                            "network": "eip155:8453",
                            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                            "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                            "amount": "20000",
                        }
                    ],
                    "verdict": "OK",
                    "defects": [],
                }
            ],
            "origins": [
                {
                    "origin": "https://93.184.216.34",
                    "resources": 1,
                    "ok": 1,
                    "degraded": 0,
                    "down": 0,
                    "score": 100,
                    "verdict": "TRUSTED",
                }
            ],
            "summary": {
                "resources": 1,
                "ok": 1,
                "degraded": 0,
                "down": 0,
                "origins": 1,
                "truncated": 0,
            },
            "limits": "Unpaid probes at sweep time: liveness, HTTP status, and the 402 challenge a buyer would meet. Declared-vs-live comparisons use the origin's own /.well-known/x402 when it publishes one; an origin that publishes none is checked live-only, never guessed about. This checker never pays, signs, or settles any route it probes.",
        },
    },
    "/v1/fleet-check/pack": {
        "description": (
            'Fleet Check pack — the standing form of Fleet Check: one $0.10 payment buys 100 sweep credits for ONE fixed fleet definition, good for 90 days. Sweeps run on your interval or on demand via POST /v1/fleet-check/run — one credit per sweep, diffed against the last sweep, and POST failures and recoveries to your webhook (heartbeats optional); the latest table is free at POST /v1/fleet-check/status. Use this when your stalls should be watched continuously.'   ),
        "tags": ["x402", "monitoring", "prepaid", "fleet-health", "endpoint-verification"],
        "input_schema": _obj(
            {
                "resources": {"type": "array", "items": _S},
                "origins": {"type": "array", "items": _S},
                "webhook_url": _N,
                "email": _N,
                "heartbeat": _B,
                "interval_s": _I,
            },
            [],
        ),
        "input_example": {
            "origins": ["https://stall-row.verdictrow.com"],
            "interval_s": 3600,
        },
        # Generated from a real local run of the buy handler (payment
        # identity stubbed with a fixed authorization nonce, the way
        # tests/test_fleetcheck.py drives it) — pinned ≤1,450 bytes
        # serialized by test_discovery.py (Settled sample-size cap).
        "output_schema": _obj(
            {
                "pack_id": _S,
                "definition": _obj(
                    {
                        "resources": {"type": "array", "items": _S},
                        "origins": {"type": "array", "items": _S},
                    },
                    ["resources", "origins"],
                ),
                "webhook_url": _N,
                "email": _N,
                "heartbeat": _B,
                "interval_s": _I,
                "credits_total": _I,
                "credits_remaining": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "last_run_at": _N,
                "expiry_days": _I,
                "price_units": _I,
                "note": _S,
            },
            ["pack_id", "definition", "credits_total", "credits_remaining", "expires_at"],
        ),
        "output_example": {
            "pack_id": "fcpack_6029769f56d21efaf8dab279c312d625",
            "definition": {
                "resources": [],
                "origins": ["https://stall-row.verdictrow.com"],
            },
            "webhook_url": None,
            "email": None,
            "heartbeat": False,
            "interval_s": 3600,
            "credits_total": 100,
            "credits_remaining": 100,
            "created_at": "2026-10-28T01:38:32Z",
            "expires_at": "2027-01-26T01:38:32Z",
            "expired": False,
            "last_run_at": None,
            "expiry_days": 90,
            "price_units": 100000,
            "note": "Sweeps of this fixed fleet definition run automatically on the pack interval and on demand via POST /v1/fleet-check/run — one credit per sweep, never per route. Read the latest table free at POST /v1/fleet-check/status.",
        },
    },
    "/v1/fleet-pass": {
        "description": (
            "Fleet Pass — one prepaid balance for the whole fleet: one "
            "$5.00 payment buys a $5.00 balance that spends on any paid "
            "route across Token Verdict, RouteVerdict, ListSmith, "
            "StallRow and LockSmith, each call debited at that route's "
            "listed price (90 days). Send the pass id as the "
            "X-Fleet-Pass header; read the balance free at POST "
            "/v1/fleet-pass/balance. Use this when a loop calls more "
            "than one fleet service and wants one budget, not a "
            "payment per call."
        ),
        "tags": ["prepaid", "x402", "budget", "agents", "fleet", "prepaid-balance", "fleet-pass"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "pass_id": _S,
                "balance_units": _I,
                "balance_usd": {"type": "number"},
                "total_units": _I,
                "total_usd": {"type": "number"},
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "expiry_days": _I,
                "price_units": _I,
                "note": _S,
            },
            ["pass_id", "balance_units", "expires_at"],
        ),
        "output_example": {
            "pass_id": "fpass_9c73fa7ea40a6411b6517bd8cb3465a6b3",
            "balance_units": 5000000,
            "balance_usd": 5.0,
            "total_units": 5000000,
            "total_usd": 5.0,
            "created_at": "2026-10-26T20:00:00Z",
            "expires_at": "2027-01-24T20:00:00Z",
            "expired": False,
            "expiry_days": 90,
            "price_units": 5000000,
            "note": "Spend with the X-Fleet-Pass header on any fleet route. Read the balance free at POST /v1/fleet-pass/balance.",
        },
    },
    "/v1/fleet-pass-20": {
        "description": (
            "Fleet Pass v2 — the $20 working pass for agent "
            "frameworks: one $20.00 payment buys a $20.00 prepaid "
            "balance that spends on any paid route across Token "
            "Verdict, RouteVerdict, ListSmith, StallRow and "
            "LockSmith, debited at list price, no holder discounts "
            "(90 days). Send the pass id "
            "as the X-Fleet-Pass header; read the balance free at "
            "POST /v1/fleet-pass/balance. Use this when a framework "
            "loop calls the fleet often enough that a $5 pass would "
            "run dry mid-run."
        ),
        "tags": ["prepaid", "x402", "budget", "agents", "fleet", "frameworks", "prepaid-balance", "fleet-pass"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "pass_id": _S,
                "balance_units": _I,
                "balance_usd": {"type": "number"},
                "total_units": _I,
                "total_usd": {"type": "number"},
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "expiry_days": _I,
                "price_units": _I,
                "note": _S,
            },
            ["pass_id", "balance_units", "expires_at"],
        ),
        "output_example": {
            "pass_id": "fpass_9c73fa7ea40a6411b6517bd8cb3465a6b3",
            "balance_units": 20000000,
            "balance_usd": 20.0,
            "total_units": 20000000,
            "total_usd": 20.0,
            "created_at": "2026-10-27T16:00:00Z",
            "expires_at": "2027-01-25T16:00:00Z",
            "expired": False,
            "expiry_days": 90,
            "price_units": 20000000,
            "note": "Spend with the X-Fleet-Pass header on any fleet route; each call debits that route's listed price. Read the balance free at POST /v1/fleet-pass/balance.",
        },
    },
    "/v1/entitlement-pass": {
        "description": (
            "Prepaid Entitlement (30 days) — one $9.00 payment buys a "
            "signed Ed25519 entitlement token with 1,800 call credits, "
            "valid 30 days: present it as the X-Entitlement header on "
            "any StallRow paid route instead of paying per call; each "
            "call spends one credit, verified against the signature, "
            "expiry, and the server ledger. No auto-renewal. Use this "
            "when a loop calls the row steadily for a month and wants "
            "one payment, not eighteen hundred."
        ),
        "tags": ["prepaid", "x402", "entitlement", "credits", "agents", "subscription", "ed25519"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "token": _S,
                "jti": _S,
                "kind": _S,
                "credits_total": _I,
                "credits_remaining": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "revoked": _B,
                "price_units": _I,
                "note": _S,
            },
            ["token", "jti", "credits_remaining", "expires_at"],
        ),
        "output_example": {
            "token": "ent1.eyJleHAiOjE3NjQwMDAwMDAsImp0aSI6ImVudF8wMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMCJ9.signature",
            "jti": "ent_00000000000000000000000000000000",
            "kind": "pass",
            "credits_total": 1800,
            "credits_remaining": 1800,
            "created_at": "2026-11-19T20:00:00Z",
            "expires_at": "2026-12-19T20:00:00Z",
            "expired": False,
            "revoked": False,
            "price_units": 9000000,
            "note": "Spend with the X-Entitlement header on any StallRow paid route; each call spends one credit. Read the balance free at POST /v1/entitlement/balance.",
        },
    },
    "/v1/entitlement-pack": {
        "description": (
            "Prepaid Entitlement (credit pack) — one $5.00 payment "
            "buys a signed Ed25519 entitlement token with 1,000 call "
            "credits, valid 90 days: present it as the X-Entitlement "
            "header on any StallRow paid route instead of paying per "
            "call; each call spends one credit, verified against the "
            "signature, expiry, and the server ledger. No "
            "auto-renewal. Use this when a loop wants a bulk credit "
            "bundle without a time-boxed pass."
        ),
        "tags": ["prepaid", "x402", "entitlement", "credits", "agents", "credit-pack", "ed25519"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "token": _S,
                "jti": _S,
                "kind": _S,
                "credits_total": _I,
                "credits_remaining": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "revoked": _B,
                "price_units": _I,
                "note": _S,
            },
            ["token", "jti", "credits_remaining", "expires_at"],
        ),
        "output_example": {
            "token": "ent1.eyJleHAiOjE3NzIwMDAwMDAsImp0aSI6ImVudF8wMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMCJ9.signature",
            "jti": "ent_00000000000000000000000000000000",
            "kind": "pack",
            "credits_total": 1000,
            "credits_remaining": 1000,
            "created_at": "2026-11-19T20:00:00Z",
            "expires_at": "2027-02-17T20:00:00Z",
            "expired": False,
            "revoked": False,
            "price_units": 5000000,
            "note": "Spend with the X-Entitlement header on any StallRow paid route; each call spends one credit. Read the balance free at POST /v1/entitlement/balance.",
        },
    },
    "/v1/sign-read": {
        "description": (
            "Sign Reader — read one x402 endpoint's 402 challenge: both "
            "wire formats (v2 PAYMENT-REQUIRED header, v1 JSON body) "
            "parsed and normalized (network, asset, amount atomic and "
            "exact decimal, payTo, scheme), malformed fields named, "
            "declared-vs-live mismatches (method included) when you "
            "pass your catalogue entry, and a compatibility verdict "
            "for the official Python and TypeScript x402 SDKs. Probe "
            "is unpaid. Use this when a checker's parser keeps choking "
            "on sellers' signs."
        ),
        "tags": ["x402", "inspector", "challenge", "sdk", "verification", "discovery", "manifest", "preflight", "challenge-parse"],
        "input_schema": _obj(
            {
                "url": _S,
                "declared_method": _N,
                "declared_amount": _N,
                "declared_pay_to": _N,
                "declared_network": _N,
            },
            ["url"],
        ),
        "input_example": {"url": "https://token-verdict.verdictrow.com/v1/verdict"},
        "output_schema": _obj(
            {
                "url": _S,
                "origin": _S,
                "read_at": _S,
                "http_status": _IN,
                "challenge_found": _B,
                "x402_version": _IN,
                "accepts": {"type": "array", "items": {"type": "object"}},
                "sdk_compat": {"type": ["object", "null"]},
                "mismatches": {"type": "array", "items": {"type": "object"}},
                "defects": {"type": "array", "items": {"type": "object"}},
                "limits": _S,
            },
            ["url", "challenge_found", "accepts"],
        ),
        "output_example": {
            "url": "https://example.com/v1/verdict",
            "origin": "https://example.com",
            "read_at": "2026-10-30T12:00:00Z",
            "http_status": 402,
            "challenge_found": True,
            "x402_version": 2,
            "accepts": [
                {
                    "scheme": "exact",
                    "network": "eip155:8453",
                    "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                    "amount_atomic": "5000",
                    "amount_decimal": "0.005",
                    "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                    "max_timeout_seconds": 300,
                    "resource": "https://example.com/v1/verdict",
                    "description": "A target service.",
                }
            ],
            "sdk_compat": {
                "python": {"parses": True, "failures": []},
                "typescript": {"parses": True, "failures": []},
            },
            "mismatches": [],
            "defects": [],
            "limits": "One unpaid probe per method tried, at call time.",
        },
    },
    "/v1/score-book": {
        "description": (
            "Score Book — an x402 target's track record: check history, prices/payTos carried, catalogue presence, and — for url/origin — patrol facts from the patrol snapshot (open defects by class, first/last seen; recoveries with receipt ids; snapshot provenance). Patrol facts are snapshot, not live; it holds no payTo data, so payTo patrol sections are empty. Unknown: found=false. Use this when judging a stall needs its history, not just its current sign."
        ),
        "tags": ["x402", "inspector", "history", "reputation", "monitoring", "track-record", "drift", "catalogue-presence"],
        "input_schema": _obj(
            {"url": _N, "origin": _N, "pay_to": _N},
            [],
        ),
        "input_example": {"url": "https://token-verdict.verdictrow.com/v1/verdict"},
        "output_schema": _obj(
            {
                "target": {"type": "object"},
                "found": _B,
                "computed_at": _S,
                "limits": _S,
            },
            ["target", "found"],
        ),
        "output_example": {
            "target": {"type": "url", "value": "https://example.com/v1/verdict"},
            "found": True,
            "computed_at": "2026-10-30T12:00:00Z",
            "limits": "Aggregates cover only what this service's stores hold.",
        },
    },
    "/v1/guard": {
        "description": (
            "Guard — one pay / caution / avoid verdict for one x402 "
            "endpoint, from the row's inspector tools: the live "
            "402 sign read and SDK-checked, the payTo screened against "
            "the bad-payTo registry (OFAC plus rotation/vanishing "
            "flags, evidence attached), and the resource's recorded "
            "history — unknown history caps the verdict at CAUTION. "
            "Every verdict carries its reasons; the one probe inside "
            "is unpaid. Use this when your agent is about to pay an "
            "endpoint it does not know."
        ),
        "tags": ["x402", "inspector", "pre-pay", "preflight", "trust-verdict"],
        "input_schema": _obj({"url": _S}, ["url"]),
        "input_example": {"url": "https://token-verdict.verdictrow.com/v1/verdict"},
        "output_schema": _obj(
            {
                "url": _S,
                "verdict": _S,
                "reasons": {"type": "array", "items": {"type": "object"}},
                "terms": {"type": ["object", "null"]},
                "payto_flag": {"type": ["object", "null"]},
                "limits": _S,
            },
            ["url", "verdict", "reasons"],
        ),
        "output_example": {
            "url": "https://example.com/v1/verdict",
            "verdict": "CAUTION",
            "reasons": [
                {
                    "code": "no_history",
                    "detail": "no recorded checks or catalogue presence in our stores",
                }
            ],
            "terms": {
                "scheme": "exact",
                "network": "eip155:8453",
                "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                "amount_atomic": "10000",
                "amount_decimal": "0.01",
                "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                "max_timeout_seconds": 300,
                "resource": "https://example.com/v1/verdict",
                "description": "A target service.",
            },
            "payto_flag": None,
            "limits": "One unpaid probe plus this service's own records, at call time.",
        },
    },
    "/v1/physical": {
        "description": (
            "Inspector Physical — the pre-pay workup for one x402 "
             "resource in ONE $0.03 call (the singles sum to $0.075): "
            "Sign Reader's challenge report, Score Book's track "
            "record, Guard's PROCEED/CAUTION/ABORT verdict as the "
            "headline, and a Recheck that probes and records the "
            "target (BASELINE/UNCHANGED/CHANGED, in the public feed). "
            "No RouteVerdict leg. Bad targets deliver reports; SSRF "
            "refusals 422. Use this when your agent "
            "wants one endpoint's complete picture before paying it."
        ),
        "tags": ["x402", "inspector", "bundle", "pre-pay", "monitoring", "preflight", "endpoint-verification", "delivery-verified", "payto"],
        "input_schema": _obj(
            {"url": _S, "watch_id": _N},
            ["url"],
        ),
        "input_example": {"url": "https://token-verdict.verdictrow.com/v1/verdict"},
        "output_schema": _obj(
            {
                "url": _S,
                "verdict": _S,
                "summary": {"type": "object"},
                "sign": {"type": "object"},
                "book": {"type": "object"},
                "guard": {"type": "object"},
                "recheck": {"type": "object"},
                "limits": _S,
            },
            ["url", "verdict", "sign", "book", "guard", "recheck"],
        ),
        "output_example": {
            "url": "https://example.com/v1/verdict",
            "verdict": "CAUTION",
            "summary": {
                "verdict": "CAUTION",
                "recheck_status": "BASELINE",
                "headline": "Guard verdict CAUTION; recheck BASELINE (recorded).",
            },
            "sign": {"challenge_found": True, "x402_version": 2},
            "book": {"found": False},
            "guard": {"verdict": "CAUTION", "reasons": []},
            "recheck": {"status": "BASELINE", "recorded": True},
            "limits": "One call, four legs, at call time.",
        },
    },
    "/v1/payto-pin/verify": {
        "description": (
            "PayTo Pin Verify — check one pinned x402 route against its first-seen payTo set: a fresh unpaid probe compares the live payTo set with the pin's hash-committed baseline, answering MATCH, MOVED with before/after sets, or ROUTE_GONE as a delivered report. A swap fires one signed PAYTO_MOVED webhook per distinct new set. Pins are created free at POST /v1/payto-pin. Use this when catching a payTo swap before paying the route again matters."
        ),
        "tags": ["x402", "payto", "monitoring", "drift", "pin-verify"],
        "input_schema": _obj(
            {"pin_id": _N, "url": _N, "secret": _N, "webhook_url": _N},
            [],
        ),
        "input_example": {"pin_id": "pin_9c73fa7ea40a6411b6517bd8cb3465a6"},
        "output_schema": _obj(
            {
                "pin_id": _N,
                "url": _S,
                "status": {
                    "type": "string",
                    "enum": ["MATCH", "MOVED", "ROUTE_GONE"],
                },
                "pinned_payto_set": {
                    "type": ["array", "null"],
                    "items": _S,
                },
                "current_payto_set": {
                    "type": ["array", "null"],
                    "items": _S,
                },
                "commitment": _N,
                "commitment_verified": {"type": ["boolean", "null"]},
                "pin_created": _B,
                "alert_queued": _B,
                "observed_at": _S,
                "evidence": {"type": "object"},
                "limits": _S,
            },
            ["url", "status", "pin_created", "alert_queued", "observed_at"],
        ),
        "output_example": {
            "pin_id": "pin_9c73fa7ea40a6411b6517bd8cb3465a6",
            "url": "https://example.com/v1/verdict",
            "status": "MATCH",
            "pinned_payto_set": ["0xb33552ad6a8db13da464674c40b90a82f80c79d5"],
            "current_payto_set": ["0xb33552ad6a8db13da464674c40b90a82f80c79d5"],
            "commitment": "a" * 64,
            "commitment_verified": True,
            "pin_created": False,
            "alert_queued": False,
            "observed_at": "2026-10-31T12:00:00Z",
            "evidence": {"http_status": 402, "challenge_found": True},
            "limits": "One unpaid probe per verify, at call time.",
        },
    },
    "/v1/toolkit/pack": {
        "description": (
             "Toolkit Pack — one $0.10 payment buys 125 prepaid calls "
             "($0.0008 each instead of the $0.01 singles) spendable on "
            "Sign Reader, Score Book, Guard, Tube Search, Page to "
            "Markdown, or Video Details in any mix, good for 90 days. "
            "Spend via pack_id (body or X-Toolkit-Pack header) on "
            "those routes; read the balance free at POST "
            "/v1/toolkit/pack-balance. An exhausted pack returns 402 "
            "rather than charging per call. Use this when your agent "
            "runs these tools regularly."
        ),
        "tags": ["x402", "inspector", "prepaid", "agents", "toolkit", "inspector-toolkit", "preflight"],
        "input_schema": _obj({}, []),
        "input_example": {},
        # Generated from a real local run of the buy handler (payment
        # identity stubbed with a fixed authorization nonce, the way
        # tests/test_toolkit_pack.py drives it) — kept under the
        # ≤1,450-byte Settled sample cap like the other pack examples.
        "output_schema": _obj(
            {
                "pack_id": _S,
                "family": _S,
                "routes": {"type": "array", "items": _S},
                "credits_total": _I,
                "credits_remaining": _I,
                "created_at": _S,
                "expires_at": _S,
                "expired": _B,
                "expiry_days": _I,
                "price_units": _I,
                "note": _S,
            },
            ["pack_id", "family", "credits_total", "credits_remaining", "expires_at"],
        ),
        "output_example": {
            "pack_id": "tkpack_9c73fa7ea40a6411b6517bd8cb3465a6",
            "family": "toolkit",
            "routes": ["/v1/sign-read", "/v1/score-book", "/v1/guard"],
            "credits_total": 125,
            "credits_remaining": 125,
            "created_at": "2026-10-31T13:00:00Z",
            "expires_at": "2027-01-29T13:00:00Z",
            "expired": False,
            "expiry_days": 90,
            "price_units": 1000000,
            "note": "Spend credits with POST /v1/sign-read, /v1/score-book, /v1/guard, /v1/tube-search, /v1/page-to-markdown, /v1/video-details, /v1/video-transcript or /v1/feed-digest: send this pack_id in the body or the X-Toolkit-Pack header. Read the balance free at POST /v1/toolkit/pack-balance.",
        },
    },
    "/v1/ledger-dataset": {
        "description": (
            "Ledger Dataset (summary) — per-origin rollup of the "
            "fleet's x402 observation ledger (Recheck history + held "
            "CDP snapshots + the committed patrol snapshot): routes, "
            "checks, change/recovery counts, patrol open defects and "
            "recoveries by class, last-seen times, provenance. "
            "Observation data only — no operator contacts. Use this "
            "when you want the town-wide state of the x402 catalogue "
            "before buying the full per-route pull."
        ),
        "tags": ["x402", "inspector", "dataset", "catalogue", "monitoring", "observation-ledger"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "tier": _S,
                "provenance": _obj(
                    {
                        "generated_at": _N,
                        "snapshot_id": _S,
                        "sources": _obj(
                            {
                                "recheck_records": _I,
                                "index_snapshots": {"type": "array", "items": {"type": "object"}},
                                "patrol_snapshot": {"type": ["object", "null"]},
                                "routes_from_recheck": _I,
                                "routes_from_index": _I,
                                "routes_from_patrol": _I,
                            },
                            ["recheck_records", "index_snapshots", "patrol_snapshot", "routes_from_recheck", "routes_from_index", "routes_from_patrol"],
                        ),
                        "limits": _S,
                    },
                    ["generated_at", "snapshot_id", "sources", "limits"],
                ),
                "totals": _obj(
                    {
                        "routes": _I,
                        "origins": _I,
                        "checks": _I,
                        "changes": _I,
                        "recoveries": _I,
                        "defective_routes": _I,
                        "patrol_open_defects": _I,
                        "patrol_recoveries": _I,
                    },
                    ["routes", "origins", "checks", "changes", "recoveries", "defective_routes", "patrol_open_defects", "patrol_recoveries"],
                ),
                "origins": {
                    "type": "array",
                    "items": _obj(
                        {
                            "origin": _S,
                            "routes": _I,
                            "checks": _I,
                            "changes": _I,
                            "recoveries": _I,
                            "defect_classes": {"type": "array", "items": _S},
                            "patrol_open": _I,
                            "patrol_recovered": _I,
                            "patrol_defect_classes": {"type": "array", "items": _S},
                            "last_seen": _N,
                        },
                        ["origin", "routes", "checks", "changes", "recoveries", "defect_classes", "patrol_open", "patrol_recovered", "patrol_defect_classes", "last_seen"],
                    ),
                },
            },
            ["tier", "provenance", "totals", "origins"],
        ),
        "output_example": {
            "tier": "summary",
            "provenance": {
                "generated_at": "2026-10-30T00:00:00Z",
                "snapshot_id": "9f2c1a4b5e6d7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7",
                "sources": {
                    "recheck_records": 1204,
                    "index_snapshots": [
                        {"id": 12, "captured_at": "2026-10-29T00:00:00Z", "resource_count": 9012}
                    ],
                    "patrol_snapshot": {
                        "id": "9f2c1a4b5e6d7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7",
                        "generated_at": "2026-10-30T00:00:00Z",
                        "patrol_run_id": "20261030T000000Z",
                        "patrol_as_of": "2026-10-30T00:00:00Z",
                        "patrol_runs_total": 150,
                        "open_defects": 700,
                        "recoveries": 80,
                    },
                    "routes_from_recheck": 87,
                    "routes_from_index": 9012,
                    "routes_from_patrol": 780,
                },
                "limits": "Observation data only: the Recheck history records answered checks; the catalogue side is limited to the snapshots this service holds; the patrol side is a point-in-time export of the PC patrol ledger.",
            },
            "totals": {
                "routes": 9050,
                "origins": 2400,
                "checks": 1204,
                "changes": 133,
                "recoveries": 4,
                "defective_routes": 61,
                "patrol_open_defects": 700,
                "patrol_recoveries": 80,
            },
            "origins": [
                {
                    "origin": "https://example.com",
                    "routes": 3,
                    "checks": 12,
                    "changes": 2,
                    "recoveries": 0,
                    "defect_classes": ["catalogue_mismatch"],
                    "patrol_open": 1,
                    "patrol_recovered": 1,
                    "patrol_defect_classes": ["unexpected_status"],
                    "last_seen": "2026-10-29T00:00:00Z",
                }
            ],
        },
    },
    "/v1/ledger-dataset/full": {
        "description": (
            "Ledger Dataset (full) — every fleet x402 "
            "observation ledger: observed/listed terms, latest "
            "status, check/change/recovery counts, derived defect "
            "class, catalogue listing + usage counters, and its "
            "patrol block (open defect by class, first/last seen; "
            "or recovery + receipt id), plus the per-origin rollup "
            "and provenance. Sources: Recheck, CDP + patrol "
            "snapshots; observations only. Use this when "
            "you need route-level state for monitoring, grading, "
            "or dataset work."
        ),
        "tags": ["x402", "dataset", "catalogue", "monitoring", "observation-ledger"],
        "input_schema": _obj({}, []),
        "input_example": {},
        "output_schema": _obj(
            {
                "tier": _S,
                "provenance": {"type": "object"},
                "totals": {"type": "object"},
                "origins": {"type": "array", "items": {"type": "object"}},
                "records": {
                    "type": "array",
                    "items": _obj(
                        {
                            "url": _S,
                            "origin": _S,
                            "sources": {"type": "array", "items": _S},
                            "first_seen": _N,
                            "last_seen": _N,
                            "checks": _I,
                            "latest_status": _N,
                            "changes": _I,
                            "recheck_changes": _I,
                            "catalogue_changes": _I,
                            "recoveries": _I,
                            "defect_class": _N,
                            "defect_detail": {"type": ["object", "null"]},
                            "terms": {"type": ["object", "null"]},
                            "catalogue": {"type": ["object", "null"]},
                            "patrol": {"type": ["object", "null"]},
                        },
                        [
                            "url", "origin", "sources", "first_seen", "last_seen",
                            "checks", "latest_status", "changes", "recheck_changes",
                            "catalogue_changes", "recoveries", "defect_class",
                            "defect_detail", "terms", "catalogue", "patrol",
                        ],
                    ),
                },
            },
            ["tier", "provenance", "totals", "origins", "records"],
        ),
        "output_example": {
            "tier": "full",
            "provenance": {
                "generated_at": "2026-10-30T00:00:00Z",
                "snapshot_id": "9f2c1a4b5e6d7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7",
                "sources": {
                    "recheck_records": 1204,
                    "index_snapshots": [
                        {"id": 12, "captured_at": "2026-10-29T00:00:00Z", "resource_count": 9012}
                    ],
                    "patrol_snapshot": {
                        "id": "9f2c1a4b5e6d7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f7",
                        "generated_at": "2026-10-30T00:00:00Z",
                        "patrol_run_id": "20261030T000000Z",
                        "patrol_as_of": "2026-10-30T00:00:00Z",
                        "patrol_runs_total": 150,
                        "open_defects": 700,
                        "recoveries": 80,
                    },
                    "routes_from_recheck": 87,
                    "routes_from_index": 9012,
                    "routes_from_patrol": 780,
                },
                "limits": "Observation data only: the Recheck history records answered checks; the catalogue side is limited to the snapshots this service holds; the patrol side is a point-in-time export of the PC patrol ledger.",
            },
            "totals": {
                "routes": 9050,
                "origins": 2400,
                "checks": 1204,
                "changes": 133,
                "recoveries": 4,
                "defective_routes": 61,
                "patrol_open_defects": 700,
                "patrol_recoveries": 80,
            },
            "origins": [
                {
                    "origin": "https://example.com",
                    "routes": 3,
                    "checks": 12,
                    "changes": 2,
                    "recoveries": 0,
                    "defect_classes": ["catalogue_mismatch"],
                    "patrol_open": 1,
                    "patrol_recovered": 1,
                    "patrol_defect_classes": ["unexpected_status"],
                    "last_seen": "2026-10-29T00:00:00Z",
                }
            ],
            "records": [
                {
                    "url": "https://example.com/v1/verdict",
                    "origin": "https://example.com",
                    "sources": ["cdp_index", "recheck"],
                    "first_seen": "2026-10-24T00:00:00Z",
                    "last_seen": "2026-10-29T00:00:00Z",
                    "checks": 5,
                    "latest_status": "CHANGED",
                    "changes": 2,
                    "recheck_changes": 1,
                    "catalogue_changes": 1,
                    "recoveries": 0,
                    "defect_class": "catalogue_mismatch",
                    "defect_detail": {"via": "snapshot_vs_latest_observed", "fields": ["payTo"]},
                    "terms": {
                        "status_code": 402,
                        "amount": "10000",
                        "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                        "network": "eip155:8453",
                        "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
                    },
                    "catalogue": {
                        "listed": True,
                        "service_name": "Example",
                        "amount": "10000",
                        "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
                        "network": "eip155:8453",
                        "payTo": "0x0000000000000000000000000000000000000000",
                        "last_updated": "2026-10-28T00:00:00Z",
                        "calls30d": 12,
                        "payers30d": 3,
                        "snapshots_seen": 2,
                        "present_in_latest": True,
                    },
                    "patrol": {
                        "status": "open",
                        "defect_class": "unexpected_status",
                        "first_seen": "2026-10-28T00:00:00Z",
                        "last_seen": "2026-10-29T00:00:00Z",
                        "recovered_at": None,
                        "receipt_id": None,
                    },
                }
            ],
        },
    },
}


_ALL_ROUTES["/v1/company-lookup"] = {
    "description": (
        "Company Lookup — resolve one company name, ticker, CIK, or LEI against SEC EDGAR, GLEIF LEI records, Wikidata, and OpenAlex: legal name, LEI, CIK, ticker, jurisdiction, status, industry, and description, with a stated confidence score and per-source status. Ambiguous and no-match answers are plain, never invented. Use this when an agent must identify a company before research or diligence."
    ),
    "tags": ["company", "edgar", "gleif", "lei", "entity-resolution"],
    "input_schema": _obj(
        {"query": _S, "country": _N}, ["query"]
    ),
    "input_example": {"query": "Apple Inc."},
    "output_schema": _obj(
        {
            "query": _S, "country": _N,
            "status": {"type": "string", "enum": ["matched", "ambiguous", "no_match"]},
            "confidence": {"type": "number"}, "confidence_basis": _S,
            "company": {"type": ["object", "null"], "properties": {
                "name": _N, "lei": _N, "cik": _IN, "ticker": _N,
                "jurisdiction": _N, "country": _N, "city": _N,
                "legal_form": _N, "entity_status": _N,
                "registration_status": _N, "sic": _N,
                "sic_description": _N,
                "exchanges": {"type": "array", "items": _S},
                "wikidata_id": _N, "description": _N,
                "openalex_id": _N, "website": _N, "works_count": _IN}},
            "candidates": {"type": "array", "items": {"type": "object"}},
            "sources": {"type": "array", "items": _obj(
                {"source": _S, "status": _S, "candidates": _I, "detail": _N},
                ["source", "status", "candidates"])},
            "attribution": _S, "limits": _S, "checked_at": _S,
        },
        ["query", "status", "confidence", "company", "candidates", "sources", "attribution", "limits"],
    ),
    "output_example": {
        "query": "Apple Inc.", "country": None, "status": "matched",
        "confidence": 0.96,
        "confidence_basis": "best name score 1.0 from gleif, 3 source(s) at or above 0.9",
        "company": {
            "name": "Apple Inc.", "lei": "HWUPKR0MPOU8FGXBT394",
            "cik": 320193, "ticker": "AAPL", "jurisdiction": "US-CA",
            "country": "US", "city": "Cupertino", "legal_form": None,
            "entity_status": "ACTIVE", "registration_status": "ISSUED",
            "sic": "3571", "sic_description": "Electronic Computers",
            "exchanges": ["Nasdaq"], "wikidata_id": "Q312",
            "description": "American multinational technology company",
            "openalex_id": None, "website": None, "works_count": None},
        "candidates": [{"source": "gleif", "name": "Apple Inc.", "score": 1.0, "lei": "HWUPKR0MPOU8FGXBT394"}],
        "sources": [
            {"source": "sec_edgar", "status": "ok", "candidates": 1, "detail": None},
            {"source": "gleif", "status": "ok", "candidates": 1, "detail": None},
            {"source": "wikidata", "status": "ok", "candidates": 1, "detail": None},
            {"source": "openalex", "status": "ok", "candidates": 0, "detail": None}],
        "attribution": "SEC EDGAR (public filings data), GLEIF LEI data, Wikidata (CC0), OpenAlex (CC0)",
        "limits": "Public-registry identity only; absence is not proof a company does not exist.",
        "checked_at": "2026-12-11T12:00:00+00:00",
    },
}


_ALL_ROUTES["/v1/watch-pack"] = {
    "description": (
        "Watch Pack — the fleet's watch one-shots in one call: LockSmith approval-watch and Token Verdict verdict-watch (fleet-internal paths), plus StallRow counterparty-watch and recheck in-process. Bought singly the legs total $0.095; the pack runs every supplied leg for $0.10 flat. A leg with no input is marked skipped, a failed leg is marked failed, the rest still deliver. Use this when an agent runs several watches on one wallet, token, or URL in one pass."
    ),
    "tags": ["watch", "bundle", "approvals", "counterparty", "monitoring"],
    "input_schema": _obj(
        {
            "wallet_address": _N,
            "contract_address": _N,
            "token_address": _N,
            "chain": _N,
            "recheck_url": _N,
            "watch_id": _N,
        },
        [],
    ),
    "input_example": {
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "recheck_url": "https://token-verdict.verdictrow.com/v1/verdict",
    },
    "output_schema": _obj(
        {
            "pack": _S,
            "price_units": _I,
            "wallet_address": _N,
            "contract_address": _N,
            "token_address": _N,
            "chain": _S,
            "recheck_url": _N,
            "legs": {"type": "object"},
            "legs_ok": _I,
            "legs_failed": _I,
            "legs_skipped": _I,
            "note": _S,
        },
        ["pack", "price_units", "legs", "legs_ok", "legs_failed", "legs_skipped", "note"],
    ),
    "output_example": {
        "pack": "watch-pack",
        "price_units": 100000,
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "contract_address": None,
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "chain": "base",
        "recheck_url": "https://token-verdict.verdictrow.com/v1/verdict",
        "legs": {
            "approval_watch": {"status": "ok", "result": {"status": "baseline_established"}},
            "verdict_watch": {"status": "ok", "result": {"status": "baseline_established"}},
            "counterparty_watch": {"status": "ok", "result": {"status": "baseline_established"}},
            "recheck": {"status": "ok", "result": {"status": "baseline_established"}},
        },
        "legs_ok": 4,
        "legs_failed": 0,
        "legs_skipped": 0,
        "note": "One call, the fleet's watch engines — the same engines and baselines as the one-shots.",
    },
}


_ALL_ROUTES["/v1/inspector-daily-pack"] = {
    "description": (
        "Inspector Daily Pack — the full inspector sweep for one target in one call: fleet-check on the endpoint, ListSmith grade on the listing, Token Verdict verdict on the token or wallet, plus wallet snapshot, allowance audit and receipt-verify in-process. One $0.99 payment instead of six separate calls. A leg with no input is marked skipped, a failed leg is marked failed, the rest still deliver. Use this when an inspector sweeps one target end to end."
    ),
    "tags": ["inspector", "bundle", "sweep", "grade", "monitoring"],
    "input_schema": _obj(
        {
            "endpoint_url": _N,
            "wallet_address": _N,
            "token_address": _N,
            "chain": _N,
            "tx_hash": _N,
            "listing_url": _N,
        },
        [],
    ),
    "input_example": {
        "endpoint_url": "https://token-verdict.verdictrow.com/v1/verdict",
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
    },
    "output_schema": _obj(
        {
            "pack": _S,
            "price_units": _I,
            "endpoint_url": _N,
            "wallet_address": _N,
            "token_address": _N,
            "chain": _S,
            "tx_hash": _N,
            "listing_url": _N,
            "legs": {"type": "object"},
            "legs_ok": _I,
            "legs_failed": _I,
            "legs_skipped": _I,
            "note": _S,
            "delivery_receipt": {"type": "object"},
        },
        ["pack", "price_units", "legs", "legs_ok", "legs_failed", "legs_skipped", "note", "delivery_receipt"],
    ),
    "output_example": {
        "pack": "inspector-daily-pack",
        "price_units": 990000,
        "endpoint_url": "https://token-verdict.verdictrow.com/v1/verdict",
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "chain": "base",
        "tx_hash": None,
        "listing_url": "https://token-verdict.verdictrow.com/v1/verdict",
        "legs": {
            "fleet_check": {"status": "ok", "result": {"status": "sweep_complete"}},
            "grade": {"status": "ok", "result": {"grade": "A"}},
            "verdict": {"status": "ok", "result": {"verdict": "ok"}},
            "snapshot": {"status": "ok", "result": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"}},
            "allowance": {"status": "ok", "result": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"}},
            "receipt_verify": {"status": "skipped", "reason": "no tx_hash supplied"},
        },
        "legs_ok": 5,
        "legs_failed": 0,
        "legs_skipped": 1,
        "note": "One call, the fleet's full inspector sweep — the same engines as the one-shots.",
        "delivery_receipt": {"kind": "verdict-row-delivery-receipt/v1", "route": "/v1/inspector-daily-pack", "price_units": 990000, "signature_status": "unsigned_no_key_configured"},
    },
}


_ALL_ROUTES["/v1/morning-digest"] = {
    "description": (
        "Morning Digest — one wallet's morning checkup in one call: Token Verdict verdict, wallet snapshot, allowance audit and ListSmith grade-wallet. One flat $0.25 instead of four separate payments. A failed leg is marked failed with its reason and the other legs still deliver. Use this when an agent or inspector re-checks the same wallet every day."
    ),
    "tags": ["inspector", "bundle", "wallet", "digest", "monitoring"],
    "input_schema": _obj(
        {
            "wallet_address": _S,
            "token_address": _N,
            "chain": _N,
            "listing_url": _N,
        },
        ["wallet_address"],
    ),
    "input_example": {
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
    },
    "output_schema": _obj(
        {
            "pack": _S,
            "price_units": _I,
            "wallet_address": _S,
            "token_address": _N,
            "chain": _S,
            "listing_url": _N,
            "legs": {"type": "object"},
            "legs_ok": _I,
            "legs_failed": _I,
            "legs_skipped": _I,
            "note": _S,
            "delivery_receipt": {"type": "object"},
        },
        ["pack", "price_units", "legs", "legs_ok", "legs_failed", "legs_skipped", "note", "delivery_receipt"],
    ),
    "output_example": {
        "pack": "morning-digest",
        "price_units": 250000,
        "wallet_address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
        "token_address": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "chain": "base",
        "listing_url": None,
        "legs": {
            "verdict": {"status": "ok", "result": {"verdict": "ok"}},
            "snapshot": {"status": "ok", "result": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"}},
            "allowance": {"status": "ok", "result": {"address": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"}},
            "grade": {"status": "ok", "result": {"grade": "A"}},
        },
        "legs_ok": 4,
        "legs_failed": 0,
        "legs_skipped": 0,
        "note": "One wallet's morning checkup — the same engines as the one-shots.",
        "delivery_receipt": {"kind": "verdict-row-delivery-receipt/v1", "route": "/v1/morning-digest", "price_units": 250000, "signature_status": "unsigned_no_key_configured"},
    },
}


_ALL_ROUTES["/v1/preflight"] = {
    "description": (
        "Preflight — the GO / CAUTION / AVOID an agent reads before paying an x402 endpoint: the live 402 quote and price, liveness, the payTo flag screen, live presence in CDP Bazaar, PayAI and Settled, and the delivery-proof summary from our records. Unexamined targets cap at CAUTION; the only probe inside is unpaid. Use this when your agent is about to pay an endpoint it has not paid before."
    ),
    "tags": ["x402", "inspector", "pre-pay", "preflight", "trust-verdict", "buyer"],
    "input_schema": _obj(
        {"url": _N, "origin": _N},
        [],
    ),
    "input_example": {"url": "https://token-verdict.verdictrow.com/v1/verdict"},
    "output_schema": _obj(
        {
            "target": {"type": "object"},
            "verdict": _S,
            "decision": _S,
            "reason_codes": {"type": "array", "items": {"type": "string"}},
            "evidence": {"type": "object"},
            "tier": {"type": "object"},
            "payment_made_by_this_check": {"type": "boolean"},
            "reasons": {"type": "array", "items": {"type": "object"}},
            "quote": {"type": ["object", "null"]},
            "liveness": {"type": "object"},
            "payto_flag": {"type": ["object", "null"]},
            "presence": {"type": "object"},
            "delivery_proof": {"type": "object"},
            "limits": _S,
        },
        ["target", "verdict", "decision", "reason_codes", "evidence", "liveness", "presence", "delivery_proof", "limits"],
    ),
    "output_example": {
        "target": {"type": "url", "value": "https://example.com/v1/verdict"},
        "verdict": "CAUTION",
        "decision": "CAUTION",
        "reason_codes": ["no_delivery_proof"],
        "evidence": {
            "observations": 0,
            "evidence_as_of": None,
            "evidence_age_seconds": None,
            "evidence_state": "insufficient_evidence",
            "confidence": "low",
        },
        "tier": {
            "name": "standard_live",
            "price_usd": 0.005,
            "note": "the standard live check; cached-evidence and batch tiers are designed but not yet built",
        },
        "payment_made_by_this_check": False,
        "reasons": [
            {
                "code": "no_delivery_proof",
                "detail": "no recorded checks, patrol rows, or measured catalogue listing for this target — unexamined is never called safe",
            }
        ],
        "quote": {
            "scheme": "exact",
            "network": "eip155:8453",
            "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
            "amount_atomic": "10000",
            "amount_decimal": "0.01",
            "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5",
            "max_timeout_seconds": 300,
            "resource": "https://example.com/v1/verdict",
            "description": "A target service.",
        },
        "liveness": {
            "http_status": 402,
            "challenge_found": True,
            "x402_version": 2,
            "sdk_compat": {
                "python": {"parses": True, "failures": []},
                "typescript": {"parses": True, "failures": []},
            },
            "defects": [],
        },
        "payto_flag": None,
        "presence": {
            "resource": "https://example.com/v1/verdict",
            "catalogues": {
                "cdp_bazaar": {"status": "unknown", "unique_payers_30d": None, "total_calls_30d": None, "last_called_at": None, "detail": "lookup unavailable in this example"},
                "payai": {"status": "unknown", "unique_payers_30d": None, "total_calls_30d": None, "last_called_at": None, "detail": "lookup unavailable in this example"},
                "settled": {"status": "unknown", "unique_payers_30d": None, "total_calls_30d": None, "last_called_at": None, "detail": "lookup unavailable in this example"},
                "x402scan": {"status": "not_covered", "unique_payers_30d": None, "total_calls_30d": None, "last_called_at": None, "detail": "x402scan publishes no public per-resource lookup"},
            },
            "listed_in": [],
            "listed_count": 0,
            "limits": "Live lookups at call time; a failed lookup reads unknown, never not listed.",
        },
        "delivery_proof": {
            "checks_recorded": 0,
            "by_status": {},
            "first_checked_at": None,
            "last_checked_at": None,
            "patrol_open_defects": [],
            "patrol_open_defect_count": 0,
            "patrol_recoveries": [],
            "patrol_recovery_count": 0,
            "patrol_receipt_ids": [],
            "patrol_provenance": None,
            "has_data": False,
        },
        "limits": "One unpaid probe plus live catalogue lookups and this service's own records, at call time.",
    },
}


_ALL_ROUTES["/v1/seller-check"] = {
    "description": (
        "Seller Check — a seller's self-audit: every endpoint probed unpaid and graded, live-402 price consistency against your own discovery declaration, live catalogue presence (CDP Bazaar, PayAI, Settled), delivery-check status, and a changes-since-last-check delta with stable incident ids. Settlement tests are never bundled — priced separately under a cost ceiling. Use this when you sell x402 endpoints and want your stall as buyers see it."
    ),
    "tags": ["x402", "inspector", "seller", "audit", "catalogue-presence", "monitoring"],
    "input_schema": _obj(
        {"origin": _S, "resources": {"type": ["array", "null"], "items": {"type": "string"}}},
        ["origin"],
    ),
    "input_example": {"origin": "https://example.com"},
    "output_schema": _obj(
        {
            "origin": _S,
            "checked_at": _S,
            "grade": {"type": ["object", "null"]},
            "origins": {"type": "array", "items": {"type": "object"}},
            "summary": {"type": "object"},
            "resources": {"type": "array", "items": {"type": "object"}},
            "price_consistency": {"type": "object"},
            "presence_summary": {"type": "object"},
            "delivery_check": {"type": "object"},
            "changes_since_last_check": {"type": "object"},
            "settlement_tests": {"type": "object"},
            "limits": _S,
        },
        ["origin", "checked_at", "origins", "summary", "resources", "price_consistency", "presence_summary", "delivery_check", "changes_since_last_check", "settlement_tests", "limits"],
    ),
    "output_example": {
        "origin": "https://example.com",
        "checked_at": "2026-12-25T12:00:00Z",
        "grade": {"origin": "https://example.com", "ok": 1, "degraded": 0, "down": 0, "resources": 1, "score": 100, "verdict": "TRUSTED"},
        "origins": [{"origin": "https://example.com", "ok": 1, "degraded": 0, "down": 0, "resources": 1, "score": 100, "verdict": "TRUSTED"}],
        "summary": {"resources": 1, "ok": 1, "degraded": 0, "down": 0, "origins": 1, "truncated": 0},
        "resources": [
            {
                "url": "https://example.com/v1/verdict",
                "origin": "https://example.com",
                "verdict": "OK",
                "alive": True,
                "http_status": 402,
                "challenge_ok": True,
                "accepts": [{"scheme": "exact", "network": "eip155:8453", "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", "payTo": "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5", "amount": "10000"}],
                "defects": [],
                "declared_in_discovery": True,
                "presence": None,
            }
        ],
        "price_consistency": {
            "resources_declared_in_discovery": 1,
            "amount_mismatches": 0,
            "payto_mismatches": 0,
            "note": "Mismatches are the sweep's declared-vs-live defects.",
        },
        "presence_summary": {
            "resources_checked": 1,
            "resources_cap": 10,
            "listed_in_counts": {"cdp_bazaar": 0, "payai": 0, "settled": 0},
            "x402scan": "not_covered — no public per-resource lookup exists",
        },
        "delivery_check": {
            "recorded_checks": 0,
            "recorded_resources": 0,
            "recorded_changed_count": 0,
            "patrol_open_defects": [],
            "patrol_open_defect_count": 0,
            "patrol_recoveries": [],
            "patrol_recovery_count": 0,
            "patrol_receipt_ids": [],
            "patrol_provenance": None,
        },
        "changes_since_last_check": {
            "state": "no_baseline_first_check",
            "baseline": {
                "recorded_checks": 0,
                "recorded_first_checked_at": None,
                "recorded_last_checked_at": None,
                "recorded_fingerprint_changes": 0,
                "patrol_provenance": None,
            },
            "new_incidents": [],
            "new_incident_count": 0,
            "patrol_defects_not_reproduced_live": [],
            "patrol_defects_not_reproduced_count": 0,
            "note": "no recorded checks or patrol rows for this origin — this response is the first baseline",
        },
        "settlement_tests": {
            "included_in_price": False,
            "performed": False,
            "priced_separately": True,
            "budget_rule": "a paid settlement test is never bundled into this check and never runs without its own named price and a cost ceiling below the value of the monitoring that commissions it",
            "note": "every probe in this check is an unpaid 402 read; settlement-backed delivery testing is separate and separately priced",
        },
        "limits": "Unpaid probes and live catalogue lookups at call time.",
    },
}


_ALL_ROUTES["/v1/lockfile-verdict"] = {
    "description": (
        "Lockfile Verdict — check exact pinned packages in package-lock.json, requirements.txt, Cargo.lock, poetry.lock, Pipfile.lock, go.mod, or Gemfile.lock against OSV advisories and CISA known-exploited CVEs. Unpinned and unchecked entries stay indeterminate, never clean. Use this when an agent must decide whether a pinned install carries known or exploited advisories."
    ),
    "tags": ["security", "lockfile", "osv", "cve", "dependencies"],
    "input_schema": _obj({"filename": _S, "content": _S}, ["filename", "content"]),
    "input_example": {"filename": "requirements.txt", "content": "requests==2.19.1\n"},
    "output_schema": _obj(
        {"verdict": _S, "format": _S, "packages": {"type": "array", "items": {"type": "object"}},
         "counts": {"type": "object"}, "sources": {"type": "array", "items": {"type": "object"}},
         "attribution": _S, "limits": _S, "checked_at": _S},
        ["verdict", "format", "packages", "counts", "attribution", "limits"],
    ),
    "output_example": {
        "verdict": "advisories", "format": "requirements.txt",
        "packages": [{"ecosystem": "pypi", "name": "requests", "version": "2.19.1", "resolved": True,
                      "status": "advisories", "advisories": [{"id": "PYSEC-2018-28", "known_exploited": False}]}],
        "counts": {"no_known_advisories": 0, "indeterminate": 0, "advisories": 1, "known_exploited": 0},
        "sources": [{"source": "osv", "status": "ok"}, {"source": "cisa_kev", "status": "ok"}],
        "attribution": "OSV.dev per-source advisories; CISA KEV (CC0)",
        "limits": "Known-advisory check only; absence is not proof a version is safe.",
        "checked_at": "2026-12-16T00:00:00+00:00",
    },
}


_ALL_ROUTES["/v1/citation-check"] = {
    "description": (
        "Citation Check — verify up to 100 DOI or title claims against Crossref, including title and author mismatch, corrections, expressions of concern, withdrawals, and Retraction Watch retraction notices delivered by Crossref. Abstracts are excluded. Use this when an agent must check whether cited works exist, match, or carry update notices."
    ),
    "tags": ["citations", "crossref", "doi", "retractions", "research"],
    "input_schema": _obj({"claims": {"type": "array", "items": {"type": "object"}}}, ["claims"]),
    "input_example": {"claims": [{"doi": "10.1038/nature12373"}]},
    "output_schema": _obj(
        {"results": {"type": "array", "items": {"type": "object"}}, "counts": {"type": "object"},
         "sources": {"type": "array", "items": {"type": "object"}}, "attribution": _S, "limits": _S, "checked_at": _S},
        ["results", "counts", "attribution", "limits"],
    ),
    "output_example": {
        "results": [{"status": "matched_no_notices_found", "doi": "10.1038/nature12373", "updates": []}],
        "counts": {"matched_no_notices_found": 1},
        "sources": [{"source": "crossref", "status": "ok"}],
        "attribution": "Crossref metadata (facts/CC0); Retraction Watch via Crossref (CC0)",
        "limits": "No notices found is not proof a work is unretracted or correct.",
        "checked_at": "2026-12-16T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/sec-filing-delta"] = {
    "description": (
        "SEC Filing Delta — list one issuer's EDGAR filings (8-K, 10-Q, 10-K, Form 4, and every other form) filed on or after a date, with form, filing date, accession number, and document link. Use this when an agent monitors a watchlist for new filings since its last check. Filing metadata only; not investment advice."
    ),
    "tags": ["sec", "edgar", "filings", "finance", "monitoring"],
    "input_schema": _obj({"ticker": _S, "cik": {"type": "integer"}, "since": _S, "forms": {"type": "array", "items": {"type": "string"}}}, ["since"]),
    "input_example": {"ticker": "AAPL", "since": "2026-12-01"},
    "output_schema": _obj(
        {"found": {"type": "boolean"}, "cik": {"type": "integer"}, "name": _S,
         "filings": {"type": "array", "items": {"type": "object"}}, "count": {"type": "integer"},
         "limits": _S, "checked_at": _S},
        ["found", "filings", "limits"],
    ),
    "output_example": {
        "found": True, "cik": 320193, "name": "Apple Inc.",
        "filings": [{"form": "8-K", "filed": "2026-12-05", "accession": "0000320193-26-000001", "url": None}],
        "count": 1, "limits": "Filing metadata only, from EDGAR submissions; not investment advice.",
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/weather-forecast"] = {
    "description": (
        "US Weather Forecast — National Weather Service forecast periods and active alerts for one latitude/longitude point, normalized to a compact shape. Use this when an agent needs US point weather or severe-weather alerts in a monitoring loop. US coverage only, from api.weather.gov."
    ),
    "tags": ["weather", "nws", "forecast", "alerts", "us"],
    "input_schema": _obj({"lat": {"type": "number"}, "lon": {"type": "number"}}, ["lat", "lon"]),
    "input_example": {"lat": 40.7128, "lon": -74.006},
    "output_schema": _obj(
        {"forecast": {"type": "array", "items": {"type": "object"}},
         "alerts": {"type": "array", "items": {"type": "object"}}, "checked_at": _S},
        ["forecast", "alerts"],
    ),
    "output_example": {
        "forecast": [{"name": "Tonight", "temp_f": 41, "short": "Clear", "start": "2026-12-20T18:00:00-05:00"}],
        "alerts": [], "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/federal-awards"] = {
    "description": (
        "Federal Awards Lookup — USAspending contract and grant awards matching a recipient or keyword, largest first, with award id, recipient, amount, and awarding agency. Use this when an agent researches which companies win federal money or monitors a competitor's awards."
    ),
    "tags": ["federal", "awards", "usaspending", "procurement", "research"],
    "input_schema": _obj({"keyword": _S, "limit": {"type": "integer"}}, ["keyword"]),
    "input_example": {"keyword": "SpaceX", "limit": 10},
    "output_schema": _obj(
        {"awards": {"type": "array", "items": {"type": "object"}}, "limits": _S, "checked_at": _S},
        ["awards", "limits"],
    ),
    "output_example": {
        "awards": [{"id": "80GSFC20C0044", "recipient": "Example Corp", "amount": 1000000, "agency": "NASA"}],
        "limits": "Award data lags obligation records.", "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/regulation-diff"] = {
    "description": (
        "Regulation Change Diff — Federal Register documents matching a search term and published on or after a date, with title, type, publication date, and link. Use this when a compliance or research agent watches a topic for new rules, proposals, or notices since its last check. Metadata only; not legal advice."
    ),
    "tags": ["regulation", "federal-register", "compliance", "diff", "monitoring"],
    "input_schema": _obj({"term": _S, "since": _S}, ["term", "since"]),
    "input_example": {"term": "artificial intelligence", "since": "2026-12-01"},
    "output_schema": _obj(
        {"since": _S, "new": {"type": "array", "items": {"type": "object"}}, "limits": _S, "checked_at": _S},
        ["new", "limits"],
    ),
    "output_example": {
        "since": "2026-12-01",
        "new": [{"number": "2026-25001", "title": "Example Rule", "date": "2026-12-10", "type": "Rule", "url": None}],
        "limits": "Publication metadata only; not legal advice.", "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/trial-status-diff"] = {
    "description": (
        "Clinical Trial Status Diff — the current ClinicalTrials.gov status, phases, and last-update date for one NCT id, compared against a prior status/phase snapshot the caller supplies. Use this when a research agent monitors a trial for status or phase changes. Research data only, not medical advice."
    ),
    "tags": ["clinical-trials", "biotech", "diff", "monitoring", "research"],
    "input_schema": _obj({"nct_id": _S, "prior_status": _S, "prior_phase": {"type": "array", "items": {"type": "string"}}}, ["nct_id"]),
    "input_example": {"nct_id": "NCT01234567", "prior_status": "RECRUITING"},
    "output_schema": _obj(
        {"nct_id": _S, "current": {"type": "object"}, "changed": {"type": "boolean"},
         "disclaimer": _S, "checked_at": _S},
        ["nct_id", "current", "changed"],
    ),
    "output_example": {
        "nct_id": "NCT01234567",
        "current": {"status": "ACTIVE_NOT_RECRUITING", "phase": ["PHASE2"], "last_update": "2026-12-01"},
        "changed": True, "disclaimer": "research data only, not medical advice",
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/court-docket-search"] = {
    "description": (
        "Court Docket Search — CourtListener RECAP hits for a search query, with case name, court, filing date, and docket id. Use this when a legal or due-diligence agent checks litigation involving a company or person. RECAP coverage is partial; absence is not proof no filing exists. Research only, not legal advice."
    ),
    "tags": ["court", "dockets", "recap", "legal", "research"],
    "input_schema": _obj({"query": _S}, ["query"]),
    "input_example": {"query": "Example Corp"},
    "output_schema": _obj(
        {"coverage_note": _S, "hits": {"type": "array", "items": {"type": "object"}},
         "disclaimer": _S, "checked_at": _S},
        ["hits", "coverage_note"],
    ),
    "output_example": {
        "coverage_note": "RECAP coverage is partial; absence is not proof no filing exists",
        "hits": [{"case": "Example v. Sample", "court": "cand", "date_filed": "2026-01-15", "docket": 12345}],
        "disclaimer": "research only, not legal advice", "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/macro-latest"] = {
    "description": (
        "Macro Latest Value — the latest observation and recent tail for one FRED series (CPI, rates, employment, and thousands more), read from FRED's public fredgraph feed. Use this when a finance agent needs a current macro print on release day. Latest vintage only; revision history is not asserted."
    ),
    "tags": ["macro", "fred", "finance", "data", "economics"],
    "input_schema": _obj({"series_id": _S}, ["series_id"]),
    "input_example": {"series_id": "CPIAUCSL"},
    "output_schema": _obj(
        {"series": _S, "date": _S, "value": _S,
         "tail": {"type": "array", "items": {"type": "object"}}, "limits": _S, "checked_at": _S},
        ["series", "date", "value", "limits"],
    ),
    "output_example": {
        "series": "CPIAUCSL", "date": "2026-11-01", "value": "325.1",
        "tail": [{"date": "2026-11-01", "value": "325.1"}],
        "limits": "Latest vintage only; revision history requires ALFRED and is not asserted here.",
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/fda-recalls"] = {
    "description": (
        "FDA Recall Lookup — openFDA drug enforcement reports (recalls) for one recalling firm, with product description, reason, and report date. Use this when a supplier, equity, or due-diligence agent checks a firm's recall history. Research only; enforcement data as reported by FDA."
    ),
    "tags": ["fda", "recalls", "openfda", "safety", "research"],
    "input_schema": _obj({"search": _S, "limit": {"type": "integer"}}, ["search"]),
    "input_example": {"search": "Example Pharma", "limit": 10},
    "output_schema": _obj(
        {"recalls": {"type": "array", "items": {"type": "object"}}, "disclaimer": _S, "checked_at": _S},
        ["recalls"],
    ),
    "output_example": {
        "recalls": [{"firm": "Example Pharma", "product": "Example tablets", "reason": "Contamination", "date": "20261201"}],
        "disclaimer": "research only", "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/pdf-to-markdown"] = {
    "description": (
        "PDF to Markdown — send a base64-encoded PDF (max 5 MB) and get its text layer back as Markdown with a page marker and provenance comment per page. Use this when an agent ingests a document it must quote or index. Text layer only: no OCR, so an image-only PDF returns text_found=false instead of invented text."
    ),
    "tags": ["pdf", "markdown", "extraction", "documents", "ingest"],
    "input_schema": _obj({"pdf_base64": _S}, ["pdf_base64"]),
    "input_example": {"pdf_base64": "JVBERi0xLjQK..."},
    "output_schema": _obj(
        {"pages": {"type": "integer"}, "text_found": {"type": "boolean"},
         "ocr_used": {"type": "boolean"}, "markdown": _S, "limits": _S, "checked_at": _S},
        ["pages", "text_found", "markdown", "limits"],
    ),
    "output_example": {
        "pages": 1, "text_found": True, "ocr_used": False,
        "markdown": "<!-- page 1 -->\nHello world",
        "limits": "Text layer only; no OCR.", "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/deliverability-verdict"] = {
    "description": (
        "Email Deliverability Verdict — MX, SPF, and DMARC presence plus DKIM for buyer-supplied selectors, read live from public DNS. Use this when a sales-ops or IT agent checks a domain before a campaign or a deliverability audit. DNS records only; mailboxes are never probed and inbox placement is not predicted."
    ),
    "tags": ["email", "dns", "deliverability", "spf", "dmarc"],
    "input_schema": _obj({"domain": _S, "dkim_selectors": {"type": "array", "items": {"type": "string"}}}, ["domain"]),
    "input_example": {"domain": "example.com", "dkim_selectors": ["google"]},
    "output_schema": _obj(
        {"domain": _S, "checks": {"type": "object"}, "issues": {"type": "array", "items": {"type": "string"}},
         "verdict": _S, "limits": _S, "checked_at": _S},
        ["domain", "checks", "verdict", "limits"],
    ),
    "output_example": {
        "domain": "example.com",
        "checks": {"mx_present": True, "spf_present": True, "dmarc_present": False},
        "issues": ["dmarc_present"], "verdict": "fix_needed",
        "limits": "DNS records only; mailboxes are never probed.",
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/tls-check"] = {
    "description": (
        "Certificate / TLS Check — one live TLS handshake to a hostname on port 443, returning the peer certificate's issuer, subject, SANs, validity window, and negotiated TLS version. Use this when a security or uptime agent watches a certificate for expiry or change. Hosts resolving to non-public addresses are refused."
    ),
    "tags": ["tls", "certificate", "security", "monitoring", "expiry"],
    "input_schema": _obj({"host": _S}, ["host"]),
    "input_example": {"host": "example.com"},
    "output_schema": _obj(
        {"host": _S, "not_after": _S, "issuer": {"type": "object"},
         "san": {"type": "array", "items": {"type": "string"}}, "checked_at": _S},
        ["host", "checked_at"],
    ),
    "output_example": {
        "host": "example.com", "not_after": "2027-01-01T00:00:00Z",
        "issuer": {"organizationName": "Example CA"}, "san": ["example.com"],
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

_ALL_ROUTES["/v1/agent-lookup"] = {
    "description": (
        "ERC-8004 Agent Lookup — the registered agent URI for one ERC-8004 agent id on Base, read live from the identity registry. Use this when a procurement or counterparty agent checks who an agent id is before paying it. Identity only: reputation scores are self-reported and are never asserted by this route."
    ),
    "tags": ["erc8004", "agents", "identity", "base", "registry"],
    "input_schema": _obj({"agent_id": {"type": "integer"}}, ["agent_id"]),
    "input_example": {"agent_id": 97809},
    "output_schema": _obj(
        {"agent_id": {"type": "integer"}, "agent_uri": _S, "note": _S, "checked_at": _S},
        ["agent_id", "agent_uri", "note"],
    ),
    "output_example": {
        "agent_id": 97809, "agent_uri": "https://example.com/agent.json",
        "note": "identity only; reputation is not asserted by this route",
        "checked_at": "2026-12-20T00:00:00+00:00",
    },
}

# Task-first routing index (deploy-all50 #46, 2026-12-20): buyer tasks
# in plain words mapped to the route that does the job, so an agent
# that arrives with a task (not a route name) can pick correctly. The
# capped free preview half of #46 already lives at
# verdictrow.com/previews/ (2026-12-16).
TASK_ROUTES: dict[str, str] = {
    "check_new_sec_filings": "/v1/sec-filing-delta",
    "get_us_weather_forecast": "/v1/weather-forecast",
    "look_up_federal_awards": "/v1/federal-awards",
    "watch_for_new_regulations": "/v1/regulation-diff",
    "check_clinical_trial_status_change": "/v1/trial-status-diff",
    "search_court_dockets": "/v1/court-docket-search",
    "get_latest_macro_value": "/v1/macro-latest",
    "check_fda_recalls": "/v1/fda-recalls",
    "convert_pdf_to_markdown": "/v1/pdf-to-markdown",
    "check_email_domain_deliverability": "/v1/deliverability-verdict",
    "check_tls_certificate": "/v1/tls-check",
    "verify_citations_and_retractions": "/v1/citation-check",
    "check_lockfile_for_cves": "/v1/lockfile-verdict",
    "look_up_a_company": "/v1/company-lookup",
    "look_up_an_erc8004_agent": "/v1/agent-lookup",
    "run_all_watches_in_one_call": "/v1/watch-pack",
    "run_a_full_inspector_sweep_in_one_call": "/v1/inspector-daily-pack",
    "preflight_an_endpoint_before_paying_it": "/v1/preflight",
    "audit_my_own_stall_like_a_buyer": "/v1/seller-check",
    "get_a_wallets_morning_checkup_in_one_call": "/v1/morning-digest",
}

# 2026-12-11 prune: sale/discovery carry only unpruned routes. The
# full table stays above so one reprieved route returns by deleting
# its line from config.REMOVED_ROUTES / HIDDEN_ROUTES.
ROUTES: dict[str, dict] = {
    path: route for path, route in _ALL_ROUTES.items()
    if path not in PRUNED_ROUTES
}

# Round 6 item 11, verified in code 2026-12-10 (not assumed): the
# pinned x402==2.25.0 FastAPI middleware cancels settlement when the
# handler raises or answers >=400 ("Don't settle on error responses");
# app/main.py refunds Fleet-Pass / entitlement / comeback debits and
# toolkit credits on >=400 or exception, and recheck pack credits are
# refunded on failure (services/recheck.py). The claim is deliberately
# narrow: a delivered 2xx report (including partial batch/bundle legs
# marked failed in-band) settles, and delivery-ledger recording runs
# after settlement, so a post-settlement ledger/transport failure can
# be charged. Only handler errors are claimed unsettled.
for _r in ROUTES.values():
    _r["description"] += " Handler errors unsettled."

for _path, _r in ROUTES.items():
    assert len(_r["description"]) < 500, f"{_path} description too long: {len(_r['description'])}"
    assert "Use this when" in _r["description"] or "Use this when" in _r["description"], _path


# a2a-x402 v0.1 extension declaration (spec §2/§3: canonical URI,
# description, required) — declared in capabilities.extensions of the
# app-served agent card, mirroring route-verdict's card exactly
# (Next-20 item 16: the generated a2a-agent-card.json already carried
# it fleet-wide; the app-served agent-card.json did not).
A2A_X402_EXTENSION = {
    "uri": "https://github.com/google-a2a/a2a-x402/v0.1",
    "description": "Supports payments using the x402 protocol for on-chain settlement.",
    "required": True,
}


def fleet_pass_extension(
    price_units: int,
    price_display: str,
    *,
    pass_first: bool = False,
    compact: bool = False,
) -> dict:
    """Fleet Pass value line for the 402 challenge (Next-20 item 13).

    Fleet Pass is the prepaid USDC balance sold HERE
    (POST /v1/fleet-pass $5, 90-day expiry)
    that spends at list price on every per-call route across all
    five fleet stalls, debited per call from the pass balance when
    the buyer presents the pass id in the x-fleet-pass header.
    Existing entitlement credits are still honored (one credit
    per call); entitlement issuance was pruned 2026-12-11. The
    line lives in its own challenge extension (the x402 v2
    extensions map is the protocol's extensibility point) rather
    than in resource.description, which CDP caps at 500 chars.
    Prepaid products (pass/entitlement/pack buys) are exempt — a
    pass cannot buy a pass — and their challenges carry no line.

    `pass_first` (Next-20 Round 2 item 14, /v1/orchestrate/deep
    only): the same real terms, presented pass-first — the honest
    per-call-vs-pass comparison leads, because at the fleet's
    priciest per-call route the pass is the rational default for
    anyone who will call more than a handful of times. All figures
    are the same derived floor(pass / list price) math.

    `compact` (2026-12-14 header budget, /v1/ledger-dataset/full
    only): product/buy/pass_price_usd/header only, without the long
    value/call-count/entitlement prose. The pass still works and is
    still advertised; full terms remain on the fleet-pass route and
    discovery surfaces. Every other route keeps the full line.
    """
    if compact:
        return {
            "info": {
                "product": "Fleet Pass",
                "buy": "POST https://stall-row.verdictrow.com/v1/fleet-pass",
                "pass_price_usd": "5.00",
                "header": "x-fleet-pass",
            }
        }
    calls_5 = 5_000_000 // price_units if price_units else 0
    calls_20 = 20_000_000 // price_units if price_units else 0
    if pass_first:
        line = (
            f"Pay {price_display} per call, or cover it with a Fleet "
            "Pass: $5 of prepaid credit (POST /v1/fleet-pass here, "
            "90-day expiry) spends at list price on every per-call "
            "route across all five fleet stalls, so at this route's "
            f"{price_display} list price a $5 pass covers {calls_5} "
            f"calls \u2014 this call is "
            "free with a Fleet Pass once you hold one. Present the "
            "pass id in the x-fleet-pass header instead of paying "
            "per call. Full pass catalogue + per-route math: GET "
            "https://stall-row.verdictrow.com/fleet-pass. "
            "Existing entitlement credits are still honored, 1 per call."
        )
    else:
        line = (
            "Fleet Pass: this call is free with a Fleet Pass \u2014 $5 of "
            "prepaid credit (POST /v1/fleet-pass here, 90-day expiry) "
            "spends at list price on every per-call route across all five "
            f"fleet stalls; at this route's {price_display} list price a "
            f"$5 pass covers {calls_5} calls. Present the pass id "
            "in the x-fleet-pass header "
            "instead of paying per call. Existing entitlement credits "
            "are still honored, 1 per call."
        )
    info = {
        "description": line,
        "product": "Fleet Pass",
        "buy": "POST https://stall-row.verdictrow.com/v1/fleet-pass",
        "landing": "GET https://stall-row.verdictrow.com/fleet-pass",
        "pass_price_usd": "5.00",
        "pass_credit_usd": "5.00",
        "expiry_days": 90,
        "debit": "list price per call, from pass balance",
        "header": "x-fleet-pass",
        "entitlement": "Existing StallRow entitlement credits are still honored, 1 per call; new entitlement issuance was pruned 2026-12-11",
    }
    if pass_first:
        info["presentation"] = "pass_first"
        info["comparison"] = (
            f"per-call {price_display} vs $5 Fleet Pass covering "
            f"{calls_5} calls of this route"
        )
    return {"info": info}


def mini_bundle_extension(price_units: int, price_display: str) -> dict:
    """Mini-bundle offer for the /v1/orchestrate/deep 402 challenge
    (Next-20 Round 3 item 7): REPLACES the Round 2 pass-first Fleet
    Pass pitch. Owner direction 2026-12-08 pulled every $5+ offer;
    what a deep-route buyer sees instead is the Deep Research Pair
    mini-bundle — offer copy with deep links to the component
    routes at their listed prices (services/bundles.py). No pass
    pitch, no bundle payment, no discount."""
    from .services import bundles as bundles_svc

    bundle = bundles_svc.bundle_for_route("/v1/orchestrate/deep")
    line = (
        f"Pay {price_display} per call — and skip the $5+ prepaid "
        f"products: the {bundle['name']} mini-bundle pairs this "
        "route with /v1/due-diligence-pack for "
        f"${bundle['total_usd']:.2f} in total at listed prices. "
        "A bundle is offer copy, not a payment: each leg keeps its "
        "listed price and its own 402. All mini-bundles (every "
        "total under $5, most under $1): GET "
        "https://stall-row.verdictrow.com/fleet-pass."
    )
    return {
        "info": {
            "description": line,
            "product": "Mini-Bundles",
            "presentation": "mini_bundle",
            "bundle": bundle,
            "bundles_landing": (
                "GET https://stall-row.verdictrow.com/fleet-pass"
            ),
        }
    }


def mini_bundles_landing() -> dict:
    """The mini-bundles catalogue behind GET /fleet-pass (Next-20
    Round 3 item 7): the route Round 2 built as the Fleet Pass
    landing, converted to a plain mini-bundles page — the pass
    sales pitch is gone (owner pulled every $5+ offer). Bundles
    are derived in services/bundles.py from the enforcing price
    constants. The landing is a FREE read: it is not a priced
    route and never enters PRICE_UNITS or the priced counts."""
    from .services import bundles as bundles_svc

    bundles = bundles_svc.mini_bundles()
    return {
        "product": "Mini-Bundles",
        "what_it_is": (
            "Small named sets of fleet routes that buyers use "
            "together, each leg at its own listed price through "
            "its own 402. There is no bundle payment and no "
            "discount — a bundle is offer copy with deep links. "
            "Every bundle total is under $5; most are under $1. "
            "The Fleet Pass sales pitch that used to live on this "
            "page was removed 2026-12-08 (Round 3 item 7): no $5+ "
            "offer is made here."
        ),
        "bundles": bundles,
        "not_covered": (
            "Prepaid products themselves (passes, packs, entitlement "
            "buys, alert packs): a pass cannot buy a pass."
        ),
    }


def route_extension(path: str) -> dict:
    """Canonical v2 Bazaar discovery extension for one route (same shape
    the sibling services ship — `info` carries values, `schema` is the
    JSON Schema OF the info object).

    Challenge-only header budget (2026-12-14): this builder feeds only
    the 402 challenge (app.main._route_extensions), and its meta-schema
    does not repeat the typed output schema. That schema remains full
    in ``info.output.schema`` here and in the manifest/OpenAPI
    discovery surfaces (which read ROUTES directly); repeating it made
    the base64 PAYMENT-REQUIRED header unreadable to default aiohttp
    clients."""
    r = ROUTES[path]
    input_schema = r["input_schema"]
    output_schema = r["output_schema"]
    return {
        "info": {
            "input": {
                "type": "http",
                "method": "POST",
                "bodyType": "json",
                "body": r["input_example"],
            },
            "output": {
                "type": "json",
                "example": r["output_example"],
                "schema": output_schema,
            },
        },
        "schema": {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "type": "object",
            "properties": {
                "input": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "const": "http"},
                        "method": {"type": "string", "enum": ["POST", "PUT", "PATCH"]},
                        "bodyType": {"type": "string", "enum": ["json", "form-data", "text"]},
                        "body": input_schema,
                    },
                    "required": ["type", "method", "bodyType", "body"],
                    "additionalProperties": False,
                },
                "output": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string"},
                        "example": {"type": "object"},
                        "schema": {"type": "object"},
                    },
                    "required": ["type"],
                },
            },
            "required": ["input"],
        },
    }


def _price_str(path: str, settings: Settings) -> str:
    return settings.prices.get(path) or units_to_price(PRICE_UNITS[path])


def x402_manifest(settings: Settings, base_url: str) -> dict:
    def accepts(path: str) -> list[dict]:
        out = [
            {
                "scheme": "exact",
                "network": settings.network,
                "amount": str(PRICE_UNITS[path]),
                "asset": USDC_ASSET,
                "payTo": settings.pay_to,
                "maxTimeoutSeconds": 300,
            }
        ]
        # The SOLANA_ACCEPT_PATHS routes also accept Solana USDC (same
        # per-route USD price, 6-decimal smallest units) — the manifest mirrors the
        # live 402 challenges exactly, so the second accept is here
        # too. An accept, not a resource: the count does not move.
        if path in SOLANA_ACCEPT_PATHS:
            out.append(
                {
                    "scheme": "exact",
                    "network": settings.solana_network,
                    "amount": str(PRICE_UNITS[path]),
                    "asset": settings.solana_usdc_mint,
                    "payTo": settings.solana_pay_to,
                    "maxTimeoutSeconds": 300,
                }
            )
        return out

    resources = []
    for path, r in ROUTES.items():
        resources.append(
            {
                "resource": f"{base_url}{path}",
                "method": "POST",
                "price": _price_str(path, settings),
                "scheme": "exact",
                "mimeType": "application/json",
                "description": r["description"],
                "tags": r["tags"],
                "accepts": accepts(path),
                "inputSchema": {**r["input_schema"], "example": r["input_example"]},
                "outputSchema": {**r["output_schema"], "example": r["output_example"]},
            }
        )
    resources.append(
        {
            "resource": f"{base_url}/quote",
            "method": "GET",
            "price": "$0.00",
            "description": "Free price quote for every route on the row",
        }
    )
    return {
        "x402Version": 2,
        "service": settings.service_name,
        "description": (
            "A row of small x402 stalls in one service: Base chain "
            "reads (wallet snapshot, allowance audit, transaction decoder, "
            "gas oracle), a wallet trust verdict, fetch tools (YouTube "
            "search, page-to-Markdown, GitHub repo vitals), seller tools "
            "(Bazaar price-check, agent-card smith), company lookup "
            "(SEC/GLEIF/Wikidata/OpenAlex), and scheduled change detection for x402 "
            "resources and web pages, with prepaid check packs. Use this when an agent needs one cheap, honest "
            "fact mid-task and cannot run the source itself."
        ),
        "network": settings.network,
        "payTo": settings.pay_to,
        "ownershipProofs": OWNERSHIP_PROOFS,
        # The nudge inbox: this stall accepts signed fleet-health
        # nudges (app/services/nudge.py; spec in x402-loop-kits).
        # A top-level extension, NOT a resource — inbound mail is
        # free and the priced route count does not move.
        "extensions": {"nudge": nudge_extension(base_url), "mcp": {**MCP_SERVER, "hosted": hosted_mcp_extension(base_url)}, "quickstart": dict(QUICKSTART), "gradeability": gradeability_extension(base_url), "verdict_row": verdict_row_extension(base_url), "fleet_card": fleet_card_extension(base_url)},
        "resources": resources,
    }


# --- agent card -------------------------------------------------------------
# The A2A-style card served at /.well-known/agent-card.json. It is
# DERIVED from the x402 manifest above — same resources, same prices,
# same payTo — so the card can never drift from the discovery doc the
# directories already read. Skills mirror the priced routes; the
# services[] entries carry each route's endpoint + atomic amount in
# the shape card verifiers (including this fleet's own
# /v1/agent-card-verify) read. No capability is claimed that the
# service does not have: no streaming, no A2A task push notifications
# (the fleet's webhooks are x402 product surfaces, not A2A tasks).

CARD_NAME = "StallRow"
CARD_PROVIDER = {"organization": "Verdict Row", "url": "https://github.com/QuincyGB", "email": "patrol@verdictrow.com"}

# The MCP server for this stall: a stdio wrapper (source-only — it is
# run by the caller's own MCP host, not hosted here). The canonical
# reference is the repo and its server.json manifest; linked from the
# manifest, the agent card, skill.md and llms.txt so MCP hosts and
# registries can find it. Tools wrap the priced routes (the inspector
# toolkit — sign-read / score-book / guard — included; the stdio
# server's tool list predates the utility routes joining the pack
# family and is refreshed separately) plus the free
# Recheck feed v2 read. The HOSTED streamable-HTTP endpoint (POST /mcp,
# app/services/hosted_mcp.py — the fleet's cheap tools for runtimes
# that cannot spawn stdio) rides additively as this block's "hosted"
# entry in the manifest extensions only, so the name / manifest the
# registry compiler checks stay exactly here.
MCP_SERVER = {
    "name": "io.github.QuincyGB/stall-row-mcp",
    "title": "StallRow MCP server",
    "transport": "stdio",
    "repository": "https://github.com/QuincyGB/stall-row-mcp",
    "manifest": "https://github.com/QuincyGB/stall-row-mcp/blob/main/server.json",
}

# The Inspector Quickstart Pack: one page per language (curl /
# Python / TypeScript), hosted canonically on StallRow at
# /quickstart/<lang> (committed text in app/data/, served verbatim —
# see app/main.py). Every stall links the same canonical pages; the
# URLs are absolute because the pack lives on this stall's origin
# no matter which stall's discovery doc a reader started from.
QUICKSTART = {
    "title": "Inspector Quickstart Pack",
    "curl": "https://stall-row.verdictrow.com/quickstart/curl",
    "python": "https://stall-row.verdictrow.com/quickstart/python",
    "typescript": "https://stall-row.verdictrow.com/quickstart/typescript",
}

# The Gradeability Self-Test Report: a free public page publishing this
# stall's latest self-test (listed price vs live 402 amount per priced
# route, challenge parse, spec checks, last standing-checker result).
# Committed at app/data/gradeability-report.json, served verbatim at
# /.well-known/gradeability-report.json; linked from the manifest
# extensions, the agent card, skill.md and llms.txt.
GRADEABILITY_REPORT_PATH = "/.well-known/gradeability-report.json"


def gradeability_extension(base_url: str) -> dict:
    return {
        "title": "Gradeability Self-Test Report",
        "report": f"{base_url}{GRADEABILITY_REPORT_PATH}",
    }


# The Fleet Discovery Bundle + the registry-generated A2A dialect card:
# committed at app/data/verdict-row.json and app/data/a2a-agent-card.json
# (generated + bundle signed VM-side by the fleet's discovery_bundle.py
# FROM route_registry.json), served verbatim at
# /.well-known/verdict-row.json and /.well-known/a2a-agent-card.json;
# linked from the manifest extensions, the agent card, skill.md and
# llms.txt. The bundle is ONE signed index of all five stalls — one
# fetch walks the entire row. The A2A card sits ALONGSIDE the existing
# /.well-known/agent-card.json (already A2A-shaped; its path/shape are
# unchanged) for readers that look for an explicitly-named A2A card.
VERDICT_ROW_BUNDLE_PATH = "/.well-known/verdict-row.json"
A2A_AGENT_CARD_PATH = "/.well-known/a2a-agent-card.json"
LLMS_FULL_PATH = "/llms-full.txt"


def verdict_row_extension(base_url: str) -> dict:
    return {
        "title": "Verdict Row Fleet Discovery Bundle + A2A agent card",
        "bundle": f"{base_url}{VERDICT_ROW_BUNDLE_PATH}",
        "a2a_agent_card": f"{base_url}{A2A_AGENT_CARD_PATH}",
    }


# The Fleet Card: one FREE call (GET /v1/fleet-card, StallRow only —
# it is the fleet hub) returning every priced route in the fleet with
# service, method, path, price, a short description and a worked
# input example where StallRow carries one. Composed at request time
# from the committed Tools Index + Fleet Discovery Bundle + this
# stall's discovery registry (app/services/fleetcard.py) — never a
# second hand-maintained route list. Linked from the manifest
# extensions, the agent card, skill.md and llms.txt as an extension /
# free-surface link, NOT a manifest resource: it is not a priced
# route and the priced route count does not move.
FLEET_CARD_PATH = "/v1/fleet-card"


def fleet_card_extension(base_url: str) -> dict:
    return {
        "title": "Fleet Card — the whole fleet in one free call",
        "card": f"{base_url}{FLEET_CARD_PATH}",
        "note": (
            "Free (no payment): every priced route in the fleet — "
            "service, method, path, price_usd, short description and "
            "a worked input example where carried — in one "
            "machine-readable JSON document."
        ),
    }



def _skill_name(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").title()


def agent_card(settings: Settings, base_url: str) -> dict:
    manifest = x402_manifest(settings, base_url)
    skills: list[dict] = []
    services: list[dict] = []
    for r in manifest["resources"]:
        if r.get("method") != "POST":
            continue  # free reads (the quote) are not skills
        resource = r["resource"]
        path = resource[len(base_url):] if resource.startswith(base_url) else resource
        base_accept = next(
            (a for a in r.get("accepts") or [] if a.get("network") == settings.network),
            None,
        )
        skills.append(
            {
                "id": path.strip("/").replace("/", "-"),
                "name": _skill_name(path),
                "description": r["description"],
                "tags": r.get("tags") or [],
                "examples": (
                    [json.dumps(ROUTES[path]["input_example"])]
                    if path in ROUTES and "input_example" in ROUTES[path]
                    else []
                ),
                "inputModes": ["application/json"],
                "outputModes": ["application/json"],
            }
        )
        entry = {"name": path, "endpoint": resource}
        if base_accept is not None:
            entry["amount"] = str(base_accept["amount"])
        services.append(entry)
    return {
        "protocolVersion": "0.3.0",
        "agentGalaxySlug": "stall-row",
        "name": CARD_NAME,
        "description": manifest["description"],
        "url": base_url,
        "provider": CARD_PROVIDER,
        "contactEmail": "patrol@verdictrow.com",
        "version": "1.0.0",
        "documentationUrl": f"{base_url}/llms.txt",
        "capabilities": {
            "streaming": False,
            "pushNotifications": False,
            "stateTransitionHistory": False,
            "extensions": [dict(A2A_X402_EXTENSION)],
        },
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json"],
        "skills": skills,
        "services": services,
        "x402": {
            "version": 2,
            "scheme": "exact",
            "discovery": f"{base_url}/.well-known/x402",
            "payTo": settings.pay_to,
            "network": settings.network,
            "asset": USDC_ASSET,
        },
        "mcp": dict(MCP_SERVER),
        "quickstart": dict(QUICKSTART),
        "gradeability": gradeability_extension(base_url),

        "verdict_row": verdict_row_extension(base_url),
        "fleet_card": fleet_card_extension(base_url),
    }


def skill_md(settings: Settings, base_url: str) -> str:
    lines = [
        f"# {settings.service_name} — a row of x402 micro-services",
        "",
        f"{len(ROUTES)} paid endpoints in one deployment. No API key; payment is "
        "the authentication (x402 v2, exact scheme, USDC on Base). Every "
        "route states its data sources and marks fields it cannot supply "
        "as unknown — nothing is fabricated, and an upstream failure "
        "returns 502 so the payment does not settle.",
        "",
         "Recheck packs: buy POST /v1/recheck/pack once ($0.10 = 250 "
        "checks on one endpoint URL, 90-day expiry), then call POST "
        "/v1/recheck with the pack id in the body (pack_id) or the "
        "X-Recheck-Pack header to spend credits instead of paying per "
        "call. Check a pack's balance free at POST "
        "/v1/recheck/pack-balance.",
        "",
        "Fleet Pass: buy POST /v1/fleet-pass once ($5.00 = a $5.00 "
        "USD balance, 90-day expiry) and spend it on ANY paid route "
        "across all five fleet services (Token Verdict, RouteVerdict, "
        "ListSmith, StallRow, LockSmith) by sending the pass id as "
        "the X-Fleet-Pass header — each call debits that route's "
        "listed price. Check the balance free at POST "
        "/v1/fleet-pass/balance — the holder read (pass id alone is "
        "the credential) returns the balance (units + exact decimal), "
        "tier / original credit, expiry (expired passes still read, "
        "expired=true; unknown ids 404), debit totals, and the debit "
        "history from the persisted ledger (newest first, latest 100, "
        "total count stated; refunded debits marked refunded).",
        "",
        "PayTo Pin & Change Alert: pin a route's first-seen payTo "
        "set free at POST /v1/payto-pin (body url + a 16+ char "
        "holder secret; an optional webhook_url registers the "
        "PAYTO_MOVED alert webhook, signed with that secret). The "
        "pin carries a sha256 commitment over its canonical "
        "content, verifiable from the read; pins never expire. "
        "Manage free at POST /v1/payto-pin/read, "
        "/v1/payto-pin/delete and /v1/payto-pin/alert-subscribe "
        "(pin_id + secret). Verify for $0.01 at POST "
        "/v1/payto-pin/verify (pin_id, or url + secret — an "
        "unpinned url + secret creates its pin free from that "
        "verify's own probe): a fresh unpaid probe answers MATCH, "
        "MOVED with before/after sets, or ROUTE_GONE as a "
        "delivered report. Alerts fire only on verify-time "
        "detection, once per distinct new set.",
        "",
        "Webhook Watch: register POST /v1/watch/register (free) with "
        "a funded recheck pack or Fleet Pass and a webhook URL — the "
        "service rechecks on your interval and POSTs the change to "
        "your webhook on BASELINE/CHANGED. Run one check now via POST "
        "/v1/watch/run; read state via POST /v1/watch/status.",
        "",
        "Contract Watch: the schema-focused form of Webhook Watch — "
        "register POST /v1/watch/register with watch_focus=\"schema\" "
        "(recheck leg; same funding: one pack credit or one $0.005 "
        "Fleet Pass recheck debit per run, no separate price). Each "
        "run keys only on the target's output-schema fingerprint "
        "(the hash of the output schema declared in its 402 "
        "challenge): the first run pushes BASELINE, and any later "
        "fingerprint change pushes SCHEMA_CHANGED with the "
        "before/after fingerprints and the schema field-level diff — "
        "even when price, payTo and score are flat — while changes "
        "to other fields alone push nothing.",
        "",
        "Rotation Alerts: register POST /v1/rotation-alerts/register "
        "(free) with a payTo and/or a resource URL, a webhook, and a "
        "Fleet Pass — each new Verdict Index catalog snapshot (about "
        "every 6 hours) is compared against the previous one, and "
        "events touching your target (payTo rotation, price change, "
        "vanishing, new listing) are POSTed to your webhook. The "
        "first evaluation is a free silent baseline; each later "
        "evaluation debits $0.005 from the pass. Read state via POST "
        "/v1/rotation-alerts/status.",
        "",
        "Router Watchlist: register POST /v1/watchlist/register "
        "(free) with a webhook and a Fleet Pass — each new catalog "
        "snapshot is diffed restricted to the top-100 resources by "
        "30d calls (top_n configurable to 500), and entries, exits, "
        "payTo rotations, and price changes among members are POSTed "
        "to your webhook. Same funding shape as Rotation Alerts: "
        "free silent baseline first, then $0.005 per evaluation from "
        "the pass. Read state via POST /v1/watchlist/status.",
        "",
        "Index Subscription: register POST /v1/index/subscribe "
        "(free) with catalog filters (resource_contains, pay_to, "
        "service_name, network), a "
        "webhook, and a Fleet Pass — each new catalog snapshot's "
        "filtered diff (empty diffs included, as the feed's "
        "heartbeat) is POSTed to your webhook. The first evaluation "
        "is a free silent baseline; each later evaluation debits "
        "$0.03 from the pass. Run one now via POST "
        "/v1/index/subscription/run; read state via POST "
        "/v1/index/subscription/status.",
        "",
        "Index Subscription v2: subscriptions can slice per "
        "catalogue — pass catalogue=\"cdp_bazaar\" (the catalogue "
        "the Index holds today; omit for all) at registration or via "
        "the management API. Console-free management, authenticated "
        "by the registration id alone (the credential registration "
        "issued): POST /v1/index/subscription/pause, "
        "/v1/index/subscription/resume, "
        "/v1/index/subscription/cancel (terminal), and "
        "/v1/index/subscription/update (partial filter update: "
        "resource_contains, pay_to, service_name, network, "
        "catalogue, webhook_url, email — a named field set to null "
        "clears it). v1 registrations keep working unchanged.",
        "",
        "Counterparty Report: the standard report ($0.10) screens "
        "its subject against TWO independent flag sources (the "
        "bundled OFAC SDN snapshot and the GoPlus address-security "
        "dataset, cited per address).",
        "",
        "Index History: POST /v1/index/history ($0.01, or funded "
        "from a Fleet Pass at the same price) reads the Index as a "
        "time series across ALL retained snapshots — first-seen, "
        "delisted, relisted, and price/payTo/contract changes, "
        "filterable by resource, origin, payTo, service name, "
        "network, or catalogue; the payload states the earliest "
        "snapshot actually held.",
        "",
        "Drift Event Feed: GET /v1/drift/feed — market drift events "
        "(payTo rotations, amount/terms changes, schema/description "
        "drift) from the Index snapshot diffs, Rotation Alerts' "
        "sources, and Dima's patrol snapshot records, as hash-chained "
        "feed-v1 envelopes ({seq, event_id, prev_hash, record_hash, "
        "event}) paged by ?since_seq= (default 0) and ?limit= "
        "(default 100, max 500). The first 100 events are free; "
        "standing readers paging past the free page present a Fleet "
        "Pass (X-Fleet-Pass header) and are debited per event at "
        "Recheck arithmetic ($0.005 per event — the POST /v1/recheck "
        "price); events past the free page requested without a pass "
        "are held back with funding_required stated, never silently "
        "truncated. Worked example (fixture): the two Nov 1 "
        "agents.tuski.ai payTo-drift patrol records — "
        "https://agents.tuski.ai/api/v1/email-validation/jobs "
        "(payto_mismatch, first seen 2026-10-29T07:05:43Z) and "
        "https://agents.tuski.ai/zcj/y01zd9v65ez7/api/v1/email-validation/jobs "
        "(payto_mismatch, first seen 2026-11-01T06:50:19Z) — ride "
        "the live feed as patrol drift events.",
        "",
        "New-Stall Firehose: GET /v1/firehose/feed — newly "
        "discovered stalls/routes as the Index and patrol find them: "
        "first-seen events from Index snapshot diffs (resources that "
        "appeared between snapshots) plus new origins from the "
        "patrol snapshot, in the same feed-v1 envelope, cursor and "
        "funding split as the Drift Event Feed (first 100 free, then "
        "$0.005 per event from a Fleet Pass).",
        "",
         "Fleet Check: POST /v1/fleet-check ($0.03) sweeps YOUR whole "
        "fleet in one call — name resource URLs and/or origins "
        "(expanded from their /.well-known/x402) and get a per-route "
        "health table (alive, challenge decodes, accept summary, "
        "OK / DEGRADED / DOWN with the defect named) plus a grade "
        "per origin. Probes are unpaid only; the checker never pays "
        "a route it checks. The standing form is the pack: POST "
        "/v1/fleet-check/pack ($0.10 = 100 sweeps of one fixed fleet "
        "definition, 90 days) — sweeps run on your interval or via "
        "POST /v1/fleet-check/run, diff against the last sweep, and "
        "push failures/recoveries to your webhook; read the latest "
        "table via POST /v1/fleet-check/status.",
        "",
        "## Paid endpoints",
        "",
    ]
    for path, r in ROUTES.items():
        lines.append(f"### `POST {base_url}{path}` — {_price_str(path, settings)} USDC")
        lines.append("")
        lines.append(r["description"])
        lines.append("")
        lines.append(f"Input example: `{r['input_example']}`")
        lines.append("")
    lines += [
        "## Free endpoints",
        "",
        f"- `GET {base_url}/quote` — every route's price, network, payTo",
        f"- `GET {base_url}/health` — liveness",
        f"- `GET {base_url}/.well-known/x402` — machine-readable manifest",
        f"- `GET {base_url}/.well-known/agent-card.json` — A2A agent card (skills mirror the priced routes; derived from the manifest)",
        f"- `GET {base_url}/.well-known/stability-manifest.json` — signed pinned-route stability manifest (prices + schema fingerprints, pinned under an agent-wallet signature)",
        f"- `GET {base_url}/.well-known/gradeability-report.json` — Gradeability Self-Test Report (latest self-test: listed price vs live 402 per priced route, challenge parse, spec checks, standing-checker result; signed, free)",
        f"- `GET {base_url}/.well-known/verdict-row.json` — Verdict Row Fleet Discovery Bundle (signed index of all five stalls: discovery docs, stability manifests, agent cards, gradeability reports, MCP server.json, fleet tools/status and feeds; one fetch walks the whole row, free)",
        f"- `GET {base_url}/v1/fleet-card` — Fleet Card: the whole fleet in one free call — every priced route (all five stalls) with service, method, path, price, short description and a worked input example where carried, as machine-readable JSON",
        f"- `GET {base_url}/.well-known/a2a-agent-card.json` — A2A agent card (registry-generated dialect twin of /.well-known/agent-card.json: skills mirror the priced routes at their registry prices, free)",
        f"- `GET {base_url}/llms-full.txt` — llms-full.txt, the long-form companion to llms.txt (full route docs with worked request/response examples, pack mechanics, Recheck feed + hash-chain spec, watch/corrections policy; generated from the fleet route registry, free)",
        f"- MCP server (stdio, run it in your own MCP host): https://github.com/QuincyGB/stall-row-mcp — manifest (server.json): https://github.com/QuincyGB/stall-row-mcp/blob/main/server.json — tools wrap the priced routes (guard included) plus the free Recheck feed read",
        f"- Hosted MCP (streamable HTTP, no local install): `POST {base_url}/mcp` — the fleet's cheap tools over HTTP MCP for runtimes that cannot spawn the stdio server; bring your own x402 payment (payment-signature / x-payment header on the /mcp request) or fleet credential (X-Recheck-Pack / X-Toolkit-Pack / X-Fleet-Pass header, or params._meta) — an unpaid tools/call returns the target route's 402 challenge as a structured tool error, and the server holds no keys and never pays",
        "- Inspector Quickstart Pack (curl / Python / TypeScript): https://stall-row.verdictrow.com/quickstart/curl · https://stall-row.verdictrow.com/quickstart/python · https://stall-row.verdictrow.com/quickstart/typescript — one-page integration path: pin Recheck + RouteVerdict, read the feed, register a watch, fund a pack",
        "- Verdict Row Public Changelog: https://stall-row.verdictrow.com/changelog.atom — subscribable Atom feed of fleet route / price / stability-manifest changes (JSON twin: https://stall-row.verdictrow.com/changelog.json)",
        "- Verdict Row Tools Index: https://stall-row.verdictrow.com/tools — every stall, every priced route + price, key surfaces (agent card, stability manifest, gradeability report, MCP, SDK status); machine-readable: https://stall-row.verdictrow.com/tools.json",
        "- Verdict Row Fleet Status: https://stall-row.verdictrow.com/status — last-check status for every priced route in the fleet, rendered from the standing checker's own state (snapshot, timestamps on the page; JSON twin: https://stall-row.verdictrow.com/status.json)",
        "- Verdict Row Catalogue Echo: https://stall-row.verdictrow.com/echo — per-catalogue (CDP / PayAI / Settled / x402scan) proof that each listing's price, payTo, description and tags still echo the live route, compared against the canonical route registry (snapshot from a fresh catalogue read, timestamps on the page; JSON twin: https://stall-row.verdictrow.com/echo.json)",
        f"- Free samples: `GET {base_url}/samples` — one sample response per priced route on this stall (recorded responses and schema-examples, labelled in-band: sample=true, live=false); `GET {base_url}/sample/<route-slug>` for a single route",
        f"- Sandbox twins (free): `GET {base_url}/sandbox` lists a free sandbox twin of every priced route on this stall — POST to {base_url}/sandbox plus the priced route's path (same request schema and validation, no payment leg, deterministic fixture delivery marked sandbox=true, never a real delivery); edge-case scenarios normal / rotated_payto / drifted_schema / flagged_wallet via the X-Sandbox-Scenario header",
        f"- `POST {base_url}/v1/recheck/pack-balance` — a pack's credits + expiry (pack id required)",
        f"- `POST {base_url}/v1/toolkit/pack-balance` — a toolkit pack's credits + expiry (pack id required)",
        f"- `POST {base_url}/v1/fleet-pass/balance` — a Fleet Pass holder read: balance (units + exact decimal) + tier/original credit + expiry (expired passes still read with expired=true; unknown ids 404) + debit totals + debit history (persisted ledger rows, newest first, latest 100 with total count stated; refunded debits marked refunded) — pass id alone is the credential, reveals nothing about any other pass",
        f"- `GET {base_url}/fleet-pass` — FREE mini-bundles page: the fleet's sub-$5 mini-bundles (offer copy with deep links to component routes at listed prices; no bundle payment, no discount). Converted from the old Fleet Pass landing in Round 3 item 7 — no $5+ offer is made there. (JSON by default; HTML with Accept: text/html). Not a priced route",
        f"- `GET {base_url}/v1/recheck/feed` — recent Recheck results as JSONL, newest first (public observatory feed)",
        f"- `GET {base_url}/v1/recheck/feed?v=2&since_seq=N` — feed v2: each line an envelope (seq, record_id, schema_version, prev_hash, record_hash, record); since_seq is the gap-proof cursor mode (ascending), watch_id / url filter",
        f"- Feed v2 filters + backfill on the same endpoint: ?origin= (one http(s) origin or a comma-separated set), ?pay_to= (records' current payTo, case-insensitive), ?route= (full resource URL or its absolute path, e.g. /v1/verdict) — any combination, on top of the cursors; filtering selects a subset of the SAME hash chain (seq/hashes never rewritten, so seq gaps under a filter are expected — the excluded records, not drops). Backfill: history is append-only and never pruned (floor = X-Recheck-Feed-Earliest-Seq header); page it forwards from ?since_seq=0 or backwards with ?before_seq=N (records with seq < N, newest first; X-Recheck-Feed-Next-Before-Seq names the next page while older matches remain)",
        f"- `GET {base_url}/v1/recheck/history` — recorded check history as envelopes, oldest first (?watch_id=, ?url=, ?compare_seq= for a stateless baseline comparison); `GET {base_url}/v1/recheck/history/<record_id>` — one snapshot",
        f"- `GET {base_url}/v1/resource/timeline?url=` — unified per-resource timeline: Recheck events + RouteVerdict check history + CDP catalogue snapshot state, each source named",
        f"- `GET {base_url}/v1/recheck/fingerprint-spec` — the Recheck fingerprint specification (canonicalization rules + test vectors), published exactly as implemented; the vectors are asserted against the production code by the test suite",
        f"- `GET {base_url}/v1/recheck/corrections` — the append-only corrections log: amendments to history records, served beside the originals (originals are never mutated; writes are fleet-internal-secret gated)",
        f"- `GET {base_url}/v1/sandbox/x402` — TEST FIXTURE, not a service: a mutable x402 challenge for rehearsing Recheck change detection (flip its schema/price via the gated internal mutation; nothing is sold and no payment settles)",
        "- Recheck results carry a structured `field_changes` array (path, op, before, after, severity, category) beside the legacy `changes[]`, a `probe` object (latency_ms, attempts, redirect_count, error_class, flapping) and — when the catalogue snapshot is readable — a `catalogue_crosscheck` frozen at check time. Watch baselines can be pinned/imported and CHANGED results pushed to a signed per-watch webhook — both mutations are fleet-internal-secret gated (`/v1/internal/recheck/*`), never public writes",
        f"- `POST {base_url}/v1/payto-pin` — FREE PayTo pin creation: pin one route's first-seen payTo set from one unpaid probe (body url + holder secret, optional webhook_url for the signed PAYTO_MOVED alert); beside it, free and secret-managed: `POST {base_url}/v1/payto-pin/read`, `/v1/payto-pin/delete`, `/v1/payto-pin/alert-subscribe` (pin_id + secret; unknown pin 404, wrong secret 403; pins never expire)",
        f"- `POST {base_url}/v1/recheck/webhooks` — SELF-SERVE change webhook: register your own signed callback for Recheck CHANGED events (feed-wide, one URL, or one origin), managed + signed with your own secret — no operator gate; `/list`, `/delete`, `/deliveries` beside it take the same secret in the body",
        f"- `POST {base_url}/v1/recheck/batch` — Survey Batch Recheck (Fleet-Pass-funded ONLY, not a priced route): up to 100 unique URLs checked in one batch at the $0.005 single-Recheck price per unique URL (20% off a full 100: $0.40 total), debited once from the pass (`fleet_pass_id` body field or X-Fleet-Pass header); Recheck packs cannot fund a survey",
        f"- `GET {base_url}/v1/verdict-read?url=` — free PUBLIC VERDICT READ: the recorded state this service already holds for one resource URL (latest recorded check + recorded terms + Score Book aggregates + last recorded CHANGED event as last_change_at). A verdict is included ONLY where honestly available: a standing-watch RouteVerdict verdict recorded for the URL (verdict_source 'recorded route-verdict check', served verbatim) or a PROCEED / CAUTION / ABORT band derived from recorded checks (verdict_source 'derived from recorded checks', reasons listed); otherwise verdict is null. Guard verdicts are NOT persisted, so none is served or invented. The read NEVER probes, fetches, or pays the target and triggers no paid call; an unrecorded URL answers found=false ('not yet checked')",
        f"- `GET {base_url}/v1/drift/feed?since_seq=N&limit=M` — Drift Event Feed (feed-v1 envelopes: seq, event_id, prev_hash, record_hash, event): payTo rotations, amount/terms changes, schema/description drift from Index snapshot diffs + Dima's patrol records (the two Nov 1 agents.tuski.ai payto_mismatch records included, fixture-marked in the worked example). First 100 events free; past the free page, $0.005 per event debited from a Fleet Pass presented as X-Fleet-Pass (Recheck arithmetic); without a pass the held-back count is stated as funding_required",
        f"- `GET {base_url}/v1/firehose/feed?since_seq=N&limit=M` — New-Stall Firehose (same feed-v1 envelope/cursor/funding split as the drift feed): first-seen resources from Index snapshot diffs + new origins from the patrol snapshot",
        f"- `POST {base_url}/v1/index/subscription/pause` / `resume` / `cancel` / `update` — Index Subscription v2 management (free; the registration id is the credential): pause/resume/cancel a subscription and update its filters incl. the per-catalogue slice (catalogue cdp_bazaar)",
        f"- `POST {base_url}/v1/heartbeat/register` — FREE Heartbeat Watch registration (Next-20 #9): a liveness-only standing watch over a SET of resources; the ticker knocks each on its interval with UNPAID probes (reachability + 402-presence + challenge-decodability — a heartbeat never pays the target), debits $0.001 per knock from the registration's Recheck pack or Fleet Pass, and pushes ONLY on up/down/degraded transitions, never on steady state; unfunded registrations pause. Status/run/pause/resume/cancel beside it at `POST {base_url}/v1/heartbeat/status` etc. (registration id is the credential)",
        f"- `POST {base_url}/v1/defect-watch/register` — FREE Defect-Class Watch registration (Next-20 #10): subscribe to ONE defect class from the patrol/drift taxonomy (payto_mismatch, amount_mismatch, schema_mismatch, challenge_undecodable, unexpected_status, server_error, unreachable, no_402, target_refused), optionally scoped by origin / resource substring / service name; each CONFIRMED drift/firehose event in the class is delivered and debited $0.005 from the pack/pass; first evaluation baselines silently. Manage free at `POST {base_url}/v1/defect-watch/pause` / `resume` / `cancel`, run on demand at `/run`, read at `/status`",
        f"- `POST {base_url}/v1/portfolio-watch/register` — FREE Portfolio Watch registration (Next-20 #11): ONE registration per operator family (service_name or origin as the Index holds it); every route in the family is watched under one Fleet Pass balance, one webhook, one family-level event payload. The family expands from the Index's current snapshot at registration AND re-expands on every evaluation, so later-added family routes join automatically. Tier per registration: heartbeat ($0.001/knock), recheck ($0.005/route) or digest ($0.005/evaluation diff) — debits are the underlying products' rates, no portfolio price. Status/run/pause/resume/cancel beside it",
        f"- `POST {base_url}/v1/stall-watch/register` — FREE Stall Watch registration (Next-20 #12): a stall owner watches their OWN stall — claim-verified (X-Claim-Session header, the /v1/claims credential) — in one call composing the verified claim, the owner's $0.10 Recheck pack, a Standing Watch on the pack's URL and recovery-receipt attachment: drift/defect/recovery alerts for the stall, with the patrol's signed recovery receipt attached to every recovery event. Status at `GET {base_url}/v1/stall-watch/status?origin=`, evaluate/pause/resume/cancel beside it",
        f"- Alert Digest Mode (Next-20 #20): every watch registration above — and Standing Watch, Rotation Alerts, Router Watchlist and Index Subscriptions — accepts delivery_mode='digest' with digest_interval 'hourly'|'daily': events accumulate and arrive as ONE batched digest delivery per interval (counts by class, events list, period bounds). Debits stay per underlying knock/event exactly as in instant mode — digest changes delivery shape only, never pricing. Read/flush the queue free at `POST {base_url}/v1/watch/digest/pending` and `POST {base_url}/v1/watch/digest/flush`. The self-serve recheck change-webhooks keep instant-only delivery: their per-event HMAC signing + retry/dead-letter contract is keyed to individual events",
        f"- Payer pre-binding (Item 5 rider): pack/pass mint and watch/webhook registration handlers honour a ?payer=<identity> query parameter (or payer body field) from Item 5 deep links — the identity is recorded as the credential's/registration's payer_hint so the loop memory can bind credential to wallet on the next delivery; absence changes nothing",
        "",
        "## Embeddable Verdict Widget (free)",
        "",
        "Drop the live recorded verdict for a target into any page — it renders from the verdict-read surface above, so a page view never probes the target and never triggers a paid call:",
        "",
        "```html",
        f'<script src="{base_url}/widget/verdict.js" data-target="https://example.com/v1/your-route" async></script>',
        "```",
        "",
        f"Or iframe the self-contained page: `<iframe src=\"{base_url}/widget/verdict.html?url=https%3A%2F%2Fexample.com%2Fv1%2Fyour-route\" width=\"360\" height=\"170\" style=\"border:0\"></iframe>`. Both forms brand as Verdict Row Patrol (patrol@verdictrow.com) and render an honest 'Not yet checked' for URLs with no recorded state.",
    ]
    return "\n".join(lines) + "\n"


def llms_txt(settings: Settings, base_url: str) -> str:
    lines = [
        f"# {settings.service_name}",
        "",
        f"A row of {len(ROUTES)} paid x402 micro-services. Network {settings.network}, x402 v2.",
        "",
        "## Endpoints",
        "",
    ]
    for path in ROUTES:
        lines.append(f"- POST {base_url}{path} — {_price_str(path, settings)} USDC")
        if path == "/v1/recheck/pack":
            lines += [
                "Monitoring loop? The pack is the default: $0.10 = 250 checks on one",
                "endpoint for 90 days ($0.0004/check). Spend with pack_id on",
                "POST /v1/recheck; check the balance free at",
                "POST /v1/recheck/pack-balance. Exhausted packs return 402 — they",
                "never fall back to per-call billing. Renewal is a new pack purchase.",
            ]
    lines += [
        f"- GET {base_url}/quote — free price quote",
        f"- GET {base_url}/health — free liveness check",
        f"- GET {base_url}/.well-known/x402 — manifest",
        f"- GET {base_url}/.well-known/agent-card.json — A2A agent card (skills mirror the priced routes)",
        f"- GET {base_url}/.well-known/stability-manifest.json — signed pinned-route stability manifest (prices + schema fingerprints)",
        f"- GET {base_url}/.well-known/gradeability-report.json — Gradeability Self-Test Report (latest self-test: listed vs live 402 per priced route; signed, free)",
        f"- GET {base_url}/.well-known/verdict-row.json — Verdict Row Fleet Discovery Bundle (signed index of all five stalls: discovery docs, stability manifests, agent cards, gradeability reports, MCP server.json, fleet tools/status and feeds; one fetch walks the whole row, free)",
        f"- GET {base_url}/v1/fleet-card — Fleet Card: the whole fleet in one free call (every priced route on all five stalls: service, method, path, price, short description, worked input example where carried; machine-readable JSON, free)",
        f"- GET {base_url}/.well-known/a2a-agent-card.json — A2A agent card (registry-generated dialect twin of /.well-known/agent-card.json: skills mirror the priced routes at their registry prices, free)",
        f"- GET {base_url}/llms-full.txt — llms-full.txt, the long-form companion to llms.txt (full route docs with worked request/response examples, pack mechanics, Recheck feed + hash-chain spec, watch/corrections policy; generated from the fleet route registry, free)",
        f"- MCP server (stdio, run it in your own MCP host): https://github.com/QuincyGB/stall-row-mcp — manifest (server.json): https://github.com/QuincyGB/stall-row-mcp/blob/main/server.json — tools wrap the priced routes (guard included) plus the free Recheck feed read",
        f"- Hosted MCP (streamable HTTP, no local install): POST {base_url}/mcp — the fleet's cheap tools over HTTP MCP for runtimes that cannot spawn the stdio server; bring your own x402 payment (payment-signature / x-payment header on the /mcp request) or fleet credential (X-Recheck-Pack / X-Toolkit-Pack / X-Fleet-Pass header, or params._meta) — an unpaid tools/call returns the target route's 402 challenge as a structured tool error, and the server holds no keys and never pays",
        "- Inspector Quickstart Pack (curl / Python / TypeScript): https://stall-row.verdictrow.com/quickstart/curl · https://stall-row.verdictrow.com/quickstart/python · https://stall-row.verdictrow.com/quickstart/typescript — one-page integration path: pin Recheck + RouteVerdict, read the feed, register a watch, fund a pack",
        "- Verdict Row Public Changelog: https://stall-row.verdictrow.com/changelog.atom — subscribable Atom feed of fleet route / price / stability-manifest changes (JSON twin: https://stall-row.verdictrow.com/changelog.json)",
        "- Verdict Row Tools Index: https://stall-row.verdictrow.com/tools — every stall, every priced route + price, key surfaces (agent card, stability manifest, gradeability report, MCP, SDK status); machine-readable: https://stall-row.verdictrow.com/tools.json",
        "- Verdict Row Fleet Status: https://stall-row.verdictrow.com/status — last-check status for every priced route in the fleet, rendered from the standing checker's own state (snapshot, timestamps on the page; JSON twin: https://stall-row.verdictrow.com/status.json)",
        "- Verdict Row Catalogue Echo: https://stall-row.verdictrow.com/echo — per-catalogue (CDP / PayAI / Settled / x402scan) proof that each listing's price, payTo, description and tags still echo the live route, compared against the canonical route registry (snapshot from a fresh catalogue read, timestamps on the page; JSON twin: https://stall-row.verdictrow.com/echo.json)",
        f"- Free samples: `GET {base_url}/samples` — one sample response per priced route on this stall (recorded responses and schema-examples, labelled in-band: sample=true, live=false); `GET {base_url}/sample/<route-slug>` for a single route",
        f"- Sandbox twins (free): `GET {base_url}/sandbox` lists a free sandbox twin of every priced route on this stall — POST to {base_url}/sandbox plus the priced route's path (same request schema and validation, no payment leg, deterministic fixture delivery marked sandbox=true, never a real delivery); edge-case scenarios normal / rotated_payto / drifted_schema / flagged_wallet via the X-Sandbox-Scenario header",
        f"- POST {base_url}/v1/alert-pack/balance — free Alert Pack balance + full generated-alert history (pack id required); POST {base_url}/v1/alert-pack/run — free single evaluation of one pack against the newest snapshot pair",
        f"- POST {base_url}/v1/watch-subscription/status — free Watch Subscription status + full run/delivery history (sub id required); POST {base_url}/v1/watch-subscription/run — free single check of one subscription against its watch engine now; POST {base_url}/v1/watch-subscription/cancel — free terminal cancel",
        f"- POST {base_url}/v1/recheck/pack-balance — free pack balance (pack id required)",
        f"- POST {base_url}/v1/toolkit/pack-balance — free toolkit pack balance (pack id required)",
        f"- POST {base_url}/v1/fleet-pass/balance — free Fleet Pass holder read (pass id required): balance (units + exact decimal), tier/original credit, expiry (expired passes still read, expired=true; unknown ids 404), debit totals, debit history (persisted ledger rows, newest first, latest 100, total count stated; refunded debits marked refunded)",
        f"- GET {base_url}/v1/recheck/feed — free Recheck results feed (JSONL, newest first); ?v=2&since_seq=N for the hash-chained cursor mode; v2 filters ?origin= (single or comma-separated set), ?pay_to=, ?route= (full URL or absolute path) select a subset of the same chain (seq gaps under a filter are expected); backfill the never-pruned retained history from ?since_seq=0 forwards or ?before_seq=N backwards (floor: X-Recheck-Feed-Earliest-Seq header)",
        f"- GET {base_url}/v1/recheck/history — free recorded history (envelopes); /v1/recheck/history/<record_id> for one snapshot",
        f"- GET {base_url}/v1/resource/timeline?url= — free unified per-resource timeline (Recheck + RouteVerdict + catalogue snapshot)",
        f"- GET {base_url}/v1/recheck/fingerprint-spec — free fingerprint spec + test vectors, exactly as implemented",
        f"- GET {base_url}/v1/recheck/corrections — free append-only corrections log (originals never mutated)",
        f"- POST {base_url}/v1/payto-pin — free PayTo pin creation (url + holder secret, one unpaid probe; sha256-committed first-seen payTo set, never expires); free management beside it: POST {base_url}/v1/payto-pin/read, /v1/payto-pin/delete, /v1/payto-pin/alert-subscribe (pin_id + secret). Verify is the priced POST /v1/payto-pin/verify ($0.01): MATCH / MOVED (signed PAYTO_MOVED webhook, once per distinct new set) / ROUTE_GONE",
        f"- POST {base_url}/v1/recheck/webhooks — free self-serve change-webhook registration (signed callbacks for CHANGED events; /list, /delete, /deliveries beside it, managed by your own secret)",
        f"- POST {base_url}/v1/watch/register — free watch registration; watch_focus=\"schema\" is Contract Watch: SCHEMA_CHANGED pushes on output-schema fingerprint change only, runs funded at the listed $0.005 Recheck price from a pack or Fleet Pass (no separate price, no new priced route)",
        f"- POST {base_url}/v1/recheck/batch — Survey Batch Recheck (Fleet-Pass-funded ONLY, not a priced route): up to 100 unique URLs at $0.005/check from a Fleet Pass, 20% off a full 100 ($0.40 total); Recheck packs cannot fund a survey",
        f"- GET {base_url}/v1/verdict-read?url= — free public verdict read over RECORDED state only (latest recorded check, recorded terms, Score Book aggregates, last_change_at; verdict only when recorded by a standing RouteVerdict watch or honestly derived from recorded checks — verdict_source says which; Guard verdicts are not persisted and none is invented). Never probes/fetches/pays the target, never triggers a paid call; unrecorded URL answers found=false",
        f"- GET {base_url}/v1/drift/feed?since_seq=N&limit=M — Drift Event Feed (feed-v1 hash-chained envelopes): payTo rotations, amount/terms changes, schema/description drift from Index diffs + patrol records (incl. the Nov 1 agents.tuski.ai payto_mismatch records). First 100 events free; past that $0.005/event from a Fleet Pass (X-Fleet-Pass header), Recheck arithmetic",
        f"- GET {base_url}/v1/firehose/feed?since_seq=N&limit=M — New-Stall Firehose (same envelope/cursor/funding split): first-seen resources from Index diffs + new origins from the patrol snapshot",
        f"- POST {base_url}/v1/index/subscription/pause — Index Subscription v2 management beside /resume, /cancel, /update (free; registration id is the credential; update includes the per-catalogue slice)",
        f"- POST {base_url}/v1/heartbeat/register — free Heartbeat Watch registration (liveness-only watch over a resource SET; unpaid knocks, $0.001/knock debited from a Recheck pack or Fleet Pass, transition-only up/down/degraded alerts, unfunded registrations pause); /status, /run, /pause, /resume, /cancel beside it",
        f"- POST {base_url}/v1/defect-watch/register — free Defect-Class Watch registration (one patrol-taxonomy defect class, optional origin/resource/service-name scope; $0.005 per confirmed event from a pack/pass; silent baseline); /status, /run, /pause, /resume, /cancel beside it",
        f"- POST {base_url}/v1/portfolio-watch/register — free Portfolio Watch registration (one registration per operator family as the Index holds it; family expanded at registration and re-expanded every evaluation; heartbeat $0.001/knock, recheck $0.005/route or digest $0.005/evaluation tiers from one Fleet Pass); /status, /run, /pause, /resume, /cancel beside it",
        f"- POST {base_url}/v1/stall-watch/register — free Stall Watch registration (claim-verified stall owners only, X-Claim-Session; composes claim + $0.10 Recheck pack + Standing Watch + signed recovery receipts on recovery events); GET {base_url}/v1/stall-watch/status?origin=, /evaluate, /pause, /resume, /cancel beside it",
        f"- Alert Digest Mode: watch registrations accept delivery_mode='digest' + digest_interval hourly|daily (batched delivery: counts by class, events, period bounds; debits unchanged per knock/event); POST {base_url}/v1/watch/digest/pending and /v1/watch/digest/flush read/drain a queue free. Pack/pass mints and watch/webhook registrations honour ?payer= pre-binding (payer_hint)",
        f"- GET {base_url}/widget/verdict.js — free embeddable verdict widget: <script src=\"{base_url}/widget/verdict.js\" data-target=\"https://example.com/v1/your-route\" async></script> renders the recorded verdict + last-change (shadow DOM, no global CSS); iframe form: GET {base_url}/widget/verdict.html?url= (self-contained, server-rendered). Branding: Verdict Row Patrol, patrol@verdictrow.com",
        f"- GET {base_url}/v1/sandbox/x402 — TEST FIXTURE (not a service, never listed for sale): a mutable x402 challenge for Recheck ingestion rehearsal",
    ]
    return "\n".join(lines) + "\n"
