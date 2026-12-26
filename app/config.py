"""Settings for the stall-row x402 service (one deployment, 33 paid routes)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field

log = logging.getLogger("stall-row.config")

BASE_MAINNET = "eip155:8453"
SOLANA_MAINNET = "solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp"

# His payout wallet on Base (EVM) — the same payTo Token Verdict,
# RouteVerdict and ListSmith use. Overridable via X402_PAY_TO.
OWNER_WALLET = "0xb33552AD6a8Db13Da464674C40b90A82f80C79D5"
PLACEHOLDER_WALLETS = {"0x0000000000000000000000000000000000000000"}

# His Solana wallet (Phantom; receiving only — the service never holds a
# Solana key and never signs; the facilitator settles SPL transfers to
# this address). This is the same Solana payTo Token Verdict's live rail
# advertises. Overridable via X402_SOLANA_PAY_TO.
SOLANA_OWNER_WALLET = "FeyyAfoCbn1psQ6x8gxN8YQbXZVpTSibZwP6mkXckXUJ"
# USDC mint on Solana mainnet (Circle SPL USDC, 6 decimals).
SOLANA_USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

# The only routes on the row that also accept Solana USDC: the two
# Fleet Check routes and the Counterparty Report. They gain
# a second accept, not a sibling route — the priced route count does
# not move. Per-route Solana pricing needs no separate table: the
# accepts builder prices every Solana accept from settings.prices[path]
# (derived from PRICE_UNITS below), so each route's Solana accept
# carries that route's own price — $0.10 for /v1/counterparty-report,
# (the deep tier was pruned 2026-12-11).
SOLANA_ACCEPT_PATHS = frozenset(
    {
        "/v1/fleet-check",
        "/v1/fleet-check/pack",
        "/v1/counterparty-report",
    }
)

# ultravioletadao public x402 facilitator (no keys). Verified via /supported:
# serves eip155:8453 (Base) with the exact scheme.
FACILITATOR_URL = "https://facilitator.ultravioletadao.xyz"

# PayAI public x402 facilitator (no keys for the exact scheme). Settling
# through it catalogs these routes in the PayAI index — each facilitator's
# catalog indexes only its own settlements.
PAYAI_FACILITATOR_URL = "https://facilitator.payai.network"

# Public Base JSON-RPC (base.org). Overridable for a keyed/private RPC.
BASE_RPC_URL = "https://mainnet.base.org"

# Blockscout's Base instance. NOTE: from some networks (incl. the build
# sandbox) base.blockscout.com intermittently answers with a Cloudflare
# challenge page instead of JSON. Every Blockscout-backed field degrades
# to "unknown"/omitted when that happens — see app/blockscout.py.
BLOCKSCOUT_BASE_URL = "https://base.blockscout.com"

# Ethereum mainnet reads for the Counterparty Report's multichain
# extension (Next-20 #3): a public mainnet JSON-RPC (PublicNode —
# verified live 2026-12-05; eth.llamarpc.com answered a TLS error from
# this network) and Blockscout's Ethereum instance. The eth instance
# runs a newer Blockscout that REJECTS the page_size query parameter
# (HTTP 422), so its client is built with page_size_param=False — see
# app/blockscout.py. Both are free/no-key and env-overridable.
ETH_RPC_URL = "https://ethereum-rpc.publicnode.com"
ETH_BLOCKSCOUT_BASE_URL = "https://eth.blockscout.com"

# Solana mainnet data reads for the Counterparty Report's Solana
# extension (Next-20 #4): the public Solana JSON-RPC (free, no key;
# rate-limited, so the report samples rather than enumerates).
# Distinct from SOLANA_RPC_URL above, which only feeds blockhash
# hints on the payment rail; SOLANA_RPC_URL still wins when set.
SOLANA_DATA_RPC_URL = "https://api.mainnet-beta.solana.com"

CDP_DISCOVERY_RESOURCES_URL = (
    "https://api.cdp.coinbase.com/platform/v2/x402/discovery/resources"
)

# Route prices in USDC smallest units (6 decimals) — the single source of
# truth; discovery.py renders the "$x.xx" strings from these.
_PRICE_CATALOG: dict[str, int] = {
    "/v1/wallet-snapshot": 5_000,      # $0.005
    "/v1/allowance-audit": 5_000,      # $0.005
    "/v1/tx-decoder": 5_000,           # $0.005 — pricing test 2026-12-08: $0.005 floor (Round 3 item 10)
    "/v1/gas-oracle": 5_000,           # $0.005 — pricing test 2026-12-08: $0.005 floor (Round 3 item 10)
    "/v1/wallet-verdict": 20_000,      # $0.02
    "/v1/pre-trade-guard": 5_000,      # $0.005 — Pre-Trade Guard: screen a payTo before paying it
    "/v1/tube-search": 5_000,          # $0.005
    "/v1/page-to-markdown": 5_000,     # $0.005
    "/v1/video-details": 5_000,        # $0.005 — Video Details: one video's full record (buyer analysis 2026-11-05)
    "/v1/tube-search/batch": 30_000,   # $0.03 — up to 10 searches in one call (buyer analysis 2026-11-05)
    "/v1/page-to-markdown/batch": 30_000,  # $0.03 — up to 10 page conversions in one call (buyer analysis 2026-11-05)
    "/v1/video-transcript": 5_000,     # $0.005 — Video Transcript: one video's caption text + timed segments (Lane 3, 2026-11-07)
    "/v1/page-metadata": 5_000,        # $0.005 — Page Metadata: title/description/canonical/OpenGraph + heading outline (Lane 3, 2026-11-07)
    "/v1/feed-digest": 10_000,         # $0.01 — Feed Digest: RSS/Atom items normalized + a Markdown digest (Lane 3, 2026-11-07)
    "/v1/url-unshorten": 5_000,        # $0.005 — URL Unshorten: SSRF-checked redirect chain + final URL report (Lane 3, 2026-11-07)
    "/v1/repo-readme": 5_000,          # $0.005 — Repo README: one GitHub repo's README as Markdown (Lane 3, 2026-11-07)
    "/v1/repo-vitals": 5_000,          # $0.005
    "/v1/price-check": 30_000,        # $0.03
    "/v1/card-smith": 30_000,          # $0.03
    "/v1/job-scout": 30_000,           # $0.03
    "/v1/recheck": 5_000,              # $0.005
    "/v1/recheck/plus": 30_000,        # $0.03 — Recheck Plus: recheck + funding-source trace (Next-20 rebuild #10)
    "/v1/index/changes": 30_000,       # $0.03 — Verdict Index catalog changelog diff
    "/v1/index/history": 10_000,       # $0.01 — Verdict Index History API: time series across all retained snapshots (Next-20 #6)
    "/v1/orchestrate": 100_000,        # $0.10 — one combined fleet report (4 legs)
    "/v1/orchestrate/deep": 250_000,   # $0.25 — Orchestrate Deep: every stall's check + counterparty screen, one verdict (Next-20 rebuild #11)
    "/v1/counterparty-report": 100_000,   # $0.10 — one bundled report on one seller
    "/v1/counterparty-report/deep": 250_000,  # $0.25 — Counterparty Report, full tier (W2)
    "/v1/counterparty-report/refresh": 50_000,  # $0.05 — repeat-buyer re-run ≤7d after a report purchase (Next-20 rebuild #1)
    "/v1/counterparty-report/batch": 500_000,   # $0.50 — up to 10 wallet reports, $0.05/report volume price (Next-20 rebuild #2)
    "/v1/alert-pack": 100_000,         # $0.10 — 10 change alerts on one wallet/token via the index-subscription machinery (Next-20 rebuild #15)
    "/v1/watch-subscription": 300_000,  # $0.30 — 10 recurring checks of one contract/approval/verdict watch target at the $0.03 one-shot list price (Next-20 Round 2 item 16)
    "/v1/counterparty-watch": 30_000,     # $0.03 — stored-baseline delta watch (W2)
    "/v1/watch-pack": 100_000,         # $0.10 — Watch Pack: approval-watch + verdict-watch + counterparty-watch + recheck in one call (2026-12-25)
    "/v1/preflight": 5_000,            # $0.005 — Preflight: live quote + liveness + catalogue presence + delivery-proof summary + GO/CAUTION/AVOID before paying an endpoint (2026-12-25)
    "/v1/seller-check": 30_000,        # $0.03 — Seller Check: a seller's self-audit — sweep + price consistency + per-catalogue presence + delivery-check status (2026-12-25)
    "/v1/inspector-daily-pack": 990_000,  # $0.99 — Inspector Daily Pack: fleet-check + grade + verdict + snapshot + allowance + receipt-verify in one call (2026-12-25)
    "/v1/morning-digest": 250_000,     # $0.25 — Morning Digest: verdict + snapshot + allowance + grade-wallet for one wallet in one call (2026-12-25)
    "/v1/sanctions-check": 30_000,        # $0.03 — OFAC SDN exact-match screen (W2)
    "/v1/wallet-ping": 5_000,             # $0.005 — wallet existence/activity ping (W2; pricing test 2026-12-08: $0.005 floor, Round 3 item 10)
    "/v1/liquidity-check": 30_000,        # $0.03 — DEX depth + slippage estimate from DexScreener pairs (W2 D2)
    "/v1/pre-trade-pack": 100_000,        # $0.10 — token verdict + counterparty report + approval check (W2 D2)
    "/v1/due-diligence-pack": 100_000,    # $0.10 — five-check due diligence pack (W2 D2)
    "/v1/grade-my-stall": 5_000,       # $0.005 — one seller report card (probe tier)
    "/v1/receipt-verify": 2_000,       # $0.002 — one verified on-chain receipt (probe tier)
    "/v1/flagged-paytos": 5_000,       # $0.005 — the bad-payTo registry feed (probe tier)
    "/v1/agent-card-verify": 5_000,    # $0.005 — one ERC-8004 agent-card verification (probe tier)
    "/v1/recheck/pack": 100_000,      # $0.10 — 250 prepaid rechecks on one endpoint
    "/v1/toolkit/pack": 100_000,      # $0.10 — 125 prepaid toolkit checks (sign-read/score-book/guard + tube-search/page-to-markdown/video-details/video-transcript/feed-digest, any mix)
    "/v1/fleet-check": 30_000,         # $0.03 — one whole-fleet health sweep (unpaid probes)
    "/v1/fleet-check/pack": 100_000,   # $0.10 — 100 prepaid fleet sweeps of one fixed fleet definition
    "/v1/fleet-pass": 5_000_000,       # $5.00 — prepaid USD balance for all fleet routes
    "/v1/fleet-pass-20": 20_000_000,   # $20.00 — Fleet Pass v2: framework working pass, same ledger/TTL
    "/v1/entitlement-pass": 9_000_000,  # $9.00 — W3: signed Ed25519 entitlement, 30 days / 1,800 credits (services/entitlement.py)
    "/v1/entitlement-pack": 5_000_000,  # $5.00 — W3: signed Ed25519 entitlement, 1,000 credits / 90 days (services/entitlement.py)
    "/v1/sign-read": 10_000,           # $0.01 — Sign Reader: parse + SDK-compat verdict for one 402 challenge (price card 2026-10-30)
    "/v1/score-book": 10_000,          # $0.01 — Score Book: one resource/origin/payTo track record from our stores + the committed patrol snapshot
    "/v1/guard": 10_000,               # $0.01 — Guard: one composed pay/caution/avoid verdict for one endpoint
    "/v1/ledger-dataset": 30_000,      # $0.03 — Ledger Dataset (summary): per-origin rollup of the observation ledger
    "/v1/ledger-dataset/full": 100_000,   # $0.10 — Ledger Dataset (full): per-route records (dataset band, price card 2026-10-30)
    "/v1/physical": 30_000,            # $0.03 — Inspector Physical: sign + book + guard + recheck on one target, one call (singles sum $0.075)
    "/v1/payto-pin/verify": 10_000,    # $0.01 — PayTo Pin verify: live payTo set vs the pin's first-seen set (new-check-tool band)
    "/v1/company-lookup": 30_000,      # $0.03 — Company Lookup: SEC EDGAR + GLEIF + Wikidata + OpenAlex public identity read (2026-12-11)
    "/v1/lockfile-verdict": 30_000,    # $0.03 — OSV advisories + CISA KEV lockfile check (2026-12-16)
    "/v1/citation-check": 30_000,      # $0.03 — Crossref + Retraction Watch citation check (2026-12-16)
    "/v1/sec-filing-delta": 30_000,    # $0.03 — EDGAR filings since a date (deploy-all50, 2026-12-20)
    "/v1/weather-forecast": 30_000,    # $0.03 — NWS forecast + alerts (deploy-all50, 2026-12-20)
    "/v1/federal-awards": 30_000,      # $0.03 — USAspending awards by keyword (deploy-all50, 2026-12-20)
    "/v1/regulation-diff": 30_000,     # $0.03 — Federal Register documents since a date (deploy-all50, 2026-12-20)
    "/v1/trial-status-diff": 30_000,   # $0.03 — ClinicalTrials.gov status diff (deploy-all50, 2026-12-20)
    "/v1/court-docket-search": 30_000, # $0.03 — CourtListener RECAP search (deploy-all50, 2026-12-20)
    "/v1/macro-latest": 30_000,        # $0.03 — FRED latest observation (deploy-all50, 2026-12-20)
    "/v1/fda-recalls": 30_000,         # $0.03 — openFDA enforcement reports (deploy-all50, 2026-12-20)
    "/v1/pdf-to-markdown": 30_000,     # $0.03 — PDF text-layer to Markdown (deploy-all50, 2026-12-20)
    "/v1/deliverability-verdict": 30_000, # $0.03 — MX/SPF/DMARC/DKIM DNS verdict (deploy-all50, 2026-12-20)
    "/v1/tls-check": 30_000,           # $0.03 — live TLS certificate check (deploy-all50, 2026-12-20)
    "/v1/agent-lookup": 5_000,         # $0.005 — ERC-8004 identity-only registry read (deploy-all50, 2026-12-20)
}

# --- 2026-12-11 route prune --------------------------------------------------
# Owner order: get rid of routes we don't need (audit: 20 remove + 7
# hide on StallRow, 57 -> 30 for sale, plus company-lookup = 31).
# REMOVED routes leave sale and discovery; HIDDEN routes also leave
# sale and discovery but their handlers/services stay for internal
# legs and existing pack/pass/entitlement redemption. The catalog
# above keeps every historical price and the handlers stay in the
# tree behind main.py's prune gate, so reprieving ONE route is one
# line deleted from a set below (plus regenerating the data
# surfaces) — never a rebuild. PRICE_UNITS, discovery.ROUTES, the
# paywall, OpenAPI and the Fleet Pass price table all derive from
# these sets, and a pruned route fails closed (410, no debit).
REMOVED_ROUTES = frozenset({
    "/v1/agent-card-verify", "/v1/alert-pack",
    "/v1/counterparty-report/batch", "/v1/counterparty-report/deep",
    "/v1/counterparty-report/refresh", "/v1/grade-my-stall",
    "/v1/index/changes", "/v1/job-scout", "/v1/ledger-dataset",
    "/v1/orchestrate/deep",
    "/v1/page-to-markdown/batch", "/v1/physical", "/v1/pre-trade-guard",
    "/v1/recheck/plus", "/v1/repo-readme", "/v1/toolkit/pack",
    "/v1/tube-search/batch", "/v1/url-unshorten", "/v1/watch-subscription",
})
HIDDEN_ROUTES = frozenset({
    "/v1/sign-read", "/v1/score-book", "/v1/flagged-paytos",
    "/v1/feed-digest", "/v1/entitlement-pack", "/v1/entitlement-pass",
    "/v1/fleet-pass-20",
})
PRUNED_ROUTES = REMOVED_ROUTES | HIDDEN_ROUTES

# Single-route quarantine switch (deploy-all50 #42, 2026-12-20): a route
# named in the X402_QUARANTINE env var (comma-separated paths) joins the
# pruned set at boot — it leaves sale/discovery and its handler fails
# closed (410, no debit) without taking the stall down. Restore is
# removing the path from the env var and redeploying. Catalogue entries
# on third-party shelves lag until their next refresh; that lag is
# documented, not hidden.
import os as _os
QUARANTINED_ROUTES = frozenset(
    p.strip() for p in _os.environ.get("X402_QUARANTINE", "").split(",")
    if p.strip()
)
PRUNED_ROUTES = PRUNED_ROUTES | QUARANTINED_ROUTES

PRICE_UNITS: dict[str, int] = {
    path: units for path, units in _PRICE_CATALOG.items()
    if path not in PRUNED_ROUTES
}


# --- recheck store location --------------------------------------------------
#
# Where the watch/pack sqlite lives decides whether sold pack balances
# survive a redeploy. Resolution order:
#   1. STALLROW_RECHECK_DB set -> that exact path wins.
#   2. A volume mounted at /data (Railway Volume) -> /data/recheck.db.
#   3. Plain "recheck.db" on the service's own (ephemeral) disk.
# Durability is measured, never assumed from the path string: a path is
# persistent only when its nearest existing ancestor directory is a
# mount point. The probes are bound at module level so tests can fake
# a volume mount without one.

VOLUME_MOUNT_PATH = "/data"
STORE_DB_FILENAME = "recheck.db"

_isdir = os.path.isdir
_ismount = os.path.ismount
_writable = os.access


def _nearest_existing_dir(path: str) -> str:
    d = os.path.dirname(os.path.abspath(path))
    while d != "/" and not os.path.exists(d):
        d = os.path.dirname(d)
    return d


def _path_is_persistent(path: str) -> bool:
    """True when the directory that will hold `path` is a mount point
    (a volume). "/" itself is always a mount and proves nothing, so a
    path with no mounted ancestor above the root is ephemeral."""
    d = _nearest_existing_dir(path)
    return d != "/" and _ismount(d)


def resolve_recheck_db() -> tuple[str, bool]:
    """Resolve (db_path, persistent) for the recheck store."""
    explicit = os.environ.get("STALLROW_RECHECK_DB", "").strip()
    if explicit:
        return explicit, _path_is_persistent(explicit)
    if (
        _isdir(VOLUME_MOUNT_PATH)
        and _ismount(VOLUME_MOUNT_PATH)
        and _writable(VOLUME_MOUNT_PATH, os.W_OK)
    ):
        candidate = os.path.join(VOLUME_MOUNT_PATH, STORE_DB_FILENAME)
        log.info("recheck store: volume mount at %s detected", VOLUME_MOUNT_PATH)
        return candidate, True
    return STORE_DB_FILENAME, False


def units_to_price(units: int) -> str:
    """5000 -> '$0.005' (the string format the x402 SDK expects)."""
    dollars = units / 1_000_000
    s = f"{dollars:.6f}".rstrip("0").rstrip(".")
    return f"${s}"


@dataclass(frozen=True)
class Settings:
    pay_to: str
    network: str
    facilitator_url: str
    service_name: str
    port: int
    rpc_url: str
    blockscout_base_url: str
    fetch_timeout_s: float
    # Multichain Counterparty Report reads (Next-20 #3/#4). Defaults
    # are the module constants above; env-overridable like rpc_url.
    canonical_base_url: str = "https://stall-row.verdictrow.com"
    display_name: str = "StallRow"
    eth_rpc_url: str = ETH_RPC_URL
    eth_blockscout_base_url: str = ETH_BLOCKSCOUT_BASE_URL
    solana_data_rpc_url: str = SOLANA_DATA_RPC_URL
    github_token: str | None = None
    prices: dict[str, str] = field(default_factory=dict)  # path -> "$x.xx"
    # Coinbase CDP facilitator credentials (optional). Only used when
    # X402_FACILITATOR_URL points at CDP — see use_cdp below.
    cdp_api_key_id: str | None = None
    cdp_api_key_secret: str | None = None
    # Recheck watch state (sqlite): watch baselines AND sold watch-pack
    # balances in one file. Durability depends on where the file lives
    # — see resolve_recheck_db(): a path under a mounted volume (e.g.
    # a Railway Volume at /data) survives redeploys; the container's
    # own disk is wiped by them. `recheck_db_persistent` is the
    # MEASURED durability of the resolved path, reported in /health.
    recheck_db_path: str = "recheck.db"
    recheck_db_persistent: bool = False
    # Solana rail (second x402 payment network for the routes in
    # SOLANA_ACCEPT_PATHS; see app/solana_rail.py). Unlike
    # Token Verdict's fleet-wide rail this one is NOT env-gated off:
    # the Fleet Check dual-accept ships live, with the payTo / network
    # / mint still env-overridable exactly as on Token Verdict.
    solana_pay_to: str = SOLANA_OWNER_WALLET
    solana_network: str = SOLANA_MAINNET
    solana_usdc_mint: str = SOLANA_USDC_MINT
    solana_rpc_url: str | None = None  # optional: adds blockhash hints to 402s

    @property
    def use_cdp(self) -> bool:
        """True when settlements should run through the CDP facilitator
        with JWT auth — the path that feeds the CDP Bazaar catalog."""
        return (
            "api.cdp.coinbase.com" in self.facilitator_url
            and bool(self.cdp_api_key_id)
            and bool(self.cdp_api_key_secret)
        )

    @property
    def use_payai(self) -> bool:
        """True when settlements run through the PayAI facilitator — the
        path that feeds the PayAI index catalog. URL alone selects it."""
        return "facilitator.payai.network" in self.facilitator_url

    def price_for(self, path: str) -> str:
        return self.prices[path]


def load_settings() -> Settings:
    pay_to = os.environ.get("X402_PAY_TO", OWNER_WALLET).strip()
    if pay_to in PLACEHOLDER_WALLETS:
        raise RuntimeError("X402_PAY_TO is a placeholder address — set a real wallet.")
    if not (pay_to.startswith("0x") and len(pay_to) == 42):
        raise RuntimeError(f"X402_PAY_TO does not look like an EVM address: {pay_to!r}")

    prices = {}
    for path, units in PRICE_UNITS.items():
        env_key = "X402_PRICE_" + path.rsplit("/", 1)[-1].replace("-", "_").upper()
        raw = os.environ.get(env_key, "").strip()
        prices[path] = raw if raw else units_to_price(units)

    cdp = {
        k: (os.environ.get(k, "").strip() or None)
        for k in ("CDP_API_KEY_ID", "CDP_API_KEY_SECRET")
    }

    recheck_db = resolve_recheck_db()

    solana_pay_to = os.environ.get("X402_SOLANA_PAY_TO", SOLANA_OWNER_WALLET).strip()
    from x402.mechanisms.svm.utils import validate_svm_address

    if not validate_svm_address(solana_pay_to):
        raise RuntimeError(f"X402_SOLANA_PAY_TO is not a valid Solana address: {solana_pay_to!r}")

    return Settings(
        pay_to=pay_to,
        network=os.environ.get("X402_NETWORK", BASE_MAINNET).strip(),
        facilitator_url=os.environ.get("X402_FACILITATOR_URL", FACILITATOR_URL).strip(),
        service_name=os.environ.get("X402_SERVICE_NAME", "stall-row").strip(),
        canonical_base_url=os.environ.get("X402_CANONICAL_BASE_URL", "https://stall-row.verdictrow.com").strip().rstrip("/"),
        display_name=os.environ.get("X402_DISPLAY_NAME", "StallRow").strip(),
        port=int(os.environ.get("PORT", "3000")),
        rpc_url=os.environ.get("BASE_RPC_URL", BASE_RPC_URL).strip(),
        blockscout_base_url=os.environ.get(
            "BLOCKSCOUT_BASE_URL", BLOCKSCOUT_BASE_URL
        ).strip(),
        eth_rpc_url=os.environ.get("ETH_RPC_URL", ETH_RPC_URL).strip(),
        eth_blockscout_base_url=os.environ.get(
            "ETH_BLOCKSCOUT_BASE_URL", ETH_BLOCKSCOUT_BASE_URL
        ).strip(),
        solana_data_rpc_url=(
            os.environ.get("SOLANA_DATA_RPC_URL", "").strip()
            or os.environ.get("SOLANA_RPC_URL", "").strip()
            or SOLANA_DATA_RPC_URL
        ),
        fetch_timeout_s=float(os.environ.get("STALLROW_FETCH_TIMEOUT_S", "15")),
        github_token=(os.environ.get("GITHUB_TOKEN", "").strip() or None),
        recheck_db_path=recheck_db[0],
        recheck_db_persistent=recheck_db[1],
        solana_pay_to=solana_pay_to,
        solana_network=os.environ.get("X402_SOLANA_NETWORK", SOLANA_MAINNET).strip(),
        solana_usdc_mint=os.environ.get("X402_SOLANA_USDC_MINT", SOLANA_USDC_MINT).strip(),
        solana_rpc_url=os.environ.get("SOLANA_RPC_URL", "").strip() or None,
        prices=prices,
        **{k.lower(): v for k, v in cdp.items() if v is not None},
    )
