"""StallRow — one x402 service hosting a row of paid micro-services.

Owner's portfolio strategy (2026-10-21): many real stalls, expect one
or two to hit. One deployment, one facilitator configuration, every
route independently priced, listed, and settled.

Paid:   POST /v1/* routes (see app/discovery.py ROUTES)
Free:   GET  /, /health, /quote, /.well-known/x402, /skill.md, /llms.txt,
             /.well-known/agent-card.json
        GET  /v1/fleet-card (the whole fleet in one free call: every
             priced route with price + worked input example where
             carried — see services/fleetcard.py)
        POST /v1/recheck/pack-balance (pack id is the credential)
        POST /v1/toolkit/pack-balance (pack id is the credential)
        GET  /v1/recheck/feed (public JSONL feed of recent recheck
             responses — see services/recheck.py)
        POST /v1/nudge (signed fleet-health mail — see services/nudge.py)
        POST /v1/probe (one-link checker — see services/probe.py)
        POST /v1/claim/start, POST /v1/claim/verify (stall claim
             challenges — see services/claims.py)
        GET  /v1/claim/status (an origin's patrol history; only a
             claim session token issued for that origin unlocks it)
        POST /v1/hosted-inbox/<origin-key> (signed fleet-health
             knocks for a CLAIMED origin — see services/hosted_inbox.py)
        GET  /v1/claim/inbox, POST /v1/claim/inbox/config (the
             claimed origin's mailbox read + relay config, session-gated)
        POST /v1/internal/nudges (owner read, fleet-internal secret)
        POST /v1/internal/claims-history (claims history snapshot
             upload, fleet-internal secret)
        GET  /v1/recheck/history[/<record_id>] (recorded checks as
             feed-v2 envelopes — seq, record_id, hash chain)
        GET  /v1/resource/timeline?url= (unified per-resource
             timeline: Recheck events + RouteVerdict history +
             catalogue snapshot state — see services/timeline.py)
        GET  /v1/verdict-read?url= (public recorded verdict read:
             latest recorded check + terms + Score Book aggregates
             + last recorded CHANGED event + a verdict only where
             honestly derivable — recorded RouteVerdict or derived
             from recorded checks; NEVER probes or pays the target,
             found=false when unrecorded — see
             services/verdictread.py)
        GET  /widget/verdict.js, GET /widget/verdict.html?url=
             (the embeddable verdict widget: JS snippet with a
             data-target attribute, and its iframe page — same
             recorded read, Verdict Row Patrol branding)
        POST /v1/internal/recheck/baseline/{pin,unpin,import} and
             /v1/internal/recheck/webhooks[/deliveries] (watch
             mutations, fleet-internal secret — see services/recheck.py)
        POST /v1/recheck/webhooks{,/list,/delete,/deliveries}
             (SELF-SERVE change-webhook subscriptions: anyone can
             register a signed callback for Recheck CHANGED events,
             managed by the caller's own secret — see
             services/hooksubs.py)
        POST /v1/heartbeat/{register,status,run,pause,resume,cancel}
             (Heartbeat Watch, Next-20 #9: liveness-only standing
             watch over a resource SET, unpaid knocks at $0.001 per
             knock from a pack/pass, transition-only alerts — see
             services/heartbeat.py)
        POST /v1/defect-watch/{register,status,run,pause,resume,
             cancel} (Watch by Defect Class, Next-20 #10: subscribe
             to a defect class market-wide, $0.005 per confirmed
             event from a pack/pass — see services/defectwatch.py)
        POST /v1/portfolio-watch/{register,status,run,pause,
             resume,cancel} (Portfolio Watch, Next-20 #11: one
             registration per operator family, expanded from the
             Index at registration and on every evaluation — see
             services/portfoliowatch.py)
        POST /v1/stall-watch/{register,evaluate,pause,resume,
             cancel}, GET /v1/stall-watch/status (Stall Watch,
             Next-20 #12: claim-verified owner watch composing
             claim + $0.10 pack + Standing Watch + signed recovery
             receipts — see services/stallwatch.py)
        POST /v1/watch/digest/flush, /v1/watch/digest/pending
             (Alert Digest Mode, Next-20 #20: registrations with
             delivery_mode=digest accumulate events and receive ONE
             batched delivery per hourly/daily interval — see
             services/digest.py)
        GET  /v1/recheck/fingerprint-spec (the fingerprint spec +
             test vectors, exactly as implemented — see
             services/fingerprint_spec.py)
        GET  /v1/recheck/corrections (the append-only corrections
             log; POST /v1/internal/recheck/corrections is the
             fleet-internal-secret-gated write)
        POST /v1/payto-pin{,/read,/delete,/alert-subscribe}
             (FREE PayTo pin management: the holder secret is the
             credential — see services/paytopin.py; the priced
             leg is POST /v1/payto-pin/verify at $0.01)
        GET  /v1/sandbox/x402 (TEST FIXTURE: a mutable x402
             challenge for ingestion rehearsal — not a priced
             route, never listed; mutate it via the gated
             POST /v1/internal/sandbox/mutate — see
             services/sandbox.py)
        POST /mcp (Hosted MCP, streamable HTTP — the fleet's
             cheap tools for runtimes that cannot spawn the stdio
             MCP packages; free transport, never a priced resource:
             tools/call proxies to the target stall forwarding the
             caller's own payment/pack/pass credentials, and an
             unpaid call returns the route's 402 challenge as a
             structured tool error — see services/hosted_mcp.py)

Recheck packs: POST /v1/recheck presenting a pack id (body field
`pack_id` or X-Recheck-Pack header) spends a prepaid credit instead
of paying per call, so the middleware below lets such requests
through to the handler, which validates the pack against the store
before any check runs — an invalid pack delivers nothing.

Toolkit packs: POST /v1/sign-read, /v1/score-book, /v1/guard,
/v1/tube-search, /v1/page-to-markdown, /v1/video-details,
/v1/video-transcript or /v1/feed-digest
presenting a toolkit pack id (body field `pack_id` or X-Toolkit-Pack
header) spends one prepaid credit from a pack bought at
POST /v1/toolkit/pack — the pack binds to the toolkit route family,
not to one target URL, because the tools take a different target
per call. Same middleware bypass, same handler-side validation.
(The utility routes joined the family 2026-11-05 — see
services/recheck.py. The $0.03 batch routes are NOT family and
refuse pack ids cleanly, like the Inspector Physical.)

Inspector Physical: POST /v1/physical ($0.03) composes Sign
Reader + Score Book + Guard + Recheck on one target in one call
(see services/physical.py). It is a separate bundle — toolkit and
recheck pack credits do NOT fund it; a presented pack id is
refused cleanly by the handler (the middleware lets such requests
through for exactly that refusal). Fleet Pass debits apply.

Survey Batch Recheck: POST /v1/recheck/batch (Fleet-Pass-funded
only, NOT a priced x402 route — see services/recheck_batch.py)

Failure honesty: when an upstream cannot supply the data, handlers
raise UpstreamError / return 502 — and the x402 middleware does NOT
settle payment on >= 400 responses, so nobody pays for undelivered data.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any
from urllib.parse import urlsplit

# Scrub bracketed-IPv6 no_proxy entries before any x402 SDK client is
# constructed (see list-smith/app/main.py — the SDK's httpx client dies
# on "[::1]" entries and turns every unpaid call into a 500).
for _var in ("no_proxy", "NO_PROXY"):
    _val = os.environ.get(_var)
    if _val:
        _kept = [e for e in _val.split(",") if "[" not in e and "]" not in e]
        os.environ[_var] = ",".join(_kept)

import httpx
import asyncio
import base64
import hashlib
import hmac
import json

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from app.public_surfaces import etag_json, install_public_surfaces
from pydantic import BaseModel, Field
from x402.http import FacilitatorConfig, HTTPFacilitatorClient, PaymentOption, RouteConfig
from x402.http.middleware import fastapi_payment_middleware
from x402.mechanisms.evm.exact.server import ExactEvmScheme
from x402.mechanisms.evm.upto.server import UptoEvmScheme
from x402.mechanisms.svm.exact.server import ExactSvmScheme as ExactSvmServerScheme
from x402.server import x402ResourceServer

from .blockscout import Blockscout
from .config import PRICE_UNITS, PRUNED_ROUTES, SOLANA_ACCEPT_PATHS, load_settings
from .solana_rail import SvmReplayGuard, is_valid_solana_address, make_after_settle_hook, make_before_verify_hook
from .discovery import OWNERSHIP_PROOFS, ROUTES, agent_card, fleet_pass_extension, llms_txt, mini_bundle_extension, mini_bundles_landing, route_extension, skill_md, x402_manifest
from . import a2a as a2a_svc
from .evidence_bundle import attach_evidence_bundle
from . import samples as samples_svc
from .openapi_examples import add_payment_info, add_worked_examples
from .rpc import Rpc, UpstreamError, is_address, is_tx_hash
from .services import agentcard as agentcard_svc
from .services import claims as claims_svc
from .services import hosted_inbox as hosted_svc
from .services import hosted_mcp as hosted_mcp_svc
from .services import counterparty as counterparty_svc
from .services import counterparty_deep as counterparty_deep_svc
from .services import counterparty_solana as counterparty_solana_svc
from .services import comeback as comeback_svc
from .services import company_lookup as company_lookup_svc
from .services import lockfile_verdict as lockfile_svc
from .services import citation_check as citation_svc
from .services import publicdata as publicdata_svc
from .services import checks2 as checks2_svc
from .services import counterparty_watch as counterparty_watch_svc
from .services import liquidity as liquidity_svc
from .services import packs as packs_svc
from .services import response_upgrades as response_upgrades_svc
from .services import verdict as verdict_svc
from .services import deliveryledger as deliveryledger_svc
from .services import fetch as fetch_svc
from .services import fleetcheck as fleetcheck_svc
from .services import gradestall as gradestall_svc
from .services import receipts as receipts_svc
from .services import registry as registry_svc
from .services import watchlist as watchlist_svc
from .services import entitlement as entitlement_svc
from .services import fleetpass as fleetpass_svc
from .services import upto as upto_svc
from .services import eventfeed as eventfeed_svc
from .services import indexfeed as indexfeed_svc
from .services import indexsub as indexsub_svc
from .services import nudge as nudge_svc
from .services import paymentrail as paymentrail_svc
from .services import orchestrate as orchestrate_svc
from .services import orchestrate_deep as orchestrate_deep_svc
from .services import recheck_plus as recheck_plus_svc
from .services import report_purchases as report_purchases_svc
from .services import alertpacks as alertpacks_svc
from .services import watchpack as watchpack_svc
from .services import inspectorpacks as inspectorpacks_svc
from .services import preflight as preflight_svc
from .services import sellercheck as sellercheck_svc
from .services import watchsubs as watchsubs_svc
from .services import paytopin as paytopin_svc
from .services import pretrade as pretrade_svc
from .services import probe as probe_svc
from .services import reads as reads_svc
from .services import fingerprint_spec as fingerprint_spec_svc
from .services import bundles as bundles_svc
from .services import loop_offer as loop_offer_svc
from .services import recheck as recheck_svc
from .services import recheck_batch as recheck_batch_svc
from .services import signread as signread_svc
from .services import scorebook as scorebook_svc
from .services import guard as guard_svc
from .services import physical as physical_svc
from .services import ledger as ledger_svc
from .services import rotalerts as rotalerts_svc
from .services import sandbox as sandbox_svc
from .services import timeline as timeline_svc
from .services import watch as watch_svc
from .services import heartbeat as heartbeat_svc
from .services import defectwatch as defectwatch_svc
from .services import portfoliowatch as portfoliowatch_svc
from .services import stallwatch as stallwatch_svc
from .services import digest as digest_svc
from .services import watchfund as watchfund_svc
from .services import hooksubs as hooksubs_svc
from .services import scout as scout_svc
from .services import seller as seller_svc
from .services import verdict as verdict_svc
from .services import verdictread as verdictread_svc
from .services import fleetcard as fleetcard_svc

log = logging.getLogger("stall-row")
logging.basicConfig(level=logging.INFO)

settings = load_settings()  # raises if payout wallet is a placeholder

# --- x402 wiring (same three-way facilitator branch as the siblings) ---------
if settings.use_cdp:
    from .cdp_auth import cdp_facilitator_config

    assert settings.cdp_api_key_id and settings.cdp_api_key_secret
    facilitator = HTTPFacilitatorClient(
        cdp_facilitator_config(settings.cdp_api_key_id, settings.cdp_api_key_secret)
    )
    log.info("facilitator: CDP (Bazaar cataloging path)")
elif settings.use_payai:
    facilitator = HTTPFacilitatorClient(FacilitatorConfig(url=settings.facilitator_url))
    log.info("facilitator: PayAI (PayAI index cataloging path)")
else:
    facilitator = HTTPFacilitatorClient(FacilitatorConfig(url=settings.facilitator_url))
    log.info("facilitator: %s (%s)", settings.facilitator_url, settings.network)

resource_server = x402ResourceServer(facilitator)
resource_server.register(settings.network, ExactEvmScheme())

# --- upto scheme (W3 Build 2, services/upto.py) ------------------------------
# Feature-flagged, DEFAULT OFF: STALLROW_UPTO_ENABLED=1 registers the
# SDK's UptoEvmScheme and adds an upto accept (cap = listed price)
# beside `exact` on the variable-cost routes. The SDK can express
# upto, but challenge generation requires the facilitator's
# /supported to advertise upto for the network WITH
# extra.facilitatorAddress — the default and PayAI facilitators do
# not (measured 2026-11-19), so enabling this against them would
# break those routes' challenges. See services/upto.py for the full
# gap note. With the flag off this block never runs and every
# challenge is byte-identical to before.
_UPTO_ENABLED = upto_svc.upto_enabled()
if _UPTO_ENABLED:
    resource_server.register(settings.network, UptoEvmScheme())
    log.info("upto scheme ENABLED for %s (cap = listed price)", sorted(upto_svc.UPTO_ROUTES))
else:
    log.info("upto scheme disabled (STALLROW_UPTO_ENABLED != 1)")

# --- Solana rail (SOLANA_ACCEPT_PATHS routes only; mirrors Token Verdict) ----
# Same facilitator: the configured facilitator supports x402 v2 exact on
# solana:5eykt4UsFv8P8NJdTREpY1vzqKqZKvdp alongside eip155:8453, so the one
# facilitator client verifies and settles both networks. The SVM scheme is
# registered on the shared resource server (exactly as Token Verdict does),
# but only the routes in SOLANA_ACCEPT_PATHS carry a Solana
# PaymentOption below — every other route's challenge is unchanged. The
# local pre-verify + replay hooks are network-scoped inside
# app/solana_rail.py: Base payloads pass through untouched, and a Solana
# payment is locally validated (mint / fee payer / destination ATA /
# amount / replay) BEFORE the facilitator verify, and only settles —
# releasing the sweep or the pack — through that same verify → settle
# flow. No Solana payment, no delivery: there is no challenge-only path.
resource_server.register(
    settings.solana_network,
    ExactSvmServerScheme(rpc_url=settings.solana_rpc_url),
)
_svm_replay_guard = SvmReplayGuard()
resource_server.on_before_verify(
    make_before_verify_hook(
        _svm_replay_guard,
        solana_network=settings.solana_network,
        usdc_mint=settings.solana_usdc_mint,
    )
)
resource_server.on_after_settle(
    make_after_settle_hook(_svm_replay_guard, solana_network=settings.solana_network)
)
log.info(
    "solana rail enabled for %s: %s payTo %s",
    sorted(SOLANA_ACCEPT_PATHS),
    settings.solana_network,
    settings.solana_pay_to,
)


def _accepts_for(path: str) -> list[PaymentOption]:
    """Payment rails for one route: Base always (the original accept,
    built exactly as before); Solana too for the SOLANA_ACCEPT_PATHS
    routes — same per-route USD price (settings.prices[path]), paid in
    Solana USDC to the Phantom payTo."""
    options = [
        PaymentOption(
            scheme="exact",
            pay_to=settings.pay_to,
            price=settings.prices[path],
            network=settings.network,
        )
    ]
    if path in SOLANA_ACCEPT_PATHS:
        options.append(
            PaymentOption(
                scheme="exact",
                pay_to=settings.solana_pay_to,
                price=settings.prices[path],
                network=settings.solana_network,
            )
        )
    if _UPTO_ENABLED and path in upto_svc.UPTO_ROUTES:
        options.append(
            upto_svc.upto_payment_option(
                pay_to=settings.pay_to,
                price=settings.prices[path],
                network=settings.network,
            )
        )
    return options


# Next-20 item 13: every per-call route's 402 challenge carries the
# Fleet Pass value line in a `fleet-pass` extension. Prepaid products
# are exempt (mirrors _PASS_EXEMPT below — a pass cannot buy a pass,
# a pack, or an alert pack), so their challenges carry no line.
_CHALLENGE_PASS_EXEMPT = {
    "/v1/recheck/pack",
    "/v1/toolkit/pack",
    "/v1/fleet-check/pack",
    "/v1/fleet-pass",
    "/v1/fleet-pass-20",
    "/v1/entitlement-pass",
    "/v1/entitlement-pack",
    "/v1/alert-pack",
    "/v1/watch-subscription",
}


def _route_extensions(path: str) -> dict:
    extensions = {"bazaar": route_extension(path)}
    if path not in _CHALLENGE_PASS_EXEMPT:
        if path == "/v1/orchestrate/deep":
            # Item 7 (Round 3): the Round 2 pass-first Fleet Pass
            # pitch is REMOVED — every $5+ offer was pulled by the
            # owner 2026-12-08. Deep's challenge instead carries
            # the sub-$5 mini-bundle offer under its own key.
            extensions["mini-bundle"] = mini_bundle_extension(
                PRICE_UNITS[path],
                settings.prices[path],
            )
        else:
            extensions["fleet-pass"] = fleet_pass_extension(
                PRICE_UNITS[path],
                settings.prices[path],
                # 2026-12-14 header budget: only ledger-dataset/full
                # was still over 7,500 chars after the meta-schema
                # de-duplication, so only it gets the compact form.
                compact=path == "/v1/ledger-dataset/full",
            )
        if path in comeback_svc.COMEBACK_ROUTES:
            # Item 12 (Round 2) + item 8 (Round 3): the recheck
            # family also carries the comeback extension (the
            # standing quiet-buyer win-back signal) and a
            # second-purchase offer line — since Round 3 that
            # delivery carries a sub-$5 mini-bundle offer, not the
            # Fleet Pass offer. The personalised offer itself rides
            # the second purchase's own delivery (see
            # services/loop_offer.py), since an unpaid challenge
            # cannot know its payer.
            extensions["comeback"] = comeback_svc.extension()
            bundle = bundles_svc.bundle_for_route(path)
            extensions["fleet-pass"]["info"]["second_purchase_offer"] = (
                "Buying this route for the second time at this stall? "
                f"That delivery carries a mini-bundle offer: the "
                f"{bundle['name']} totals ${bundle['total_usd']:.3f} "
                "at listed prices, each leg bought separately "
                "through its own 402. All mini-bundles are at GET "
                "https://stall-row.verdictrow.com/fleet-pass."
            )
    return extensions


routes = {
    f"POST {path}": RouteConfig(
        resource=f"{settings.canonical_base_url}{path}",
        accepts=_accepts_for(path),
        description=r["description"],
        mime_type="application/json",
        service_name=settings.display_name,  # ≤32 chars, forwarded to Bazaar
        tags=r["tags"],
        extensions=_route_extensions(path),
    )
    for path, r in ROUTES.items()
}

# --- app ---------------------------------------------------------------------
# openapi_url=None: /openapi.json is served by the cached route below
# (Round 6 latency); app.openapi() itself is unchanged.
app = FastAPI(title="stall-row", version="1.0.0", openapi_url=None)
install_public_surfaces(app, settings)


def _openapi_with_ownership_proofs():
    """Default OpenAPI document plus the x402scan ownership-proof root
    keys (x-discovery / x-agentcash-provenance). x402scan reads these to
    verify control of the payTo address — see OWNERSHIP_PROOFS in
    discovery.py; removing them un-verifies the listing."""
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(title=app.title, version=app.version, routes=app.routes)
    # 2026-12-11 prune: pruned handlers stay in the tree (reprieve /
    # redemption) but never appear in OpenAPI/AgentCash discovery.
    for _pruned in PRUNED_ROUTES:
        schema.get("paths", {}).pop(_pruned, None)
    add_worked_examples(schema)
    # AgentCash canonical discovery (W8 spec 3b): paid operations carry
    # x-payment-info + a declared 402 response, derived from settings --
    # the same prices / network / payTo the route configs above charge.
    _protocols = [
        {"x402": {"scheme": "exact", "network": settings.network, "payTo": settings.pay_to}}
    ]
    add_payment_info(
        schema,
        {
            path: {
                "amount": settings.price_for(path).strip().lstrip("$"),
                "protocols": (
                    _protocols
                    + [
                        {
                            "x402": {
                                "scheme": "exact",
                                "network": settings.solana_network,
                                "payTo": settings.solana_pay_to,
                            }
                        }
                    ]
                    if path in SOLANA_ACCEPT_PATHS
                    else _protocols
                ),
            }
            for path in PRICE_UNITS
        },
        guidance=(
            f"{settings.service_name} sells pay-per-call x402 micro-services "
            f"over the x402 protocol (v2, exact scheme, USDC on "
            f"{settings.network}, payTo {settings.pay_to}). Paid operations "
            "are marked with x-payment-info; call one without payment to "
            "receive the HTTP 402 challenge, pay it with any x402 v2 "
            "client, and retry with the payment proof -- no account or "
            "API key. Prices in x-payment-info are decimal USD and match "
            "the live 402 challenge. Free discovery: GET /.well-known/x402, "
            "/quote and /health. Contact: patrol@verdictrow.com."
        ),
    )
    schema["x-discovery"] = {"ownershipProofs": OWNERSHIP_PROOFS}
    schema["x-agentcash-provenance"] = {"ownershipProofs": OWNERSHIP_PROOFS}
    app.openapi_schema = schema
    return schema


app.openapi = _openapi_with_ownership_proofs

# Build the payment middleware ONCE. Constructing it runs the SDK's
# initialize(), which synchronously fetches the facilitator's /supported
# document over the network — building it per request (as this module did
# originally) added a full external round-trip, on the event loop, to
# EVERY request including /health and the unpaid 402 challenges.
_payment_middleware = fastapi_payment_middleware(routes, resource_server)


# --- graceful-failure handlers (Next-20 #18) --------------------------------
# Caller faults answer in the fleet's {error, code} shape, naming the
# offending field — FastAPI's default {"detail": [...]} body does not.
# A missing field is named as required, a malformed body as JSON, any
# other violation with its field and expectation. 422 never settles.


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    parts: list[str] = []
    for err in exc.errors():
        names = [str(p) for p in err.get("loc", ()) if isinstance(p, str) and p not in ("body", "query", "path")]
        field = names[-1] if names else "request"
        if err.get("type") == "missing":
            parts.append(f"'{field}' is required")
        elif err.get("type") == "json_invalid":
            parts.append("request body is not valid JSON")
        else:
            parts.append(f"'{field}': {err.get('msg', 'invalid value')}")
    return JSONResponse(
        {"error": "; ".join(parts) or "invalid request", "code": "validation_error"},
        status_code=422,
    )


# Backstop: no bare 500 ever leaves this service. An unexpected failure
# is a fleet-shaped 502 (the _run contract, extended to every route) —
# it never settles, and a Fleet-Pass debit behind it has already been
# refunded by the middleware's exception path below.


@app.exception_handler(Exception)
async def _unhandled_error(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        {"error": "internal failure", "code": "internal_error"}, status_code=502
    )


PACK_HEADER = "x-recheck-pack"


async def _request_pack_id(request: Request) -> str:
    """The pack id a recheck call presents, if any: the X-Recheck-Pack
    header, or the body's pack_id field. Reading the body here is
    safe — Starlette's HTTP middleware replays it to the handler."""
    header = request.headers.get(PACK_HEADER)
    if header and header.strip():
        return header.strip()
    try:
        body = await request.body()
        if body:
            data = json.loads(body)
            if isinstance(data, dict):
                pack_id = data.get("pack_id")
                if isinstance(pack_id, str) and pack_id.strip():
                    return pack_id.strip()
    except Exception:  # noqa: BLE001 — an unreadable body is just "no pack"
        pass
    return ""


COMEBACK_HEADER = comeback_svc.CODE_HEADER


async def _request_comeback_code(request: Request) -> str:
    """The comeback code a recheck-family call presents, if any:
    the X-Comeback-Code header, or the body's comeback_code field —
    the same presentation shape as the pack ids."""
    header = request.headers.get(COMEBACK_HEADER)
    if header and header.strip():
        return header.strip()
    try:
        body = await request.body()
        if body:
            data = json.loads(body)
            if isinstance(data, dict):
                code = data.get("comeback_code")
                if isinstance(code, str) and code.strip():
                    return code.strip()
    except Exception:  # noqa: BLE001 — an unreadable body is just "no code"
        pass
    return ""


TOOLKIT_PACK_HEADER = "x-toolkit-pack"
TOOLKIT_PATHS = frozenset(recheck_svc.TOOLKIT_PACK_ROUTES)
# Batch routes (buyer analysis 2026-11-05): priced, Fleet-Pass
# eligible, but never pack-funded — see the middleware refusal below.
BATCH_PATHS = frozenset({"/v1/tube-search/batch", "/v1/page-to-markdown/batch", "/v1/counterparty-report/batch"})


async def _request_toolkit_pack_id(request: Request) -> str:
    """The toolkit pack id a toolkit call presents, if any: the
    X-Toolkit-Pack header, or the body's pack_id field — the same
    presentation shape as the recheck pack (see _request_pack_id)."""
    header = request.headers.get(TOOLKIT_PACK_HEADER)
    if header and header.strip():
        return header.strip()
    try:
        body = await request.body()
        if body:
            data = json.loads(body)
            if isinstance(data, dict):
                pack_id = data.get("pack_id")
                if isinstance(pack_id, str) and pack_id.strip():
                    return pack_id.strip()
    except Exception:  # noqa: BLE001 — an unreadable body is just "no pack"
        pass
    return ""


PASS_HEADER = fleetpass_svc.PASS_HEADER
_PASS_EXEMPT = {
    "/v1/recheck/pack",
    "/v1/toolkit/pack",
    "/v1/fleet-check/pack",
    "/v1/fleet-pass",
    "/v1/fleet-pass-20",
    # W3: a pass/entitlement cannot buy prepaid products either —
    # the entitlement buy routes are per-call-payment only (they are
    # also absent from the fleet price table, so this is belt and
    # braces, mirroring the pack buys above).
    "/v1/entitlement-pass",
    "/v1/entitlement-pack",
    # Alert packs are a prepaid product too (Next-20 rebuild #15):
    # a pass cannot buy one, exactly like the pack buys above.
    "/v1/alert-pack",
    # Watch subscriptions are prepaid too (Round 2 item 16): a
    # pass cannot buy one, exactly like the alert pack above.
    "/v1/watch-subscription",
}

ENTITLEMENT_HEADER = entitlement_svc.ENTITLEMENT_HEADER


# --- loop block delivery layer (Next-20 #1 + #5) ---------------------------
# Play 1's verdict_row_loop block used to be attached by hand in the
# Recheck handler only. It now attaches HERE — once, at the delivery
# layer every funding path passes through (this middleware owns the
# per-call payment dispatch, both pack bypasses and the Fleet Pass
# debit) — so EVERY successful paid delivery on every priced route
# carries it: per-call x402-paid, Recheck-pack-funded,
# toolkit-pack-funded and Fleet-Pass-funded alike. A returning payer
# (recorded by the store's payer memory, services/recheck.py) gets
# the personalised block; a first-time payer gets the static block.
#
# Guardrails: only POSTs to PRICE_UNITS routes with a 2xx JSON
# response are eligible; error responses (>= 400, plus 2xx bodies
# carrying a top-level "error" — the bundle routes report leg
# failures that way) and unpaid 402 challenges NEVER carry the
# block and are NEVER recorded. Bodies are never rewritten when
# they are large or streaming: anything over the cap below (the
# ~50 MB ledger-dataset/full delivery is the standing example)
# streams through byte-identical, though the settled delivery is
# still recorded for payer memory when priced*identity are known.
_LOOP_MAX_JSON_BYTES = 1_000_000


def _payer_wallet(request: Request) -> str | None:
    """The EVM payer wallet behind this request's verified payment
    (payload.authorization.from — the same dig _payment_key uses),
    lowercased, or None. Solana (SVM) payloads carry a partially
    signed transaction instead of an authorization, so no payer
    wallet is cleanly extractable from them: those deliveries fall
    back to the static block and are not recorded (Next-20 #5)."""

    def dig(obj, *names):
        for name in names:
            if obj is None:
                return None
            obj = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        return obj

    payload = getattr(request.state, "payment_payload", None)
    payer = dig(payload, "payload", "authorization", "from")
    if isinstance(payer, str) and payer.startswith("0x"):
        return payer.lower()
    return None


def _record_loop_delivery(request: Request, credential: tuple[str, str] | None):
    """Record one settled/funded delivery in the payer memory and
    return the personalised-history snapshot for a RETURNING payer
    (None for a first-timer, an anonymous delivery, or any store
    failure — the loop block must never break a paid delivery).

    Round 2 item 12 rides here, at the one layer every funding path
    passes through: the snapshot is marked `is_second_purchase` when
    this delivery is the payer's second-ever at this stall (the
    loop block then carries the personalised Fleet Pass offer), and
    for an EVM wallet whose PRE-delivery history meets the radar's
    quiet-buyer definition (>= 2 prior purchases, last one >= 14
    days ago — services/comeback.py) a comeback code is minted /
    re-surfaced into the snapshot so the return delivery itself
    carries it. A comeback-funded delivery records under its bound
    wallet at the comeback price, never under a pseudo-identity."""
    if credential is not None and credential[0] == "comeback":
        identity = credential[1]  # the bound wallet
        units = int(
            getattr(request.state, "comeback_amount_units", None)
            or PRICE_UNITS[request.url.path]
        )
    elif credential is not None:
        identity = f"{credential[0]}:{credential[1]}"
        units = PRICE_UNITS[request.url.path]
    else:
        identity = _payer_wallet(request)
        units = PRICE_UNITS[request.url.path]
    if identity is None:
        return None
    try:
        pre = (
            _recheck_store.payer_history(identity)
            if identity.startswith("0x")
            else None
        )
        snapshot = _recheck_store.record_payer_delivery(
            identity, request.url.path, units
        )
        if snapshot["prior_calls"] == 1:
            snapshot["is_second_purchase"] = True
        if snapshot["prior_calls"] == 0:
            snapshot["is_first_purchase"] = True
        # Round 3 items 8 + 19 + 14: ledger every in-band offer
        # this delivery will show, so offers-made is countable
        # against later purchases. nudge_shown is the item-19
        # attribution field: the trigger route of the first
        # purchase whose delivery carried the nudge.
        path = request.url.path
        if (
            snapshot["prior_calls"] == 0
            and path in loop_offer_svc.NUDGE_ROUTES
        ):
            snapshot["nudge_shown"] = path
            _recheck_store.record_offer_shown(
                identity, path, "first_purchase_nudge", f"nudge:{path}"
            )
        if snapshot["prior_calls"] == 1:
            bundle = bundles_svc.bundle_for_route(path)
            if bundle is not None:
                _recheck_store.record_offer_shown(
                    identity, path, "mini_bundle", bundle["id"]
                )
        if pre is not None and comeback_svc.eligible(pre, time.time()):
            snapshot["comeback_code"] = _recheck_store.mint_comeback_code(
                identity
            )
    except Exception:  # noqa: BLE001 — memory is additive, never fatal
        log.exception("payer history record failed")
        return None
    if snapshot["prior_calls"] >= 1:
        return snapshot
    # A first-timer normally gets the static block (None here), but
    # a first purchase on an item-19 trigger route returns its
    # snapshot so the delivery can carry the first-purchase nudge.
    if snapshot.get("nudge_shown"):
        return snapshot
    return None


def _rebuild_response(body: bytes, response, media_type: str | None):
    """A response carrying `body` with the original status and
    headers (minus the framing headers the new body recomputes)."""
    rebuilt = Response(
        content=body,
        status_code=response.status_code,
        media_type=media_type,
        background=response.background,
    )
    for key, value in response.headers.items():
        if key.lower() not in ("content-type", "content-length"):
            rebuilt.headers[key] = value
    return rebuilt


def _mirror_challenge_body(response):
    """Market402 compatibility (2026-11-04): mirror the x402 v2
    challenge into the 402 response BODY.

    The SDK answers unpaid calls with the challenge only in the
    PAYMENT-REQUIRED header and an empty ({}) body. Some machine
    buyers (Market402's self-test — fleet probe harness, Next-20
    #17, found 0/5 stalls passing 2026-11-04) parse the challenge
    from the body in the v1 style and report x402Version / accepts
    / payTo / amount / network all missing. The body set here is
    the header's own decoded challenge object, mirrored at response
    time so body and header can never drift; _rebuild_response
    copies the header itself through untouched. Purely additive:
    non-402 responses, 402s without the header, 402s carrying a
    real body, and any decode failure all pass through unchanged."""
    if response.status_code != 402:
        return response
    header = response.headers.get("payment-required")
    if not header:
        return response
    if getattr(response, "body", None) not in (b"", b"{}"):
        return response
    try:
        challenge = json.loads(base64.b64decode(header))
    except Exception:  # noqa: BLE001 — never break a challenge on decode
        return response
    if not isinstance(challenge, dict) or "accepts" not in challenge:
        return response
    return _rebuild_response(
        json.dumps(challenge).encode(), response, "application/json"
    )


async def _attach_loop_offer(
    request: Request, response, credential: tuple[str, str] | None = None
):
    """Attach the verdict_row_loop block to a successful paid
    delivery response and record the delivery for payer memory.
    `credential` names the funding credential when the delivery was
    pack/pass-funded (its id is the payer identity available for
    those paths); None means per-call, where the verified payment
    payload names the payer wallet."""
    if (
        request.method != "POST"
        or request.url.path not in PRICE_UNITS
        or not (200 <= response.status_code < 300)
    ):
        return response
    content_type = response.headers.get("content-type") or ""
    if "application/json" not in content_type:
        return response
    content_length = response.headers.get("content-length")
    if (
        content_length is not None
        and content_length.isdigit()
        and int(content_length) > _LOOP_MAX_JSON_BYTES
    ):
        # Large/streaming delivery: never buffered, never rewritten
        # — but the settled delivery still counts for payer memory.
        _record_loop_delivery(request, credential)
        return response
    chunks: list[bytes] = []
    total = 0
    body_iterator = getattr(response, "body_iterator", None)
    if body_iterator is None:
        # A plain starlette Response carries no body_iterator —
        # only StreamingResponse does. The x402 SDK returns exactly
        # a plain Response after a successful settle (it buffered
        # the handler's body itself to settle, then rebuilt the
        # response from those bytes), so a per-call delivery reaches
        # here in that shape, while pack/pass-funded deliveries
        # arrive as BaseHTTPMiddleware streaming responses. Present
        # the already-buffered body as a one-chunk iterator so the
        # size accounting below runs unchanged for both shapes.
        buffered = response.body or b""

        async def _one_chunk():
            if buffered:
                yield buffered

        body_iterator = _one_chunk()
    iterator = body_iterator.__aiter__()
    async for chunk in iterator:
        if isinstance(chunk, str):
            chunk = chunk.encode()
        chunks.append(chunk)
        total += len(chunk)
        if total > _LOOP_MAX_JSON_BYTES:
            # Overflow mid-stream: replay what was read and keep
            # streaming the rest, byte-identical and unrecorded
            # (the body was never seen whole, so its success shape
            # is unverified).
            async def _replay():
                for part in chunks:
                    yield part
                async for part in iterator:
                    yield part

            replayed = StreamingResponse(
                _replay(),
                status_code=response.status_code,
                media_type=content_type,
                background=response.background,
            )
            for key, value in response.headers.items():
                if key.lower() != "content-type":
                    replayed.headers[key] = value
            return replayed
    body = b"".join(chunks)
    try:
        data = json.loads(body)
    except Exception:  # noqa: BLE001 — not JSON after all: pass through
        return _rebuild_response(body, response, content_type)
    if not isinstance(data, dict) or "error" in data:
        # Not a delivery dict, or a 2xx error report: no block, no
        # payer-memory record.
        return _rebuild_response(body, response, content_type)
    payer = _record_loop_delivery(request, credential)
    loop_offer_svc.attach_loop_offer(data, payer=payer, route=request.url.path)
    # Response upgrades (W2): next_check + evidence on every paid
    # delivery, attached HERE — the central paid-delivery path every
    # funding route passes through — in the response BODY only,
    # never in the discovery output schemas (header budget; see
    # services/response_upgrades.py). The settlement tx is knowable
    # only here, from the settlement receipt header when present.
    _receipt = deliveryledger_svc.extract_receipt(response)
    response_upgrades_svc.attach_upgrades(
        data,
        request.url.path,
        getattr(request.state, "paid_input", None) or {},
        settlement_tx=(_receipt or {}).get("transaction"),
    )
    return _rebuild_response(
        json.dumps(data).encode(), response, "application/json"
    )


@app.middleware("http")
async def x402_middleware(request: Request, call_next):
    # 2026-12-11 prune gate, FIRST: a pruned route is not purchasable
    # by any funding path (per-call, Fleet Pass, entitlement,
    # comeback) and fails closed with 410 before any debit. The one
    # exception is existing toolkit-pack redemption on the hidden
    # toolkit handlers (sign-read / score-book / feed-digest): a call
    # presenting a pack id falls through to the toolkit branch below,
    # whose handler validates the pack before any work runs. Path is
    # matched on its /v1/... tail (PC root-path prefix), exact only,
    # so free redemption subpaths (pack-balance, alert-pack/run, ...)
    # stay reachable.
    _p = request.url.path
    _i = _p.find("/v1/")
    _rel = _p[_i:] if _i >= 0 else _p
    if _rel in PRUNED_ROUTES and not (
        request.method == "POST"
        and _rel in TOOLKIT_PATHS
        and await _request_toolkit_pack_id(request)
    ):
        return JSONResponse(
            {"error": "route retired 2026-12-11 and no longer for sale",
             "code": "route_retired"},
            status_code=410,
        )
    # Capture the parsed request body of a priced call for the
    # evidence block's input_hash (attached centrally in
    # _attach_loop_offer). Starlette caches the body, so downstream
    # handlers still read it normally.
    if request.method == "POST" and request.url.path in PRICE_UNITS:
        try:
            _paid_body = await request.body()
            request.state.paid_input = (
                json.loads(_paid_body) if _paid_body else {}
            )
        except Exception:  # noqa: BLE001 — evidence is additive only
            request.state.paid_input = {}
    # x402dash parity (2027-01-01): priced routes are POST-only, so a
    # GET or HEAD from a catalogue checking terms by those methods got
    # a bare 405 with no PAYMENT-REQUIRED header and the listing was
    # rejected. Replay the request through the payment middleware as
    # an unpaid POST — the same code path that mints the challenge for
    # POST — and answer with that challenge (headers only, with the
    # GET body's content-length, for HEAD). Funding headers are
    # stripped from the replay and only a 402 is ever returned from
    # it, so the shim can never reach a handler or deliver for free;
    # anything else falls through to the normal handling below.
    if request.method in ("GET", "HEAD") and request.url.path in PRICE_UNITS:
        _scope = request.scope
        _saved_method = _scope["method"]
        _saved_headers = _scope.get("headers", [])
        _scope["method"] = "POST"
        _scope["headers"] = [
            (k, v)
            for (k, v) in _saved_headers
            if not any(
                tok in k.lower()
                for tok in (b"payment", b"pack", b"pass", b"entitlement", b"comeback")
            )
        ]
        try:
            _challenge = await _payment_middleware(request, call_next)
        finally:
            _scope["method"] = _saved_method
            _scope["headers"] = _saved_headers
        if _challenge.status_code == 402:
            _challenge = _mirror_challenge_body(_challenge)
            _body = getattr(_challenge, "body", None)
            if _body is None:
                _body = b"".join(
                    [_c async for _c in _challenge.body_iterator]
                )
            _media = _challenge.headers.get("content-type")
            if request.method == "HEAD":
                _head = _rebuild_response(b"", _challenge, _media)
                _head.headers["content-length"] = str(len(_body))
                return _head
            return _rebuild_response(_body, _challenge, _media)
    # A recheck call presenting a pack id is paid from the pack, not
    # per call: skip the paywall and let the handler validate the
    # pack against the store (unknown/wrong/expired/exhausted packs
    # are refused there and deliver nothing).
    if request.method == "POST" and request.url.path == "/v1/recheck":
        pack_id = await _request_pack_id(request)
        if pack_id:
            response = await call_next(request)
            response = await _attach_loop_offer(
                request, response, credential=("recheck-pack", pack_id)
            )
            await _record_delivery_or_raise(
                request, response, credential=("recheck-pack", pack_id)
            )
            return response
    # A recheck-family call presenting a comeback code is charged
    # at the comeback price (half list) from the comeback credit
    # (Next-20 Round 2 item 12, services/comeback.py): spend the
    # code BEFORE the handler runs (reserve-then-run; the redemption
    # row is the delivery ledger's funding ref) and restore it when
    # the response is a failure — never a charge for our failure,
    # and a presented-but-invalid code is a plain refusal, NEVER a
    # silent fallback to a per-call charge. The recheck pack bypass
    # above runs first: a call presenting both spends the pack.
    if (
        request.method == "POST"
        and request.url.path in comeback_svc.COMEBACK_ROUTES
    ):
        comeback_code = await _request_comeback_code(request)
        if comeback_code:
            try:
                redemption = _recheck_store.spend_comeback_code(
                    comeback_code, request.url.path
                )
            except recheck_svc.PackError as e:
                return JSONResponse(
                    {"error": e.message, "code": e.code},
                    status_code=e.http_status,
                )
            request.state.comeback_amount_units = redemption["comeback_units"]
            try:
                response = await call_next(request)
            except Exception:
                _recheck_store.refund_comeback_redemption(
                    redemption["redemption_id"]
                )
                raise
            if response.status_code >= 400:
                _recheck_store.refund_comeback_redemption(
                    redemption["redemption_id"]
                )
                return response
            try:
                response = await _attach_loop_offer(
                    request,
                    response,
                    credential=("comeback", redemption["wallet"]),
                )
                await _record_delivery_or_raise(
                    request,
                    response,
                    credential=("comeback", redemption["wallet"]),
                    debit_id=redemption["redemption_id"],
                )
            except Exception:
                _recheck_store.refund_comeback_redemption(
                    redemption["redemption_id"]
                )
                raise
            return response
    # Same bypass for the toolkit routes presenting a toolkit pack
    # id: paid from the pack, validated by the handler against the
    # store before any work runs — an invalid pack delivers nothing
    # and never falls back to a per-call (or Fleet Pass) charge.
    if request.method == "POST" and request.url.path in TOOLKIT_PATHS:
        toolkit_pack_id = await _request_toolkit_pack_id(request)
        if toolkit_pack_id:
            response = await call_next(request)
            response = await _attach_loop_offer(
                request, response, credential=("toolkit-pack", toolkit_pack_id)
            )
            await _record_delivery_or_raise(
                request, response, credential=("toolkit-pack", toolkit_pack_id)
            )
            return response
    # The Inspector Physical is a separate bundle, NOT one of the
    # toolkit three: pack credits never fund it. A call presenting a
    # pack id skips the paywall only so the handler can refuse it
    # cleanly (422, nothing delivered, nothing charged) instead of
    # the caller paying per call AND presenting a pack.
    if request.method == "POST" and request.url.path == "/v1/physical":
        if await _request_toolkit_pack_id(request):
            return await call_next(request)
    # Same clean-refusal bypass for the batch routes (buyer analysis
    # 2026-11-05): pack credits never fund a batch — one $0.0008 credit
    # must not buy a ten-item $0.03 bundle — so a call presenting a
    # pack id skips the paywall only so the handler can refuse it
    # cleanly (422, nothing delivered, nothing charged).
    if request.method == "POST" and request.url.path in BATCH_PATHS:
        if await _request_toolkit_pack_id(request):
            return await call_next(request)
    # A call presenting an entitlement token is paid from the
    # entitlement (W3 Build 1, services/entitlement.py): verify the
    # Ed25519 signature + expiry here, spend ONE credit atomically
    # in the ledger BEFORE the handler runs, and refund the credit
    # when the response is a failure — reserve-then-run, fail
    # closed, and NEVER a silent fallback to a per-call (or pass)
    # charge: a presented-but-invalid token is a refusal, full stop.
    # Precedence: pack bypasses above run first (a pack id presented
    # alongside a token spends the pack); a token presented
    # alongside a Fleet Pass spends the token.
    entitlement_token = (request.headers.get(ENTITLEMENT_HEADER) or "").strip()
    if (
        entitlement_token
        and request.method == "POST"
        and request.url.path in PRICE_UNITS
        and request.url.path not in _PASS_EXEMPT
    ):
        try:
            public_key = entitlement_svc.load_public_key()
            claims = entitlement_svc.parse_and_verify(entitlement_token, public_key)
        except entitlement_svc.EntitlementError as e:
            return JSONResponse(
                {"error": e.message, "code": e.code}, status_code=e.http_status
            )
        try:
            spend = _recheck_store.spend_entitlement_credit(
                claims["jti"], request.url.path
            )
        except recheck_svc.PackError as e:
            return JSONResponse(
                {"error": e.message, "code": e.code}, status_code=e.http_status
            )
        try:
            response = await call_next(request)
        except Exception:
            _recheck_store.refund_entitlement_credit(spend["debit_id"])
            raise
        if response.status_code >= 400:
            _recheck_store.refund_entitlement_credit(spend["debit_id"])
            return response
        try:
            response = await _attach_loop_offer(
                request, response, credential=("entitlement", claims["jti"])
            )
            await _record_delivery_or_raise(
                request,
                response,
                credential=("entitlement", claims["jti"]),
                debit_id=spend["debit_id"],
            )
        except Exception:
            _recheck_store.refund_entitlement_credit(spend["debit_id"])
            raise
        return response
    # A call presenting a Fleet Pass id is paid from the pass: debit
    # this route's listed price from the ledger BEFORE the handler
    # runs, and refund the debit when the response is a failure —
    # reserve-then-run, never a charge for our failure, and never a
    # silent fallback to a per-call charge.
    pass_id = (request.headers.get(PASS_HEADER) or "").strip()
    if (
        pass_id
        and request.method == "POST"
        and request.url.path in PRICE_UNITS
        and request.url.path not in _PASS_EXEMPT
    ):
        price = fleetpass_svc.price_for("stall-row", request.url.path)
        if price is not None:
            try:
                debit = _recheck_store.debit_pass(
                    pass_id, "stall-row", request.url.path, price
                )
            except recheck_svc.PackError as e:
                return JSONResponse(
                    {"error": e.message, "code": e.code}, status_code=e.http_status
                )
            try:
                response = await call_next(request)
            except Exception:
                # A handler that raises must not keep the debit: refund
                # on the exception path too, then let the catch-all
                # handler shape the failure (Next-20 #18).
                _recheck_store.refund_debit(debit["debit_id"])
                raise
            if response.status_code >= 400:
                _recheck_store.refund_debit(debit["debit_id"])
                return response
            try:
                response = await _attach_loop_offer(
                    request, response, credential=("fleet-pass", pass_id)
                )
                await _record_delivery_or_raise(
                    request,
                    response,
                    credential=("fleet-pass", pass_id),
                    debit_id=debit["debit_id"],
                )
            except Exception:
                # A delivery whose ledger record cannot be written
                # must not keep the debit either: refund, then fail
                # loudly (fail-closed recording, 2026-11-07).
                _recheck_store.refund_debit(debit["debit_id"])
                raise
            return response
    response = await _payment_middleware(request, call_next)
    response = _mirror_challenge_body(response)
    response = await _attach_loop_offer(request, response)
    await _record_delivery_or_raise(request, response)
    return response


# Request-body cap (security audit 2026-10-25): every legitimate body in
# this API is a small JSON document; an uncapped body lets a caller
# stream unbounded bytes at the parser. Chunked bodies without a
# Content-Length are the residual gap (terminated at the edge).
_MAX_BODY_BYTES = 1024 * 1024


@app.middleware("http")
async def _body_cap(request: Request, call_next):
    length = request.headers.get("content-length")
    cap = 2_100_000 if request.url.path == "/v1/lockfile-verdict" else _MAX_BODY_BYTES
    if request.url.path == "/v1/pdf-to-markdown":
        cap = 7_000_000  # 5 MB PDF, base64-inflated
    if length is not None and length.isdigit() and int(length) > cap:
        return JSONResponse({"error": "request body too large"}, status_code=413)
    return await call_next(request)


# CORS for exactly two surfaces, both GitHub Pages: the public
# one-link checker page calls POST /v1/probe cross-origin, and the
# stall claim page calls /v1/claim/* cross-origin. The allowance is
# scoped to those routes + that origin only — the rest of the API
# carries no CORS headers at all. This middleware is registered
# last so it runs outermost for those paths, preflight included.
_PROBE_CORS_ORIGIN = "https://quincygb.github.io"
_CLAIM_CORS_PATHS = (
    "/v1/claim/start",
    "/v1/claim/verify",
    "/v1/claim/status",
    "/v1/claim/inbox",
    "/v1/claim/inbox/config",
)


@app.middleware("http")
async def _probe_cors(request: Request, call_next):
    is_probe = request.url.path in (
        "/v1/probe",
        "/v1/probe/batch",
        "/v1/receipt-verify/demo",
    )
    is_claim = request.url.path in _CLAIM_CORS_PATHS
    if not is_probe and not is_claim:
        return await call_next(request)
    origin = request.headers.get("origin")
    if request.method == "OPTIONS":
        if origin == _PROBE_CORS_ORIGIN:
            methods = "POST, OPTIONS" if is_probe else "GET, POST, OPTIONS"
            allow_headers = (
                "Content-Type"
                if is_probe
                else "Content-Type, X-Claim-Session, Authorization"
            )
            return JSONResponse(
                {},
                status_code=204,
                headers={
                    "Access-Control-Allow-Origin": _PROBE_CORS_ORIGIN,
                    "Access-Control-Allow-Methods": methods,
                    "Access-Control-Allow-Headers": allow_headers,
                    "Access-Control-Max-Age": "600",
                    "Vary": "Origin",
                },
            )
        return JSONResponse({}, status_code=204)
    response = await call_next(request)
    if origin == _PROBE_CORS_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = _PROBE_CORS_ORIGIN
        response.headers["Vary"] = "Origin"
    return response


def _scrub_upstreams(text: str) -> str:
    """Never echo a configured upstream URL in an error body: an RPC or
    indexer URL can carry an API key in its path, and transport errors
    embed the URL they failed on (security audit 2026-10-25)."""
    for url in (settings.rpc_url, settings.blockscout_base_url):
        if url:
            text = text.replace(url, "[upstream]")
    return text


def _payment_key(request: Request) -> str | None:
    """The replay identity of the verified payment behind this
    request, for idempotent pack minting.

    The middleware stashes the verified payment payload on
    request.state. For the EVM exact scheme that payload carries the
    EIP-3009 transfer authorization, whose nonce is single-use
    on-chain — the strongest identity available to the handler (the
    settlement tx hash only exists AFTER the handler returns, when
    the middleware settles). Fallbacks: a hash of the raw payment
    header (equally unique per signed authorization). None when no
    payment identity is reachable at all."""

    def dig(obj, *names):
        for name in names:
            if obj is None:
                return None
            obj = obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)
        return obj

    payload = getattr(request.state, "payment_payload", None)
    nonce = dig(payload, "payload", "authorization", "nonce")
    if isinstance(nonce, str) and nonce:
        return f"evm3009-nonce:{nonce}"
    payer = dig(payload, "payload", "authorization", "from")
    if isinstance(payer, str) and payer:
        signature = dig(payload, "payload", "signature")
        if isinstance(signature, str) and signature:
            return "evm3009-sig:" + hashlib.sha256(signature.encode()).hexdigest()
    # Solana (SVM) exact payloads carry a partially-signed transaction
    # instead of an EIP-3009 authorization; the client-presented
    # transaction bytes are the payment's identity for a re-presented
    # retry (the replay guard in app/solana_rail.py handles the
    # settled-transaction replay case by message hash).
    transaction = dig(payload, "payload", "transaction")
    if isinstance(transaction, str) and transaction:
        return "svm-tx:" + hashlib.sha256(transaction.encode()).hexdigest()
    for header in ("payment-signature", "x-payment"):
        raw = request.headers.get(header)
        if raw:
            return "payment-header:" + hashlib.sha256(raw.encode()).hexdigest()
    return None


def _payer_of(request: Request, body_value=None) -> str | None:
    """Item 5 rider: the payer identity a deep link pre-bound to
    this call — the `payer` body field when the surface has one,
    else the ?payer= query parameter. Recorded as payer_hint on the
    minted pack/pass or the registration so the loop memory can
    bind the credential to the wallet on its next delivery.
    Additive only: absence changes nothing."""
    hint = watchfund_svc.normalize_payer_hint(body_value)
    if hint is None:
        hint = watchfund_svc.normalize_payer_hint(request.query_params.get("payer"))
    return hint


def _clients() -> tuple[httpx.AsyncClient, Rpc, Blockscout]:
    client = httpx.AsyncClient(timeout=settings.fetch_timeout_s, follow_redirects=True)
    return client, Rpc(client, settings.rpc_url), Blockscout(client, settings.blockscout_base_url)


def _eth_clients() -> tuple[httpx.AsyncClient, Rpc, Blockscout]:
    """Ethereum mainnet clients for the Counterparty Report's
    multichain extension (Next-20 #3): public mainnet RPC +
    eth.blockscout.com. The eth Blockscout runs a newer version that
    rejects the page_size parameter, hence page_size_param=False."""
    client = httpx.AsyncClient(timeout=settings.fetch_timeout_s, follow_redirects=True)
    return client, Rpc(client, settings.eth_rpc_url), Blockscout(
        client, settings.eth_blockscout_base_url, page_size_param=False
    )


def _solana_rpc(client: httpx.AsyncClient) -> Rpc:
    """The Solana data RPC (Next-20 #4) over a caller-owned client —
    app/rpc.py's generic JSON-RPC caller serves Solana methods too."""
    return Rpc(client, settings.solana_data_rpc_url)


_shared_fetch_client: httpx.AsyncClient | None = None


def _fetch_client() -> httpx.AsyncClient:
    """Process-wide client for the page-to-markdown stall. _clients()
    builds a fresh AsyncClient per request, discarding the connection
    pool, so every page fetch paid a new DNS + TCP + TLS handshake to
    the target host. The shared client reuses connections across
    requests (and across one fetch's redirect/retry hops). Callers
    must NOT close it."""
    global _shared_fetch_client
    if _shared_fetch_client is None or _shared_fetch_client.is_closed:
        _shared_fetch_client = httpx.AsyncClient(
            timeout=settings.fetch_timeout_s, follow_redirects=True
        )
    return _shared_fetch_client


def _public_base(request: Request) -> str:
    base = str(request.base_url).rstrip("/")
    if base.startswith("http://"):
        base = "https://" + base[len("http://"):]
    return base


async def _run(coro_fn):
    """Run a paid handler body; upstream failures become a 502 JSON
    error (the middleware does not settle on >= 400)."""
    try:
        return await coro_fn()
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    except UpstreamError as e:
        return JSONResponse({"error": _scrub_upstreams(str(e))}, status_code=502)
    except Exception:  # noqa: BLE001 — never leak tracebacks
        log.exception("paid handler failed")
        return JSONResponse({"error": "internal failure"}, status_code=502)


async def _run_pack_funded(pack_id: str, coro_fn):
    """Run a toolkit handler body paid from a toolkit pack instead of
    per call. Reserve-then-run, mirroring recheck_with_pack: the
    credit is taken atomically BEFORE the call runs (refusals are
    exact — unknown 404 / expired 410 / exhausted 402 — and deliver
    nothing), and refunded whenever the handler answers >= 400,
    because a failed call is OUR side not delivering (a delivered
    report — including an unreachable-target report — keeps the
    credit). On success the pack's post-spend state rides along on
    the result, exactly as pack-funded rechecks report it."""
    try:
        reserved = _recheck_store.reserve_toolkit_credit(pack_id)
    except recheck_svc.PackError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code, "pack_id": pack_id},
            status_code=e.http_status,
        )
    result = await _run(coro_fn)
    if isinstance(result, JSONResponse):
        if result.status_code >= 400:
            _recheck_store.refund_toolkit_credit(pack_id)
        return result
    result["pack_id"] = pack_id
    result["pack_credits_remaining"] = reserved["credits_remaining"]
    result["pack_expires_at"] = reserved["expires_at"]
    return result


def _presented_toolkit_pack_id(req, request: Request) -> str:
    """The toolkit pack id a toolkit request presents: the body's
    pack_id field or the X-Toolkit-Pack header (body wins, mirroring
    the recheck handler's precedence)."""
    return (req.pack_id or request.headers.get(TOOLKIT_PACK_HEADER) or "").strip()


# --- request models ------------------------------------------------------------

class AddressRequest(BaseModel):
    address: str = Field(description="Base (EVM) address, 0x…")


class TxRequest(BaseModel):
    tx_hash: str = Field(description="Base transaction hash, 0x… (66 chars)")


class EmptyRequest(BaseModel):
    pass


class TubeSearchRequest(BaseModel):
    query: str = Field(description="YouTube search query")
    max_results: int = Field(default=5, ge=1, le=50)
    duration: str | None = Field(
        default=None,
        description=(
            "Optional duration filter: short (<4 min), medium "
            "(4-20 min), or long (>20 min). Live streams carry no "
            "duration and are excluded when a filter is set"
        ),
    )
    uploaded_within: str | None = Field(
        default=None,
        description=(
            "Optional recency filter: day, week, month, or year "
            "(from YouTube's published-age text)"
        ),
    )
    channel: str | None = Field(
        default=None,
        description="Optional channel-name filter (case-insensitive substring)",
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


class PageRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to fetch and convert")
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


class VideoDetailsRequest(BaseModel):
    video: str = Field(
        description="YouTube video id (11 chars) or a youtube.com / youtu.be URL"
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


class VideoTranscriptRequest(BaseModel):
    video: str = Field(
        description="YouTube video id (11 chars) or a youtube.com / youtu.be URL"
    )
    lang: str | None = Field(
        default=None,
        description=(
            "Optional caption language code (e.g. 'en', 'es'); defaults "
            "to a human-made track when one exists, else the first "
            "available track. A language the video does not carry is "
            "refused (422) with the available languages named"
        ),
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


class PageMetadataRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to read the metadata of")


class FeedDigestRequest(BaseModel):
    url: str = Field(description="Public http(s) URL of an RSS or Atom feed")
    max_items: int = Field(default=10, ge=1, le=25)
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


class UrlUnshortenRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to resolve through its redirect chain")


class TubeSearchBatchRequest(BaseModel):
    queries: list[str] = Field(
        description="Up to 10 YouTube search queries, run in one call"
    )
    max_results: int = Field(default=5, ge=1, le=20)
    duration: str | None = Field(
        default=None,
        description="Optional duration filter applied to every query (short / medium / long)",
    )
    uploaded_within: str | None = Field(
        default=None,
        description="Optional recency filter applied to every query (day / week / month / year)",
    )
    channel: str | None = Field(
        default=None,
        description="Optional channel-name filter applied to every query",
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "NOT accepted on this route: pack credits do not fund "
            "batch routes — presenting one is refused cleanly (422) "
            "with nothing charged. Pay per call or with a Fleet Pass."
        ),
    )


class PageBatchRequest(BaseModel):
    urls: list[str] = Field(
        description="Up to 10 public http(s) URLs to convert in one call"
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "NOT accepted on this route: pack credits do not fund "
            "batch routes — presenting one is refused cleanly (422) "
            "with nothing charged. Pay per call or with a Fleet Pass."
        ),
    )


class RepoRequest(BaseModel):
    repo: str = Field(description="'owner/name' or a github.com URL")


class PriceCheckRequest(BaseModel):
    keywords: str = Field(description="Keywords/category describing the listing to price")
    description: str | None = Field(default=None, description="Optional longer description (folded into the keyword match)")


class CardSmithRequest(BaseModel):
    mode: str = Field(description="'generate' or 'grade'")
    name: str | None = None
    description: str | None = None
    url: str | None = None
    version: str | None = None
    provider: str | None = None
    provider_url: str | None = None
    wallet: str | None = None
    skills: Any = None
    endpoints: Any = None
    card: dict | None = None


class JobScoutRequest(BaseModel):
    capabilities: list[str] | None = Field(default=None, description="Capability tags to filter by")
    limit: int | None = Field(default=None, ge=1, le=100)


class RecheckRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to watch: an x402 resource or a web page")
    watch_id: str | None = Field(
        default=None,
        description="Optional watch identifier; defaults to a hash of the URL",
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional recheck pack id (or send the X-Recheck-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )
    comeback_code: str | None = Field(
        default=None,
        description=(
            "Optional comeback code (or send the X-Comeback-Code "
            "header): a single-use code issued in-band to a returning "
            "repeat buyer (see the challenge's comeback extension); "
            "spends the comeback credit at half list instead of the "
            "per-call payment"
        ),
    )


class RecheckBatchRequest(BaseModel):
    urls: list[str] = Field(description="Resource URLs to check in one survey batch (max 100 unique)")
    fleet_pass_id: str | None = Field(
        default=None,
        description=(
            "Fleet Pass funding this batch (or send the X-Fleet-Pass "
            "header): the ONLY funding this route accepts"
        ),
    )


class IndexChangesRequest(BaseModel):
    resource_contains: str | None = Field(
        default=None, description="Only events whose resource URL contains this string"
    )
    pay_to: str | None = Field(
        default=None, description="Only events for resources paid to this address"
    )
    service_name: str | None = Field(
        default=None, description="Only events whose service name contains this string"
    )
    network: str | None = Field(
        default=None,
        description="Restrict the diff to one network (e.g. eip155:8453 or a Solana chain id)",
    )
    limit: int | None = Field(
        default=None, description="Max events to return (default 100, cap 500)"
    )


class PreTradeGuardRequest(BaseModel):
    pay_to: str = Field(description="The payTo address you are about to pay, 0x…")
    amount: int | str | None = Field(
        default=None,
        description="Optional amount you are about to pay, in the asset's smallest units (e.g. 20000 for $0.02 USDC)",
    )
    network: str | None = Field(
        default=None, description="Optional network id (default eip155:8453, Base)"
    )
    resource: str | None = Field(
        default=None,
        description="Optional resource URL of the listing you are about to pay",
    )


class OrchestrateRequest(BaseModel):
    address: str = Field(description="Token contract address for the Token Verdict leg")
    chain: str = Field(default="base", description="Chain for the Token Verdict leg")
    service_url: str = Field(
        description="The service endpoint URL: RouteVerdict checks it, LockSmith audits it"
    )
    listing_url: str = Field(description="The listing/manifest URL ListSmith grades")


class RecheckPackBuyRequest(BaseModel):
    url: str = Field(description="The ONE endpoint URL this pack's credits may check")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a ?payer= deep link (or this field); recorded as the pack's payer_hint")


class RecheckPackBalanceRequest(BaseModel):
    pack_id: str = Field(description="Pack id returned by POST /v1/recheck/pack")
    url: str | None = Field(
        default=None,
        description="Optional: when given, the pack must be bound to this endpoint",
    )


# --- paid routes ---------------------------------------------------------------


class CompanyLookupRequest(BaseModel):
    query: str = Field(description="Company name, ticker, SEC CIK, or LEI")
    country: str | None = Field(default=None, description="Optional 2-letter country code")


@app.post("/v1/company-lookup")
async def company_lookup(req: CompanyLookupRequest):
    """Company Lookup ($0.03): SEC EDGAR + GLEIF + Wikidata +
    OpenAlex public identity read (services/company_lookup.py).
    All sources failing is a 502 through _run, so the payment never
    settles; ambiguous/no-match are delivered plain answers."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await company_lookup_svc.company_lookup(
                client, req.query, req.country
            )

    return await _run(go)


class LockfileVerdictRequest(BaseModel):
    filename: str = Field(description="Lockfile name, e.g. requirements.txt or package-lock.json")
    content: str = Field(description="Lockfile text, at most 2 MB and 2,000 packages")


@app.post("/v1/lockfile-verdict")
async def lockfile_verdict(req: LockfileVerdictRequest):
    """Lockfile Verdict ($0.03): OSV + CISA KEV, fail-closed."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await lockfile_svc.lockfile_verdict(client, req.filename, req.content)
    return await _run(go)


class CitationClaim(BaseModel):
    doi: str | None = None
    title: str | None = None
    authors: list[str] | None = None

class CitationCheckRequest(BaseModel):
    claims: list[CitationClaim] = Field(description="1 to 100 DOI or title claims")

@app.post("/v1/citation-check")
async def citation_check(req: CitationCheckRequest):
    """Citation Check ($0.03): Crossref + Retraction Watch."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await citation_svc.citation_check(client, [c.model_dump() for c in req.claims])
    return await _run(go)


class SecDeltaRequest(BaseModel):
    ticker: str | None = None
    cik: int | None = None
    since: str = Field(description="Only filings filed on/after this date, YYYY-MM-DD")
    forms: list[str] | None = None


@app.post("/v1/sec-filing-delta")
async def sec_filing_delta(req: SecDeltaRequest):
    """SEC Filing Delta ($0.03): EDGAR filings since a date. Metadata only, not investment advice."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.sec_filing_delta(
                client, ticker=req.ticker, cik=req.cik, since=req.since,
                forms=req.forms)
    return await _run(go)


class WeatherRequest(BaseModel):
    lat: float
    lon: float


@app.post("/v1/weather-forecast")
async def weather_forecast(req: WeatherRequest):
    """US Weather Forecast ($0.03): NWS forecast periods + active alerts for a point."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.weather_forecast(client, lat=req.lat, lon=req.lon)
    return await _run(go)


class FederalAwardsRequest(BaseModel):
    keyword: str = Field(description="Recipient or award keyword to search USAspending")
    limit: int = 25


@app.post("/v1/federal-awards")
async def federal_awards(req: FederalAwardsRequest):
    """Federal Awards Lookup ($0.03): USAspending awards by keyword, largest first."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.federal_awards(client, keyword=req.keyword, limit=req.limit)
    return await _run(go)


class RegulationDiffRequest(BaseModel):
    term: str = Field(description="Search term for Federal Register documents")
    since: str = Field(description="Only documents published on/after this date, YYYY-MM-DD")


@app.post("/v1/regulation-diff")
async def regulation_diff(req: RegulationDiffRequest):
    """Regulation Change Diff ($0.03): Federal Register documents matching a term since a date."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.regulation_diff(client, term=req.term, since=req.since)
    return await _run(go)


class TrialDiffRequest(BaseModel):
    nct_id: str = Field(description="ClinicalTrials.gov identifier, e.g. NCT01234567")
    prior_status: str | None = None
    prior_phase: list[str] | None = None


@app.post("/v1/trial-status-diff")
async def trial_status_diff(req: TrialDiffRequest):
    """Clinical Trial Status Diff ($0.03): current status/phase vs a supplied prior snapshot. Research only."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.trial_diff(
                client, nct_id=req.nct_id, prior_status=req.prior_status,
                prior_phase=req.prior_phase)
    return await _run(go)


class CourtSearchRequest(BaseModel):
    query: str = Field(description="CourtListener RECAP search query")


@app.post("/v1/court-docket-search")
async def court_docket_search(req: CourtSearchRequest):
    """Court Docket Search ($0.03): CourtListener RECAP hits for a query. Partial coverage, not legal advice."""
    async def go():
        import os
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.court_search(
                client, query=req.query,
                token=os.environ.get("COURTLISTENER_TOKEN") or None)
    return await _run(go)


class MacroLatestRequest(BaseModel):
    series_id: str = Field(description="FRED series id, e.g. CPIAUCSL")


@app.post("/v1/macro-latest")
async def macro_latest(req: MacroLatestRequest):
    """Macro Latest Value ($0.03): latest observation for a FRED series. Latest vintage only."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.macro_latest(client, series_id=req.series_id)
    return await _run(go)


class FdaRecallsRequest(BaseModel):
    search: str = Field(description="Recalling firm name to search openFDA enforcement reports")
    limit: int = 25


@app.post("/v1/fda-recalls")
async def fda_recalls(req: FdaRecallsRequest):
    """FDA Recall Lookup ($0.03): openFDA enforcement reports for a firm. Research only."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await publicdata_svc.fda_recalls(client, search=req.search, limit=req.limit)
    return await _run(go)


class PdfMarkdownRequest(BaseModel):
    pdf_base64: str = Field(description="Base64-encoded PDF, at most 5 MB decoded. Text layer only, no OCR")


@app.post("/v1/pdf-to-markdown")
async def pdf_to_markdown(req: PdfMarkdownRequest):
    """PDF to Markdown ($0.03): text-layer extraction with per-page provenance. No OCR."""
    async def go():
        return checks2_svc.pdf_to_markdown(req.pdf_base64)
    return await _run(go)


class DeliverabilityRequest(BaseModel):
    domain: str
    dkim_selectors: list[str] | None = None


@app.post("/v1/deliverability-verdict")
async def deliverability_verdict(req: DeliverabilityRequest):
    """Email Deliverability Verdict ($0.03): MX/SPF/DMARC (+DKIM selectors) from public DNS. Mailboxes never probed."""
    async def go():
        client, _, _ = _clients()
        async with client:
            return await checks2_svc.deliverability_verdict(
                client, domain=req.domain, dkim_selectors=req.dkim_selectors)
    return await _run(go)


class TlsCheckRequest(BaseModel):
    host: str = Field(description="Bare hostname, e.g. example.com")


@app.post("/v1/tls-check")
async def tls_check(req: TlsCheckRequest):
    """Certificate / TLS Check ($0.03): one live handshake; returns only what the peer certificate states."""
    async def go():
        return await checks2_svc.tls_check(req.host)
    return await _run(go)


class AgentLookupRequest(BaseModel):
    agent_id: int = Field(description="ERC-8004 agent id on Base")


@app.post("/v1/agent-lookup")
async def agent_lookup(req: AgentLookupRequest):
    """ERC-8004 Agent Lookup ($0.005): identity-only registry read on Base. Reputation never asserted."""
    async def go():
        client, rpc, _ = _clients()
        async with client:
            return await checks2_svc.agent_lookup(rpc, agent_id=req.agent_id)
    return await _run(go)


@app.post("/v1/wallet-snapshot")
async def wallet_snapshot(req: AddressRequest):
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await reads_svc.wallet_snapshot(client, rpc, scout, req.address)

    return await _run(go)


@app.post("/v1/allowance-audit")
async def allowance_audit(req: AddressRequest):
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await reads_svc.allowance_audit(client, rpc, scout, req.address)

    return await _run(go)


@app.post("/v1/tx-decoder")
async def tx_decoder(req: TxRequest, request: Request):
    if not is_tx_hash(req.tx_hash):
        return JSONResponse({"error": "tx_hash must be a 0x transaction hash"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await reads_svc.tx_decoder(rpc, scout, req.tx_hash)

    result = await _run(go)
    # W3 Build 2: an upto-paid call settles its computed actual
    # (no-op for every other funding path — see services/upto.py).
    return upto_svc.apply_upto_settlement(
        request, "/v1/tx-decoder", result, PRICE_UNITS["/v1/tx-decoder"]
    )


@app.post("/v1/gas-oracle")
async def gas_oracle(_req: EmptyRequest | None = None):
    async def go():
        client, rpc, _ = _clients()
        async with client:
            return await reads_svc.gas_oracle(rpc)

    return await _run(go)


@app.post("/v1/wallet-verdict")
async def wallet_verdict(req: AddressRequest):
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await verdict_svc.wallet_verdict(client, rpc, scout, req.address)

    return await _run(go)


@app.post("/v1/tube-search")
async def tube_search(req: TubeSearchRequest, request: Request):
    if not req.query.strip():
        return JSONResponse({"error": "query must not be empty"}, status_code=422)

    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.tube_search(
                client,
                req.query.strip(),
                req.max_results,
                duration=req.duration,
                uploaded_within=req.uploaded_within,
                channel=(req.channel or "").strip() or None,
            )

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


@app.post("/v1/page-to-markdown")
async def page_to_markdown(req: PageRequest, request: Request):
    async def go():
        return await fetch_svc.page_to_markdown(_fetch_client(), req.url.strip())

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    result = await _run(go)
    # W3 Build 2: an upto-paid call settles its computed actual
    # (no-op for every other funding path — see services/upto.py).
    return upto_svc.apply_upto_settlement(
        request, "/v1/page-to-markdown", result, PRICE_UNITS["/v1/page-to-markdown"]
    )


@app.post("/v1/video-details")
async def video_details(req: VideoDetailsRequest, request: Request):
    """Video Details: one video's full record from its watch page —
    title, channel, duration, views, publish date, description,
    keywords, thumbnail, and caption-track availability. The natural
    second call after /v1/tube-search (buyer analysis 2026-11-05).
    An unavailable video is an upstream failure (502, no settlement),
    never a fabricated record."""

    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.video_details(client, req.video)

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


def _batch_pack_refusal(pack_id: str, route: str) -> JSONResponse:
    """Batch routes are not pack-funded (buyer analysis 2026-11-05):
    one $0.0008 credit must never buy a ten-item $0.03 batch. Refuse
    cleanly like /v1/physical does — 422, nothing delivered, nothing
    charged, never a silent per-call fallback charge."""
    return JSONResponse(
        {
            "error": (
                f"pack credits do not fund POST {route} — a batch is "
                "a bundle, not one of the pack's single calls; pay "
                "per call ($0.03) or with a Fleet Pass"
            ),
            "code": "pack_not_accepted",
            "pack_id": pack_id,
        },
        status_code=422,
    )


@app.post("/v1/video-transcript")
async def video_transcript(req: VideoTranscriptRequest, request: Request):
    """Video Transcript: one video's caption text with timed
    segments, from the caption track the video itself carries (Lane
    3, 2026-11-07). The third YouTube leg: search finds it, details
    describe it, this returns the words. No tracks / an empty track
    is an upstream failure (502, no settlement); a language the
    video does not carry is a caller fault (422)."""

    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.video_transcript(
                client,
                req.video,
                lang=(req.lang or "").strip() or None,
            )

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


@app.post("/v1/page-metadata")
async def page_metadata(req: PageMetadataRequest):
    """Page Metadata: a page's declared identity — title,
    description, canonical, OpenGraph / Twitter card fields,
    language, favicon, heading outline, word count — through the
    same hardened fetch pipeline as page-to-markdown (Lane 3,
    2026-11-07). The cheap head-read before the full conversion."""

    async def go():
        return await fetch_svc.page_metadata(_fetch_client(), req.url.strip())

    return await _run(go)


@app.post("/v1/feed-digest")
async def feed_digest(req: FeedDigestRequest, request: Request):
    """Feed Digest: one RSS/Atom feed's newest items in one
    normalized shape plus a ready-to-read Markdown digest (Lane 3,
    2026-11-07). A document with no parseable items is an upstream
    failure (502, no settlement)."""

    async def go():
        return await fetch_svc.feed_digest(
            _fetch_client(), req.url.strip(), req.max_items
        )

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


@app.post("/v1/url-unshorten")
async def url_unshorten(req: UrlUnshortenRequest):
    """URL Unshorten: the full redirect chain of a URL, walked
    server-side with every hop SSRF-checked before it is fetched
    (Lane 3, 2026-11-07). The trace is the delivery — a final 404
    still resolves; only an unreachable or unsafe chain fails."""

    async def go():
        return await fetch_svc.resolve_url(_fetch_client(), req.url.strip())

    return await _run(go)


@app.post("/v1/tube-search/batch")
async def tube_search_batch(req: TubeSearchBatchRequest, request: Request):
    """Tube Search Batch: up to 10 searches in one $0.03 call (buyer
    analysis 2026-11-05 — the largest stranger event on record was 20
    single searches in ~30 seconds). Per-query failures ride in their
    own entries; the batch fails only when every query fails."""
    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return _batch_pack_refusal(pack_id, "/v1/tube-search/batch")
    queries = [q.strip() for q in req.queries if q and q.strip()]
    if not queries:
        return JSONResponse(
            {"error": "queries must contain at least one non-empty query"},
            status_code=422,
        )
    if len(req.queries) > 10:
        return JSONResponse(
            {"error": "at most 10 queries per batch"}, status_code=422
        )

    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.tube_search_batch(
                client,
                queries,
                req.max_results,
                duration=req.duration,
                uploaded_within=req.uploaded_within,
                channel=(req.channel or "").strip() or None,
            )

    return await _run(go)


@app.post("/v1/page-to-markdown/batch")
async def page_to_markdown_batch(req: PageBatchRequest, request: Request):
    """Page to Markdown Batch: up to 10 page conversions in one
    $0.03 call — the page-side twin of /v1/tube-search/batch. Each
    URL runs the full single-route pipeline (reader-proxy fallback
    included); per-URL failures ride in their own entries and the
    batch fails only when every URL fails."""
    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return _batch_pack_refusal(pack_id, "/v1/page-to-markdown/batch")
    urls = [u.strip() for u in req.urls if u and u.strip()]
    if not urls:
        return JSONResponse(
            {"error": "urls must contain at least one non-empty URL"},
            status_code=422,
        )
    if len(req.urls) > 10:
        return JSONResponse(
            {"error": "at most 10 URLs per batch"}, status_code=422
        )

    async def go():
        return await fetch_svc.page_to_markdown_batch(_fetch_client(), urls)

    return await _run(go)


@app.post("/v1/repo-vitals")
async def repo_vitals(req: RepoRequest):
    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.repo_vitals(client, req.repo, settings.github_token)

    return await _run(go)


@app.post("/v1/repo-readme")
async def repo_readme(req: RepoRequest):
    """Repo README: one GitHub repo's README as Markdown (Lane 3,
    2026-11-07) — the companion read to Repo Vitals' score. A repo
    or README that is not there is an upstream failure (502, no
    settlement); oversize READMEs are capped with the truncation
    stated in-band."""

    async def go():
        client, _, _ = _clients()
        async with client:
            return await fetch_svc.repo_readme(client, req.repo, settings.github_token)

    return await _run(go)


@app.post("/v1/price-check")
async def price_check(req: PriceCheckRequest):
    keywords = req.keywords + (" " + req.description if req.description else "")

    async def go():
        client, _, _ = _clients()
        async with client:
            return await seller_svc.price_check(client, keywords)

    return await _run(go)


@app.post("/v1/card-smith")
async def card_smith(req: CardSmithRequest):
    payload = req.model_dump(exclude_none=True)

    async def go():
        return seller_svc.card_smith(payload)

    return await _run(go)


@app.post("/v1/job-scout")
async def job_scout(req: JobScoutRequest | None = None):
    req = req or JobScoutRequest()

    async def go():
        return scout_svc.job_scout(req.capabilities, req.limit)

    return await _run(go)


# Recheck watch state + watch-pack balances: one sqlite file whose
# location config.resolve_recheck_db() picked — under a mounted
# volume it survives redeploys; on the service's own disk a redeploy
# wipes it and every watch re-baselines (BASELINE) on its next call.
# Which mode is live is logged here and reported in /health;
# production currently measures persistent, and the route's own
# description states that verified behavior.
_recheck_store = recheck_svc.WatchStore(
    settings.recheck_db_path, persistent=settings.recheck_db_persistent
)

# Fleet delivery ledger (2026-11-07): the fleet's ONE durable record
# of what every settled payment bought, in the same durable store
# file as the fleet-pass ledger. StallRow is the hub: the other
# stalls POST their records to /v1/delivery-ledger/record, and
# StallRow's own deliveries are written through the same verified
# write_record path locally. Fail-closed by design — see
# app/services/deliveryledger.py. The store resolves off the
# recheck store's own path (one store file, one place) so the two
# can never drift onto different databases.
_delivery_ledger_stores: dict[str, deliveryledger_svc.DeliveryLedgerStore] = {}


def _delivery_store() -> deliveryledger_svc.DeliveryLedgerStore:
    path = _recheck_store._path
    store = _delivery_ledger_stores.get(path)
    if store is None:
        store = deliveryledger_svc.DeliveryLedgerStore(path)
        _delivery_ledger_stores[path] = store
    return store


async def _record_delivery_or_raise(
    request: Request,
    response,
    credential: tuple[str, str] | None = None,
    debit_id: str | None = None,
) -> None:
    """Record this delivery in the fleet delivery ledger, or raise.

    Called by the delivery layer AFTER settlement and BEFORE the
    delivery response is released: if the record cannot be written
    or verified, the exception propagates and the delivery fails
    loudly (the fleet's catch-all 502) instead of passing as a
    settled-but-unrecorded sale. Non-deliveries (unpaid, error,
    unpriced) build no payload and return quietly."""
    payload = deliveryledger_svc.build_payload(
        request,
        response,
        service=settings.service_name,
        price_units=PRICE_UNITS,
        credential=credential,
        debit_id=debit_id,
        facilitator=deliveryledger_svc.facilitator_label(settings),
    )
    if payload is None:
        return
    await deliveryledger_svc.write_record(
        _delivery_store(),
        payload,
        rpc_url=settings.rpc_url,
        pay_to=settings.pay_to,
    )
log.info(
    "recheck store durability: %s (path %s)",
    "persistent" if settings.recheck_db_persistent else "EPHEMERAL",
    settings.recheck_db_path,
)


@app.post("/v1/orchestrate")
async def orchestrate(req: OrchestrateRequest):
    """One combined fleet report: Token Verdict on the token,
    RouteVerdict + LockSmith on the service URL, ListSmith on the
    listing URL — via the siblings' internal unpaid paths. Partial
    reports mark failed legs; a total failure 502s unsettled."""

    async def go():
        return await orchestrate_svc.run_orchestrate(
            _fetch_client(),
            address=req.address.strip(),
            chain=(req.chain or "base").strip(),
            service_url=req.service_url.strip(),
            listing_url=req.listing_url.strip(),
        )

    return await _run(go)


# Verdict Index snapshot store: same sqlite file as the recheck
# store (same volume, same durability story), refreshed by a
# background ticker — a full catalog pull is ~80 requests and must
# never run inside a paid call.
_index_store = indexfeed_svc.IndexStore(settings.recheck_db_path)


@app.post("/v1/index/changes")
async def index_changes(req: IndexChangesRequest):
    """Verdict Index: diff of the two newest catalog snapshots.
    Until two snapshots exist there is no honest diff, so the
    service raises UpstreamError and the call 502s unsettled."""

    async def go():
        return indexfeed_svc.changes(
            _index_store,
            resource_contains=req.resource_contains,
            pay_to=req.pay_to,
            service_name=req.service_name,
            network=(req.network or "").strip() or None,
            limit=req.limit or indexfeed_svc.DEFAULT_EVENT_LIMIT,
        )

    return await _run(go)


class IndexHistoryRequest(BaseModel):
    resource: str | None = Field(default=None, description="Only this exact resource URL")
    resource_contains: str | None = Field(default=None, description="Only resources whose URL contains this string")
    origin: str | None = Field(default=None, description="Only resources on this origin (scheme://host[:port])")
    pay_to: str | None = Field(default=None, description="Only events for resources paid to this address")
    service_name: str | None = Field(default=None, description="Only resources whose service name contains this string")
    network: str | None = Field(default=None, description="Restrict to one network (e.g. eip155:8453)")
    catalogue: str | None = Field(default=None, description="Catalogue slice (default cdp_bazaar — the catalogue the Index holds)")
    limit: int | None = Field(default=None, description="Max events to return (default 100, cap 500)")


@app.post("/v1/index/history")
async def index_history(req: IndexHistoryRequest):
    """Verdict Index History (Next-20 #6): the Index as a time
    series across ALL retained snapshots — first-seen, delisted,
    relisted, and field changes per route. One-off queries cost
    $0.01; standing queries present a Fleet Pass (X-Fleet-Pass) and
    are debited the same $0.01 by the middleware. Until at least
    one snapshot exists there is no honest history, so the service
    raises UpstreamError and the call 502s unsettled."""

    async def go():
        return indexfeed_svc.history(
            _index_store,
            catalogue=req.catalogue,
            resource=(req.resource or "").strip() or None,
            resource_contains=(req.resource_contains or "").strip() or None,
            origin=(req.origin or "").strip() or None,
            pay_to=(req.pay_to or "").strip() or None,
            service_name=(req.service_name or "").strip() or None,
            network=(req.network or "").strip() or None,
            limit=req.limit or indexfeed_svc.DEFAULT_EVENT_LIMIT,
        )

    return await _run(go)


@app.post("/v1/pre-trade-guard")
async def pre_trade_guard(req: PreTradeGuardRequest):
    """Pre-Trade Guard: screen a payTo BEFORE paying it — Verdict
    Index catalog history (first seen, payTo rotations), the OFAC
    sanctions screen, and the wallet's Base age/activity, combined
    into PROCEED / CAUTION / ABORT. Every leg is a local read or a
    cheap chain read and degrades to "unknown" (capping the verdict
    at CAUTION) rather than failing, so a valid request always
    delivers a verdict — a first-seen payTo included."""
    if not is_address(req.pay_to):
        return JSONResponse({"error": "pay_to must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await pretrade_svc.pre_trade_guard(
                client,
                rpc,
                scout,
                _index_store,
                pay_to=req.pay_to.strip(),
                amount=req.amount,
                network=(req.network or "").strip() or None,
                resource=(req.resource or "").strip() or None,
            )

    return await _run(go)


class CounterpartyReportRequest(BaseModel):
    evidence_bundle: bool = Field(
        default=False,
        description="Opt-in (Next-20 item 12): attach an evidence_bundle {report, report_hash, signature} wrapping the delivered report. Default off — responses are byte-identical to before.",
    )
    pay_to: str = Field(
        description="The seller's payTo address: 0x… on base/ethereum, base58 on solana"
    )
    token_address: str | None = Field(
        default=None, description="Optional token contract for the Token Verdict leg"
    )
    chain: str = Field(
        default="base",
        description=(
            "Chain the report reads: base (default) | ethereum | solana. "
            "The wallet, transfer and screening legs read this chain, and "
            "pay_to / token_address must be addresses on it"
        ),
    )
    service_url: str | None = Field(
        default=None, description="Optional service endpoint URL for the LockSmith audit leg"
    )
    listing_url: str | None = Field(
        default=None, description="Optional listing/manifest URL for the ListSmith leg"
    )
    resource: str | None = Field(
        default=None,
        description="Optional resource URL for the Index history leg (defaults to listing_url)",
    )


# --- Counterparty Report multichain dispatch (Next-20 #3/#4) -----
# One shared validation + builder dispatch for the four report
# routes (standard / deep / refresh / batch): the `chain` selector
# picks the data sources, the subject address is validated against
# that chain's address format, and the report that comes back names
# its chain + network unambiguously. Base behaviour is unchanged.


def _report_chain_or_422(
    raw_chain: str | None,
    pay_to: str,
    token_address: str | None,
) -> tuple[str | None, JSONResponse | None]:
    """(chain, None) when the selector + subject validate, else
    (None, 422 response). Solana subjects are base58 — an EVM-format
    check would reject every real Solana wallet (and the refresh
    route's Solana-rail payer caveat is a separate concern, handled
    by the refresh handler itself)."""
    chain = counterparty_svc.normalize_chain(raw_chain)
    if chain is None:
        return None, JSONResponse(
            {
                "error": "chain must be one of: base, ethereum, solana",
                "code": "unsupported_chain",
            },
            status_code=422,
        )
    if chain == "solana":
        if not is_valid_solana_address(pay_to):
            return None, JSONResponse(
                {"error": "pay_to must be a Solana (base58) address when chain=solana"},
                status_code=422,
            )
        if token_address is not None and not is_valid_solana_address(token_address):
            return None, JSONResponse(
                {"error": "token_address must be a Solana (base58) address when chain=solana"},
                status_code=422,
            )
    else:
        if not is_address(pay_to):
            return None, JSONResponse(
                {"error": "pay_to must be a 0x EVM address"}, status_code=422
            )
        if token_address is not None and not is_address(token_address):
            return None, JSONResponse(
                {"error": "token_address must be a 0x EVM address"}, status_code=422
            )
    return chain, None


async def _run_report_for_chain(
    chain: str,
    *,
    deep: bool = False,
    pay_to: str,
    token_address: str | None = None,
    service_url: str | None = None,
    listing_url: str | None = None,
    resource: str | None = None,
) -> dict:
    """Run one standard or deep Counterparty Report on `chain` with
    that chain's clients/builders. Owns its httpx client."""
    if chain == "solana":
        client = httpx.AsyncClient(
            timeout=settings.fetch_timeout_s, follow_redirects=True
        )
        async with client:
            if deep:
                return await counterparty_solana_svc.run_counterparty_solana_deep(
                    client, _solana_rpc(client), _index_store,
                    pay_to=pay_to, token_address=token_address,
                    service_url=service_url, listing_url=listing_url,
                    resource=resource,
                )
            return await counterparty_solana_svc.run_counterparty_solana(
                client, _solana_rpc(client), _index_store,
                pay_to=pay_to, token_address=token_address,
                service_url=service_url, listing_url=listing_url,
                resource=resource,
            )
    client, rpc, scout = _eth_clients() if chain == "ethereum" else _clients()
    async with client:
        if deep:
            return await counterparty_deep_svc.run_counterparty_deep(
                client, rpc, scout, _index_store,
                pay_to=pay_to, token_address=token_address, chain=chain,
                service_url=service_url, listing_url=listing_url,
                resource=resource,
            )
        return await counterparty_svc.run_counterparty(
            client, rpc, scout, _index_store,
            pay_to=pay_to, token_address=token_address, chain=chain,
            service_url=service_url, listing_url=listing_url,
            resource=resource,
        )


# --- Counterparty Report purchase memory (Next-20 rebuild #1) -----
# The refresh tier's eligibility ledger: one row per (payer, pay_to)
# in the same store file as everything else (see
# services/report_purchases.py). Lazy per-path, like the watch store.
_report_purchase_stores: dict[str, report_purchases_svc.ReportPurchaseStore] = {}


def _report_purchase_store() -> report_purchases_svc.ReportPurchaseStore:
    path = _recheck_store._path
    store = _report_purchase_stores.get(path)
    if store is None:
        store = report_purchases_svc.ReportPurchaseStore(path)
        _report_purchase_stores[path] = store
    return store


def _record_report_purchase(request: Request, pay_to: str, route: str) -> None:
    """Record one delivered report purchase for refresh-tier
    eligibility. Additive only: an unidentifiable payer (Solana
    rail) records nothing, and a store failure never breaks a
    paid delivery."""
    payer = _payer_wallet(request)
    if payer is None:
        return
    try:
        _report_purchase_store().record(payer, pay_to, route)
    except Exception:  # noqa: BLE001 — memory is additive, never fatal
        log.exception("report purchase record failed")


def _bundle_sign(digest_hex: str):
    """Ed25519-sign a bundle's report_hash with the entitlement
    signing key — the only private key this app holds (env-only;
    app/services/entitlement.py). Returns the signature fields for
    the bundle, or None when no key is configured (the bundle then
    ships unsigned with its note — see app/evidence_bundle.py)."""
    import base64 as _b64

    try:
        key = entitlement_svc.load_private_key()
    except entitlement_svc.EntitlementError:
        return None
    if key is None:
        return None
    signature = key.sign(bytes.fromhex(digest_hex))
    public = key.public_key().public_bytes_raw()
    return {
        "signature": _b64.b64encode(signature).decode(),
        "signature_scheme": "ed25519",
        "signer_public_key": _b64.b64encode(public).decode(),
        "signed_payload": "raw bytes of report_hash (SHA-256 hex of the canonical JSON of report)",
    }


def _maybe_bundle(result, route: str, enabled: bool):
    if not enabled:
        return result
    return attach_evidence_bundle(
        result, stall=settings.service_name, route=route, sign=_bundle_sign
    )

@app.post("/v1/counterparty-report")
async def counterparty_report(req: CounterpartyReportRequest, request: Request):
    """Counterparty Report: everything the fleet can say about one
    seller in one call — wallet snapshot, sanctions screen, and
    Index history locally; Token Verdict / LockSmith / ListSmith
    legs via the fleet-internal paths when the buyer names a token,
    a service URL, or a listing URL. Legs that cannot run are
    marked in the report; only a total failure 502s unsettled.
    Multichain (Next-20 #3/#4): chain=ethereum reads Ethereum
    mainnet for the wallet/transfer/screening legs; chain=solana
    reports on a base58 Solana subject from Solana RPC data (its
    sanctions leg reports unavailable — no held flag source covers
    Solana-format addresses; see the report's limits)."""
    chain, err = _report_chain_or_422(
        req.chain, req.pay_to.strip(), (req.token_address or "").strip() or None
    )
    if err is not None:
        return err

    async def go():
        result = await _run_report_for_chain(
            chain,
            pay_to=req.pay_to.strip(),
            token_address=(req.token_address or "").strip() or None,
            service_url=(req.service_url or "").strip() or None,
            listing_url=(req.listing_url or "").strip() or None,
            resource=(req.resource or "").strip() or None,
        )
        _record_report_purchase(request, req.pay_to.strip(), "/v1/counterparty-report")
        return result

    result = await _run(go)
    return _maybe_bundle(result, "/v1/counterparty-report", req.evidence_bundle)


# --- W2 counterparty family: deep / watch / sanctions / ping --------
_watch_stores: dict[str, counterparty_watch_svc.CounterpartyWatchStore] = {}


def _watch_store() -> counterparty_watch_svc.CounterpartyWatchStore:
    """Counterparty Watch store: same sqlite file as the recheck
    store (one file, one durability story — see
    services/counterparty_watch.py)."""
    path = _recheck_store._path
    store = _watch_stores.get(path)
    if store is None:
        store = counterparty_watch_svc.CounterpartyWatchStore(path)
        _watch_stores[path] = store
    return store


@app.post("/v1/counterparty-report/deep")
async def counterparty_report_deep(req: CounterpartyReportRequest, request: Request):
    """Counterparty Report, full tier ($0.25): everything the
    standard report has, plus wallet age, funding sources,
    OFAC-flagged counterparty links, and rug-history signals —
    all derived from the legs actually read, with coverage
    stated in the response. Multichain like the standard report:
    chain=ethereum profiles the wallet's Ethereum-mainnet
    transfers; chain=solana derives counterparties/funding from
    Solana balance deltas (flag screening unavailable there —
    stated in coverage, never read as clean)."""
    chain, err = _report_chain_or_422(
        req.chain, req.pay_to.strip(), (req.token_address or "").strip() or None
    )
    if err is not None:
        return err

    async def go():
        result = await _run_report_for_chain(
            chain,
            deep=True,
            pay_to=req.pay_to.strip(),
            token_address=(req.token_address or "").strip() or None,
            service_url=(req.service_url or "").strip() or None,
            listing_url=(req.listing_url or "").strip() or None,
            resource=(req.resource or "").strip() or None,
        )
        _record_report_purchase(
            request, req.pay_to.strip(), "/v1/counterparty-report/deep"
        )
        return result

    result = await _run(go)
    return _maybe_bundle(result, "/v1/counterparty-report/deep", req.evidence_bundle)


@app.post("/v1/counterparty-watch")
async def counterparty_watch(req: AddressRequest):
    """Counterparty Watch ($0.03): store this wallet's counterparty
    profile snapshot and return the delta vs the previous stored
    snapshot; the first call establishes the baseline."""
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await counterparty_watch_svc.run_watch(
                client, rpc, scout, _index_store, _watch_store(), req.address.strip()
            )

    return await _run(go)


class WatchPackRequest(BaseModel):
    wallet_address: str | None = Field(default=None, description="Wallet to watch: runs LockSmith approval-watch and StallRow counterparty-watch on it")
    contract_address: str | None = Field(default=None, description="Contract address: used as the verdict-watch target when token_address is not supplied")
    token_address: str | None = Field(default=None, description="Token contract for Token Verdict verdict-watch")
    chain: str | None = Field(default=None, description="Verdict-watch chain: base (default) | ethereum | solana")
    recheck_url: str | None = Field(default=None, description="Public http(s) URL for the recheck leg (an x402 resource or a web page)")
    watch_id: str | None = Field(default=None, description="Optional recheck watch identifier; defaults to a hash of the URL")


@app.post("/v1/watch-pack")
async def watch_pack(req: WatchPackRequest):
    """Watch Pack ($0.10): the fleet's watch one-shots in one call —
    LockSmith approval-watch + Token Verdict verdict-watch (both via
    the fleet-internal paths), StallRow counterparty-watch + recheck
    in-process. Every leg whose input was supplied runs; a failed
    leg is marked in the report and the others still deliver; only
    a total failure 502s unsettled."""

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await watchpack_svc.run_watch_pack(
                client,
                rpc=rpc,
                scout=scout,
                index_store=_index_store,
                watch_store=_watch_store(),
                recheck_store=_recheck_store,
                wallet_address=req.wallet_address,
                contract_address=req.contract_address,
                token_address=req.token_address,
                chain=req.chain,
                recheck_url=req.recheck_url,
                watch_id=req.watch_id,
            )

    return await _run(go)


class InspectorDailyPackRequest(BaseModel):
    endpoint_url: str | None = Field(default=None, description="Target endpoint: runs the fleet-check leg on it and the ListSmith grade leg on it (or on listing_url)")
    wallet_address: str | None = Field(default=None, description="Wallet: runs the snapshot and allowance legs, and the verdict leg when no token_address is supplied")
    token_address: str | None = Field(default=None, description="Token contract for the Token Verdict verdict leg")
    chain: str | None = Field(default=None, description="Verdict chain: base (default) | ethereum | solana")
    tx_hash: str | None = Field(default=None, description="Base transaction hash for the receipt-verify leg")
    listing_url: str | None = Field(default=None, description="Listing URL for the grade leg; defaults to endpoint_url")


@app.post("/v1/inspector-daily-pack")
async def inspector_daily_pack(req: InspectorDailyPackRequest):
    """Inspector Daily Pack ($0.99): the full inspector sweep for
    one target in one call — fleet-check + ListSmith grade + Token
    Verdict verdict + wallet snapshot + allowance audit +
    receipt-verify. Every leg whose input was supplied runs; a
    failed leg is marked in the report and the others still
    deliver; only a total failure 502s unsettled."""

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await inspectorpacks_svc.run_daily_pack(
                client,
                rpc=rpc,
                scout=scout,
                pay_to=settings.pay_to,
                endpoint_url=req.endpoint_url,
                wallet_address=req.wallet_address,
                token_address=req.token_address,
                chain=req.chain,
                tx_hash=req.tx_hash,
                listing_url=req.listing_url,
            )

    return await _run(go)


class MorningDigestRequest(BaseModel):
    wallet_address: str = Field(description="Wallet to check up: verdict + snapshot + allowance + grade-wallet")
    token_address: str | None = Field(default=None, description="Token contract for the verdict leg; defaults to the wallet itself")
    chain: str | None = Field(default=None, description="Verdict chain: base (default) | ethereum | solana")
    listing_url: str | None = Field(default=None, description="Optional listing URL, echoed for forward compatibility")


@app.post("/v1/morning-digest")
async def morning_digest(req: MorningDigestRequest):
    """Morning Digest ($0.25): one wallet's morning checkup in one
    call — Token Verdict verdict + wallet snapshot + allowance
    audit + ListSmith grade-wallet. A failed leg is marked in the
    report and the others still deliver; only a total failure 502s
    unsettled."""

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await inspectorpacks_svc.run_morning_digest(
                client,
                rpc=rpc,
                scout=scout,
                pay_to=settings.pay_to,
                wallet_address=req.wallet_address,
                token_address=req.token_address,
                chain=req.chain,
                listing_url=req.listing_url,
            )

    return await _run(go)


class PreflightRequest(BaseModel):
    url: str | None = Field(default=None, description="Public http(s) URL of the x402 endpoint you are about to pay (exactly one of url / origin)")
    origin: str | None = Field(default=None, description="Seller origin (scheme + host) to preflight instead of one endpoint (exactly one of url / origin)")


@app.post("/v1/preflight")
async def preflight(req: PreflightRequest):
    """Preflight ($0.005): the GO / CAUTION / AVOID an agent reads
    before paying an endpoint — the live 402 quote and liveness,
    the payTo flag screen, live per-catalogue presence (CDP
    Bazaar / PayAI / Settled; a failed lookup reads unknown,
    never not listed), and the delivery-proof summary from our
    records. Unexamined targets cap at CAUTION. The only probe
    inside is unpaid."""

    async def go():
        return await preflight_svc.preflight(
            _fetch_client(),
            _recheck_store,
            _index_store,
            url=req.url,
            origin=req.origin,
        )

    return await _run(go)


class SellerCheckRequest(BaseModel):
    origin: str = Field(description="Your seller origin (scheme + host) to audit")
    resources: list[str] | None = Field(default=None, description="Optional extra resource URLs of yours to include (max 40 across the sweep); the origin's /.well-known/x402 priced resources always join")


@app.post("/v1/seller-check")
async def seller_check(req: SellerCheckRequest):
    """Seller Check ($0.03): a seller's self-audit — the
    fleet-check sweep of your own origin (live-402 price
    consistency against your own discovery declaration included),
    live per-catalogue presence per resource, and your
    delivery-check status from our records. Every probe and
    lookup inside is unpaid; a route that cannot be probed is a
    DOWN row in the table, never a failed call."""

    async def go():
        return await sellercheck_svc.seller_check(
            _fetch_client(),
            _recheck_store,
            _index_store,
            origin=req.origin,
            resources=req.resources,
        )

    return await _run(go)


@app.post("/v1/counterparty-report/refresh")
async def counterparty_report_refresh(req: CounterpartyReportRequest, request: Request):
    """Counterparty Report refresh ($0.05): the standard report at
    half price for a buyer who already bought a counterparty
    report (standard or deep) for the SAME pay_to within the last
    7 days. Eligibility is read from the purchase ledger the
    report handlers record into, keyed by the payer wallet behind
    this call's verified payment. Ineligible → 403 and the payment
    does not settle; a payer that cannot be identified (Solana
    rail) → 422. A delivered refresh is itself a report purchase,
    so the 7-day window slides. The subject may be on any report
    chain (chain=ethereum / chain=solana included); eligibility is
    about the PAYER, who must still be an identifiable EVM wallet."""
    chain, err = _report_chain_or_422(
        req.chain, req.pay_to.strip(), (req.token_address or "").strip() or None
    )
    if err is not None:
        return err
    payer = _payer_wallet(request)
    if payer is None:
        return JSONResponse(
            {
                "error": (
                    "refresh eligibility needs the EVM payer wallet "
                    "behind the payment; this payment carries none "
                    "(e.g. a Solana-railed payment)"
                ),
                "code": "refresh_payer_unidentifiable",
            },
            status_code=422,
        )
    eligibility = _report_purchase_store().eligibility(payer, req.pay_to.strip())
    if not eligibility["eligible"]:
        return JSONResponse(
            {
                "error": (
                    "no counterparty report purchase for this pay_to "
                    "by this payer within the last 7 days — buy the "
                    "standard report first"
                ),
                "code": "refresh_not_eligible",
                "eligibility": eligibility,
            },
            status_code=403,
        )

    async def go():
        result = await _run_report_for_chain(
            chain,
            pay_to=req.pay_to.strip(),
            token_address=(req.token_address or "").strip() or None,
            service_url=(req.service_url or "").strip() or None,
            listing_url=(req.listing_url or "").strip() or None,
            resource=(req.resource or "").strip() or None,
        )
        _record_report_purchase(
            request, req.pay_to.strip(), "/v1/counterparty-report/refresh"
        )
        return {
            **result,
            "tier": "refresh",
            "refresh": {
                "price_units": report_purchases_svc.REFRESH_PRICE_UNITS,
                "eligibility": eligibility,
            },
        }

    result = await _run(go)
    return _maybe_bundle(result, "/v1/counterparty-report/refresh", req.evidence_bundle)


class CounterpartyBatchRequest(BaseModel):
    evidence_bundle: bool = Field(
        default=False,
        description="Opt-in (Next-20 item 12): attach an evidence_bundle {report, report_hash, signature} wrapping the delivered batch report. Default off — responses are byte-identical to before.",
    )
    pay_tos: list[str] = Field(
        description="Up to 10 seller payTo addresses on the batch's chain (0x… on base/ethereum, base58 on solana; duplicates are reported once)"
    )
    token_address: str | None = Field(
        default=None, description="Optional token contract applied to every report's Token Verdict leg"
    )
    chain: str = Field(
        default="base",
        description=(
            "Chain every report in the batch reads: base (default) | "
            "ethereum | solana — one chain per batch call"
        ),
    )
    service_url: str | None = Field(
        default=None, description="Optional service endpoint URL applied to every report's LockSmith leg"
    )
    listing_url: str | None = Field(
        default=None, description="Optional listing/manifest URL applied to every report's ListSmith leg"
    )


@app.post("/v1/counterparty-report/batch")
async def counterparty_report_batch(req: CounterpartyBatchRequest, request: Request):
    """Batch Counterparty Report ($0.50 flat): one standard
    Counterparty Report per wallet for up to 10 wallets in one
    call — the documented volume price, $0.05 per report against
    the $0.10 single. Reports run concurrently; a wallet whose
    report totally fails is marked failed in its slot and the rest
    still deliver; only a total failure (every wallet) 502s
    unsettled. Toolkit pack ids never fund a batch (the middleware
    bypass exists only so this handler can refuse them cleanly).
    One chain per batch (chain=ethereum / chain=solana included):
    every pay_tos entry is validated against that chain's address
    format and every report reads that chain."""
    pack_id = await _request_toolkit_pack_id(request)
    if pack_id:
        return _batch_pack_refusal(pack_id, "/v1/counterparty-report/batch")
    raw = [p.strip() for p in (req.pay_tos or []) if isinstance(p, str) and p.strip()]
    if not raw:
        return JSONResponse({"error": "pay_tos must name at least one address"}, status_code=422)
    if len(raw) > 10:
        return JSONResponse(
            {"error": "pay_tos accepts at most 10 addresses per batch"}, status_code=422
        )
    chain = counterparty_svc.normalize_chain(req.chain)
    if chain is None:
        return JSONResponse(
            {
                "error": "chain must be one of: base, ethereum, solana",
                "code": "unsupported_chain",
            },
            status_code=422,
        )
    valid_subject = (
        is_valid_solana_address if chain == "solana" else is_address
    )
    for p in raw:
        if not valid_subject(p):
            return JSONResponse(
                {
                    "error": (
                        f"pay_tos entry {p!r} is not a valid address "
                        f"for chain={chain}"
                    )
                },
                status_code=422,
            )
    if req.token_address is not None and not valid_subject(
        (req.token_address or "").strip()
    ):
        return JSONResponse(
            {"error": f"token_address must be a valid address for chain={chain}"},
            status_code=422,
        )
    pay_tos = list(dict.fromkeys(raw))

    async def go():
        if chain == "solana":
            client = httpx.AsyncClient(
                timeout=settings.fetch_timeout_s, follow_redirects=True
            )
            rpc = scout = None
        else:
            client, rpc, scout = (
                _eth_clients() if chain == "ethereum" else _clients()
            )
        async with client:
            sol_rpc = _solana_rpc(client) if chain == "solana" else None

            async def _one(pay_to: str) -> dict:
                try:
                    if chain == "solana":
                        report = await counterparty_solana_svc.run_counterparty_solana(
                            client,
                            sol_rpc,
                            _index_store,
                            pay_to=pay_to,
                            token_address=(req.token_address or "").strip() or None,
                            service_url=(req.service_url or "").strip() or None,
                            listing_url=(req.listing_url or "").strip() or None,
                        )
                    else:
                        report = await counterparty_svc.run_counterparty(
                            client,
                            rpc,
                            scout,
                            _index_store,
                            pay_to=pay_to,
                            token_address=(req.token_address or "").strip() or None,
                            chain=chain,
                            service_url=(req.service_url or "").strip() or None,
                            listing_url=(req.listing_url or "").strip() or None,
                        )
                    return {"pay_to": pay_to, "status": "ok", "report": report}
                except Exception as e:  # noqa: BLE001 — one wallet's failure is its slot
                    return {
                        "pay_to": pay_to,
                        "status": "failed",
                        "error": f"{type(e).__name__}: {e}"[:200],
                    }

            reports = await asyncio.gather(*(_one(p) for p in pay_tos))
        delivered = [r for r in reports if r["status"] == "ok"]
        if not delivered:
            raise UpstreamError(
                "batch counterparty report: every wallet's report failed"
            )
        payer = _payer_wallet(request)
        if payer is not None:
            for r in delivered:
                _record_report_purchase(
                    request, r["pay_to"], "/v1/counterparty-report/batch"
                )
        return {
            "batch": True,
            "chain": chain,
            "network": counterparty_svc.CHAINS[chain]["network"],
            "price_units": PRICE_UNITS["/v1/counterparty-report/batch"],
            "wallets_requested": len(raw),
            "wallets_reported": len(pay_tos),
            "reports_ok": len(delivered),
            "reports_failed": len(reports) - len(delivered),
            "reports": reports,
            "limits": (
                "One flat $0.50 price covers up to 10 wallets "
                "($0.05 per report vs the $0.10 single). Each "
                "report is the standard Counterparty Report with "
                "its own legs and limits."
            ),
        }

    result = await _run(go)
    return _maybe_bundle(result, "/v1/counterparty-report/batch", req.evidence_bundle)


class OrchestrateDeepRequest(BaseModel):
    address: str = Field(description="Token contract address for the Token Verdict leg")
    chain: str = Field(default="base", description="Chain for the Token Verdict leg")
    service_url: str = Field(
        description="The service endpoint URL: RouteVerdict checks it, LockSmith audits it"
    )
    listing_url: str = Field(description="The listing/manifest URL ListSmith grades")
    pay_to: str | None = Field(
        default=None,
        description="Counterparty wallet for the Counterparty Report leg (defaults to the token address)",
    )


@app.post("/v1/orchestrate/deep")
async def orchestrate_deep(req: OrchestrateDeepRequest):
    """Orchestrate Deep ($0.25): every stall's check on one target
    — Token Verdict, RouteVerdict, LockSmith audit and ListSmith
    grade via the fleet-internal paths, plus the full local
    Counterparty Report on the counterparty wallet — returned as
    ONE combined answer with a deterministic overall verdict
    (AVOID / CAUTION / PROCEED, reasons listed). Only a total
    failure 502s unsettled."""
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)
    if req.pay_to is not None and not is_address(req.pay_to):
        return JSONResponse({"error": "pay_to must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await orchestrate_deep_svc.run_orchestrate_deep(
                client,
                rpc,
                scout,
                _index_store,
                address=req.address.strip(),
                chain=(req.chain or "base").strip(),
                service_url=req.service_url.strip(),
                listing_url=req.listing_url.strip(),
                pay_to=(req.pay_to or "").strip() or None,
            )

    return await _run(go)


@app.post("/v1/sanctions-check")
async def sanctions_check(req: AddressRequest):
    """Sanctions Check ($0.03): exact-match screen against the OFAC
    SDN digital currency address list — the bundled snapshot of the
    official Treasury SDN data (same vendored list the wallet
    verdict screens against), labelled with its as-of date."""
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        result = verdict_svc.sanctions_check(req.address.strip())
        return {
            "address": req.address.strip(),
            **result,
            "screen": (
                "exact-match screen against the OFAC SDN digital "
                "currency address list as of "
                f"{result.get('snapshot_date') or 'unknown'}"
            ),
        }

    return await _run(go)


@app.post("/v1/wallet-ping")
async def wallet_ping(req: AddressRequest):
    """Wallet Ping ($0.005): is this wallet real/active — existence
    (nonce/balance/code), last activity, tx-count band."""
    if not is_address(req.address):
        return JSONResponse({"error": "address must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await reads_svc.wallet_ping(rpc, scout, req.address.strip())

    return await _run(go)


class LiquidityCheckRequest(BaseModel):
    token_address: str = Field(description="Token contract address, 0x…")
    trade_size_usd: float | None = Field(
        default=None, description="Optional planned trade size in USD for the slippage estimate"
    )


@app.post("/v1/liquidity-check")
async def liquidity_check(req: LiquidityCheckRequest):
    """Liquidity Check ($0.03): DEX depth for one token from
    DexScreener's pair index — best pair, liquidity, price, and a
    slippage estimate for the requested size from the pair data
    actually read. No Base pair is a delivered answer."""
    if not is_address(req.token_address):
        return JSONResponse({"error": "token_address must be a 0x EVM address"}, status_code=422)
    if req.trade_size_usd is not None and req.trade_size_usd <= 0:
        return JSONResponse({"error": "trade_size_usd must be positive"}, status_code=422)

    async def go():
        client, _rpc, _scout = _clients()
        async with client:
            return await liquidity_svc.liquidity_check(
                client, req.token_address.strip(), req.trade_size_usd
            )

    return await _run(go)


class PreTradePackRequest(BaseModel):
    token: str = Field(description="Token contract address for the planned trade, 0x…")
    counterparty: str = Field(description="Counterparty wallet address, 0x…")


@app.post("/v1/pre-trade-pack")
async def pre_trade_pack(req: PreTradePackRequest):
    """Pre-Trade Pack ($0.10): token verdict + counterparty report +
    approval check for one planned trade, composed in-process, with
    one combined go / caution / no-go line by a stated rule."""
    if not is_address(req.token):
        return JSONResponse({"error": "token must be a 0x EVM address"}, status_code=422)
    if not is_address(req.counterparty):
        return JSONResponse({"error": "counterparty must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await packs_svc.run_pre_trade_pack(
                client, rpc, scout, _index_store,
                token=req.token.strip(), counterparty=req.counterparty.strip(),
            )

    return await _run(go)


class DueDiligencePackRequest(BaseModel):
    wallet: str = Field(description="Wallet address to diligence, 0x…")
    token: str | None = Field(default=None, description="Optional token contract to scope token-specific legs")


@app.post("/v1/due-diligence-pack")
async def due_diligence_pack(req: DueDiligencePackRequest):
    """Due Diligence Pack ($0.10): five checks on one wallet —
    counterparty report, sanctions, allowance audit, flagged-paytos
    screen, and a read-only profile summary (never overwrites a
    watch baseline) — plus a combined risk line by a stated rule."""
    if not is_address(req.wallet):
        return JSONResponse({"error": "wallet must be a 0x EVM address"}, status_code=422)
    if req.token is not None and not is_address(req.token):
        return JSONResponse({"error": "token must be a 0x EVM address"}, status_code=422)

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await packs_svc.run_due_diligence_pack(
                client, rpc, scout, _index_store,
                wallet=req.wallet.strip(),
                token=(req.token or "").strip() or None,
                watch_store=_watch_store(),
            )

    return await _run(go)


class GradeMyStallRequest(BaseModel):
    resource_url: str = Field(description="The seller's x402 resource URL")
    pay_to: str | None = Field(
        default=None,
        description="Optional: the payTo the seller believes the resource uses",
    )


@app.post("/v1/grade-my-stall")
async def grade_my_stall(req: GradeMyStallRequest):
    """Grade My Stall: a seller-side report card for one resource —
    live 402 probe, description length vs the catalogue limit, CDP
    listing presence in the newest Index snapshot, Settled's record,
    x402scan ownership declaration on the origin, and payTo
    consistency across every source that names one. Checks that
    cannot be performed report "unverified", never a guess."""
    url = (req.resource_url or "").strip()
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc:
        return JSONResponse(
            {"error": "resource_url must be an http(s) URL"}, status_code=422
        )
    if req.pay_to is not None and not is_address(req.pay_to):
        return JSONResponse(
            {"error": "pay_to must be a 0x EVM address"}, status_code=422
        )

    async def go():
        client, _rpc, _scout = _clients()
        async with client:
            return await gradestall_svc.grade_stall(
                client,
                _index_store,
                resource_url=url,
                pay_to=(req.pay_to or "").strip() or None,
            )

    return await _run(go)


class ReceiptVerifyRequest(BaseModel):
    tx_hash: str = Field(description="Base transaction hash, 0x + 64 hex")


@app.post("/v1/receipt-verify")
async def receipt_verify(req: ReceiptVerifyRequest):
    """Receipt Verifier: a Base tx hash in, a normalized verified
    receipt out — payer, payTo and amount from the transaction's
    USDC Transfer log, settlement status and confirmations from the
    receipt and the chain head, and the fleet routes priced at
    exactly the paid amount listed as candidates (an amount alone
    never identifies a route). Unknown or unconfirmed transactions
    502 unsettled. Base only."""
    if not receipts_svc._TX_HASH_RE.match((req.tx_hash or "").strip()):
        return JSONResponse(
            {"error": "tx_hash must be a 0x-prefixed 64-hex transaction hash"},
            status_code=422,
        )

    async def go():
        client, rpc, _scout = _clients()
        async with client:
            return await receipts_svc.verify_receipt(
                client, rpc, tx_hash=req.tx_hash, fleet_pay_to=settings.pay_to
            )

    return await _run(go)


@app.post("/v1/receipt-verify/demo")
async def receipt_verify_demo(req: ReceiptVerifyRequest, request: Request):
    """Free demo of the Receipt Verifier — the same verify_receipt
    the $0.002 route runs, one paste at a time for the public
    widget page. Free and unpriced (absent from PRICE_UNITS and
    discovery); per-IP brake reuses the probe limiter. An unknown
    or unconfirmed hash is an honest 404 ("not found on Base"),
    never a fabricated receipt."""
    client_ip = request.client.host if request.client else "unknown"
    if not probe_svc.RATE_LIMITER.allow(client_ip, probe_svc.rate_limit_per_min()):
        return JSONResponse(
            {"error": "rate limit: at most 10 demo checks per minute from one address"},
            status_code=429,
        )
    if not receipts_svc._TX_HASH_RE.match((req.tx_hash or "").strip()):
        return JSONResponse(
            {
                "verified": False,
                "error": "tx_hash must be a 0x-prefixed 64-hex transaction hash",
            },
            status_code=422,
        )
    client, rpc, _scout = _clients()
    try:
        async with client:
            result = await receipts_svc.verify_receipt(
                client, rpc, tx_hash=req.tx_hash, fleet_pay_to=settings.pay_to
            )
    except UpstreamError as e:
        return JSONResponse({"verified": False, "error": str(e)}, status_code=404)
    return {
        **result,
        "verified": True,
        "demo": True,
        "paid_route": "POST /v1/receipt-verify",
        "paid_price": "$0.002 per verification",
    }


@app.post("/v1/flagged-paytos")
async def flagged_paytos(_req: EmptyRequest | None = None):
    """Bad-payTo Registry Feed: the currently flagged payTos with
    their evidence — the bundled OFAC SDN snapshot's addresses, plus
    payTos the newest Index snapshot pair shows rotated away from
    live listings or tied to vanished listings. Built from the same
    two sources Pre-Trade Guard screens against. No entry without
    evidence; caps and truncations are stated in the response."""
    async def go():
        return registry_svc.build_feed(_index_store)

    return await _run(go)


class SignReadRequest(BaseModel):
    url: str = Field(description="Public http(s) URL of the x402 resource whose sign to read")
    declared_method: str | None = Field(
        default=None, description="Method your catalogue entry declares for this resource"
    )
    declared_amount: str | None = Field(
        default=None, description="Atomic amount your catalogue entry declares"
    )
    declared_pay_to: str | None = Field(
        default=None, description="payTo your catalogue entry declares"
    )
    declared_network: str | None = Field(
        default=None, description="Network your catalogue entry declares"
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


@app.post("/v1/sign-read")
async def sign_read(req: SignReadRequest, request: Request):
    """Sign Reader: one unpaid probe of the target's 402 challenge;
    both wire formats parsed and normalized with exact decimals,
    malformed/missing fields named, declared-vs-live mismatches
    (method included), and Python/TypeScript SDK compatibility
    verdicts. An unreachable or non-402 target is a delivered
    report, not an error — only an SSRF refusal is a 422."""
    declared = {
        "method": req.declared_method,
        "amount": req.declared_amount,
        "payTo": req.declared_pay_to,
        "network": req.declared_network,
    }

    async def go():
        return await signread_svc.sign_read(_fetch_client(), req.url, declared)

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


class ScoreBookRequest(BaseModel):
    url: str | None = Field(default=None, description="One resource URL — its track record")
    origin: str | None = Field(default=None, description="One origin — every recorded resource under it")
    pay_to: str | None = Field(default=None, description="One payTo address — every resource observed paying it")
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


@app.post("/v1/score-book")
async def score_book(req: ScoreBookRequest, request: Request):
    """Score Book: a track record aggregated from the records this
    service holds (recheck history + Index snapshots + the
    committed patrol snapshot, whose section carries its own
    provenance; patrol walks are periodic, not continuous).
    Probes nothing; a target with no record answers found=false.
    Exactly one of url / origin / pay_to per call (else 422)."""

    async def go():
        return scorebook_svc.score_book(
            _recheck_store,
            _index_store,
            url=req.url,
            origin=req.origin,
            pay_to=req.pay_to,
        )

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


class GuardRequest(BaseModel):
    url: str = Field(description="Public http(s) URL of the x402 endpoint you are about to pay")
    pack_id: str | None = Field(
        default=None,
        description=(
            "Optional toolkit pack id (or send the X-Toolkit-Pack header): "
            "spends one pack credit instead of the per-call payment"
        ),
    )


@app.post("/v1/guard")
async def guard(req: GuardRequest, request: Request):
    """Guard: one PROCEED / CAUTION / ABORT verdict for one
    endpoint, composed from the sign read (live terms + SDK
    compatibility), the bad-payTo registry, and the score book's
    history leg. Hard flags abort; unknown history caps at
    CAUTION. The only probe inside is unpaid."""

    async def go():
        return await guard_svc.guard(
            _fetch_client(), _recheck_store, _index_store, req.url
        )

    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return await _run_pack_funded(pack_id, go)
    return await _run(go)


class PhysicalRequest(BaseModel):
    url: str = Field(description="Public http(s) URL of the x402 resource to examine")
    watch_id: str | None = Field(
        default=None,
        description="Optional watch id for the recheck leg (defaults to the URL-derived watch)",
    )
    pack_id: str | None = Field(
        default=None,
        description=(
            "NOT accepted on this route: pack credits (toolkit or recheck) "
            "do not fund the Inspector Physical — presenting one is refused "
            "cleanly (422) with nothing charged. Pay per call or with a "
            "Fleet Pass instead."
        ),
    )


@app.post("/v1/physical")
async def physical(req: PhysicalRequest, request: Request):
    """Inspector Physical: Sign Reader + Score Book + Guard +
    Recheck on ONE target in one $0.03 call. The headline verdict
    is Guard's, verbatim; the recheck leg probes and records
    through the single route's own path (it lands in the feed).
    Sign/book/guard are computed over the records held when the
    call arrived — the recheck runs last so its fresh record can't
    retune them. Bad targets are delivered reports; only an SSRF
    refusal is a 422. Toolkit/recheck pack credits do NOT fund
    this bundle and are refused cleanly; a Fleet Pass debits the
    listed $0.03 via the standard middleware path."""
    pack_id = _presented_toolkit_pack_id(req, request)
    if pack_id:
        return JSONResponse(
            {
                "error": (
                    "pack credits do not fund POST /v1/physical — the "
                    "physical is a separate bundle, not one of the "
                    "toolkit tools; pay per call ($0.03) or with a "
                    "Fleet Pass"
                ),
                "code": "pack_not_accepted",
                "pack_id": pack_id,
            },
            status_code=422,
        )

    async def go():
        return await physical_svc.physical(
            _fetch_client(), _recheck_store, _index_store, req.url, req.watch_id
        )

    return await _run(go)


# --- PayTo Pin & Change Alert (Next-20 #15) -------------------------------------
# Free pin management (creation / read / delete / alert-subscribe:
# the holder secret is the credential, mirroring the webhook-
# subscription pattern — these paths are absent from PRICE_UNITS
# and discovery's priced routes) plus ONE priced route,
# POST /v1/payto-pin/verify at $0.01. See services/paytopin.py for
# the design: commitment scheme, alert scope (verify-time only,
# once per distinct new set), and delivery reuse.

class PayToPinCreateRequest(BaseModel):
    url: str = Field(description="Public http(s) URL of the x402 route to pin")
    secret: str = Field(description="Holder secret (16+ chars): manages the pin and signs its alert webhooks; never echoed back")
    webhook_url: str | None = Field(
        default=None,
        description="Optional https webhook for PAYTO_MOVED alerts (signed with the holder secret)",
    )


class PayToPinVerifyRequest(BaseModel):
    pin_id: str | None = Field(default=None, description="The pin to verify against (or name url + secret instead)")
    url: str | None = Field(default=None, description="With secret: the pinned route's URL — an unpinned url + secret creates its pin free from this verify's own probe")
    secret: str | None = Field(default=None, description="Holder secret (required with url; when sent with pin_id it must match the pin)")
    webhook_url: str | None = Field(
        default=None,
        description="Optional: alert webhook to register on a pin this verify creates",
    )


class PayToPinManageRequest(BaseModel):
    pin_id: str = Field(description="Pin id returned by POST /v1/payto-pin")
    secret: str = Field(description="The holder secret the pin was created with")


class PayToPinAlertSubscribeRequest(BaseModel):
    pin_id: str = Field(description="Pin id returned by POST /v1/payto-pin")
    secret: str = Field(description="The holder secret the pin was created with")
    webhook_url: str = Field(description="Public https URL that receives signed PAYTO_MOVED alerts")


def _pin_error(e: paytopin_svc.PinError) -> JSONResponse:
    return JSONResponse(
        {"error": e.message, "code": e.code}, status_code=e.http_status
    )


@app.post("/v1/payto-pin")
async def payto_pin_create(req: PayToPinCreateRequest):
    """Free pin creation: ONE unpaid probe captures the route's
    first-seen payTo set into a hash-committed pin. Re-creating
    with the same url + secret returns the existing pin."""
    try:
        view, created = await paytopin_svc.create_pin(
            _fetch_client(), _recheck_store, req.url, req.secret,
            req.webhook_url,
        )
    except paytopin_svc.PinError as e:
        return _pin_error(e)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    return {**view, "created": created}


@app.post("/v1/payto-pin/read")
async def payto_pin_read(req: PayToPinManageRequest):
    """Free pin read by id + secret. Unknown pin 404, wrong
    secret 403. The commitment is verifiable from this read."""
    try:
        return paytopin_svc.read_pin(
            _recheck_store, req.pin_id, req.secret
        )
    except paytopin_svc.PinError as e:
        return _pin_error(e)


@app.post("/v1/payto-pin/delete")
async def payto_pin_delete(req: PayToPinManageRequest):
    """Free pin delete by id + secret (its alert webhook config
    is removed with it). Unknown pin 404, wrong secret 403."""
    try:
        return paytopin_svc.delete_pin(
            _recheck_store, req.pin_id, req.secret
        )
    except paytopin_svc.PinError as e:
        return _pin_error(e)


@app.post("/v1/payto-pin/alert-subscribe")
async def payto_pin_alert_subscribe(req: PayToPinAlertSubscribeRequest):
    """Register/replace the pin's PAYTO_MOVED webhook (secret-
    managed; deliveries are HMAC-SHA256 signed with the secret
    via the existing change-webhook pipeline)."""
    try:
        return await paytopin_svc.subscribe_alert(
            _recheck_store, req.pin_id, req.secret, req.webhook_url
        )
    except paytopin_svc.PinError as e:
        return _pin_error(e)


@app.post("/v1/payto-pin/verify")
async def payto_pin_verify(req: PayToPinVerifyRequest):
    """PayTo Pin Verify ($0.01): a fresh unpaid probe of the
    pinned route, compared with the pin's first-seen payTo set —
    MATCH / MOVED (before/after; a registered webhook gets one
    signed PAYTO_MOVED alert per distinct new set) / ROUTE_GONE,
    the last as a delivered report, never a 500. A verify naming
    url + secret for an unpinned route creates the pin free from
    this verify's own probe. Unknown pin 404 / wrong secret 403
    settle nothing."""
    try:
        return await paytopin_svc.verify_pin(
            _fetch_client(),
            _recheck_store,
            req.pin_id,
            req.url,
            req.secret,
            req.webhook_url,
        )
    except paytopin_svc.PinError as e:
        return _pin_error(e)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    except Exception:  # noqa: BLE001 — mirror _run's honesty contract
        log.exception("payto pin verify failed")
        return JSONResponse({"error": "internal failure"}, status_code=502)


class LedgerDatasetRequest(BaseModel):
    pass


@app.post("/v1/ledger-dataset")
async def ledger_dataset(req: LedgerDatasetRequest):
    """Ledger Dataset (summary): the observation ledger rolled up
    per origin — routes, checks, changes, recoveries, derived
    defect classes, patrol open defects/recoveries — with
    provenance. Built from this service's own stores (Recheck
    history + held CDP snapshots) plus the committed patrol
    snapshot; observation data only, no operator contacts."""

    async def go():
        return ledger_svc.summary_view(
            ledger_svc.build_dataset(_recheck_store, _index_store)
        )

    return await _run(go)


@app.post("/v1/ledger-dataset/full")
async def ledger_dataset_full(req: LedgerDatasetRequest):
    """Ledger Dataset (full): every tracked route's current state
    from the same build as the summary tier — observed/listed
    terms, status, counts, defect class, listing and usage
    counters, and the route's patrol block (open defect or signed-
    receipt recovery) — plus the rollup and provenance."""

    async def go():
        return ledger_svc.full_view(
            ledger_svc.build_dataset(_recheck_store, _index_store)
        )

    return await _run(go)


class AgentCardVerifyRequest(BaseModel):
    agent_id: int | None = Field(
        default=None, description="ERC-8004 agent id on Base (registry-resolved)"
    )
    agent_url: str | None = Field(
        default=None, description="Direct URL of the agent card JSON"
    )


@app.post("/v1/agent-card-verify")
async def agent_card_verify(req: AgentCardVerifyRequest):
    """Agent-Card Verifier: an ERC-8004 agent id (resolved through
    the Base registry's agentURI/tokenURI) or a direct card URL in;
    the card is fetched and checked against live reality — declared
    endpoints probed unpaid, challenge payTos compared with the
    card's declared wallets, declared prices compared with live
    challenge amounts. Undeclared fields report not_checked; an
    unreachable card 502s unsettled."""
    if req.agent_id is None and not (req.agent_url or "").strip():
        return JSONResponse(
            {"error": "name an agent_id or an agent_url"}, status_code=422
        )
    if req.agent_id is not None and req.agent_id < 0:
        return JSONResponse(
            {"error": "agent_id must be a non-negative integer"}, status_code=422
        )
    url = (req.agent_url or "").strip()
    if url and (
        urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).netloc
    ):
        return JSONResponse(
            {"error": "agent_url must be an http(s) URL"}, status_code=422
        )

    async def go():
        client, rpc, _scout = _clients()
        async with client:
            return await agentcard_svc.verify_agent_card(
                client,
                rpc,
                agent_id=req.agent_id,
                agent_url=url or None,
            )

    return await _run(go)


async def _index_ticker() -> None:
    """Catalog snapshot refresh: once at startup (if none is fresh),
    then whenever the newest snapshot ages past the refresh window.
    A failed pull stores nothing and never stops the ticker."""
    refresh_min_s = float(os.environ.get("STALLROW_INDEX_REFRESH_MIN_S", "21600"))
    bootstrap_min_s = float(
        os.environ.get(
            "STALLROW_INDEX_BOOTSTRAP_MIN_S",
            str(indexfeed_svc.DEFAULT_BOOTSTRAP_INTERVAL_S),
        )
    )
    tick = float(os.environ.get("STALLROW_INDEX_TICK_S", "900"))
    while True:
        try:
            stored = await indexfeed_svc.refresh_if_stale(
                _index_store, _fetch_client(), refresh_min_s, bootstrap_min_s
            )
            if stored:
                log.info(
                    "verdict index: catalog snapshot stored (%d held)",
                    len(_index_store.snapshots()),
                )
        except Exception:  # noqa: BLE001 — a failed pull stores nothing
            log.exception("verdict index refresh failed")
        await asyncio.sleep(tick)


@app.on_event("startup")
async def _start_index_ticker() -> None:
    asyncio.get_event_loop().create_task(_index_ticker())


@app.post("/v1/recheck")
async def recheck(req: RecheckRequest, request: Request):
    pack_id = (req.pack_id or request.headers.get(PACK_HEADER) or "").strip()
    if pack_id:
        try:
            result = await recheck_svc.recheck_with_pack(
                _fetch_client(), _recheck_store, req.url, req.watch_id,
                pack_id, index_store=_index_store,
            )
            return loop_offer_svc.attach_loop_offer(result)
        except recheck_svc.PackError as e:
            return JSONResponse(
                {"error": e.message, "code": e.code, "pack_id": pack_id},
                status_code=e.http_status,
            )
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=422)
        except UpstreamError as e:
            return JSONResponse({"error": _scrub_upstreams(str(e))}, status_code=502)
        except Exception:  # noqa: BLE001 — mirror _run's honesty contract
            log.exception("pack recheck failed")
            return JSONResponse({"error": "internal failure"}, status_code=502)

    async def go():
        return await recheck_svc.recheck(
            _fetch_client(), _recheck_store, req.url, req.watch_id,
            index_store=_index_store,
        )

    result = await _run(go)
    return loop_offer_svc.attach_loop_offer(result)


@app.post("/v1/recheck/plus")
async def recheck_plus(req: RecheckRequest):
    """Recheck Plus ($0.03): everything Recheck does — probe the
    target without paying it, diff against the watch's stored
    baseline — PLUS a funding-source trace for the wallet behind
    the target: the payTo from the check's own fingerprint, traced
    through the deep counterparty profile's sampled inbound
    transfers (first funders + major inbound sources, both flag
    sources cited). A non-x402 target's trace answers
    not_applicable; the check itself always delivers. Per-call
    payment only — pack credits fund plain Recheck, not Plus."""

    async def go():
        client, rpc, scout = _clients()
        async with client:
            return await recheck_plus_svc.run_recheck_plus(
                client, rpc, scout, _recheck_store, _index_store,
                req.url, req.watch_id,
            )

    result = await _run(go)
    return loop_offer_svc.attach_loop_offer(result)


@app.post("/v1/recheck/batch")
async def recheck_batch(req: RecheckBatchRequest, request: Request):
    """Survey Batch Recheck: run one Recheck per unique URL in
    `urls` (max 100 unique; exact duplicates are charged and checked
    once) and return every result in input order.

    Funding is Fleet-Pass ONLY — Recheck packs are bound to a single
    URL and cannot fund a survey. Send the pass as `fleet_pass_id`
    in the body or the X-Fleet-Pass header. This is a pass-funded
    surface, NOT a new x402-priced route: it is absent from
    PRICE_UNITS, the discovery priced routes, and the fleetpass
    price table, and no existing price changes for it.

    Pricing: the single-Recheck price ($0.005/check) per unique URL,
    debited ONCE before any check runs; a batch of exactly 100
    unique URLs gets a 20% batch discount ($0.004/check, $0.40
    total). Unknown pass → 404, expired → 410, balance below the
    total → 402, empty/oversized list → 422 — all before any debit
    or check. A per-URL failure (SSRF refusal, unreachable, upstream
    error) is that URL's ERROR result row, never a batch failure
    and never refunded."""
    fleet_pass_id = (
        req.fleet_pass_id or request.headers.get(PASS_HEADER) or ""
    ).strip()
    try:
        return await recheck_batch_svc.run_batch(
            _fetch_client(), _recheck_store, req.urls, fleet_pass_id,
            index_store=_index_store,
        )
    except recheck_batch_svc.BatchError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    except recheck_svc.PackError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    except Exception:  # noqa: BLE001 — the service already refunded the debit
        log.exception("recheck batch failed")
        return JSONResponse({"error": "internal failure"}, status_code=502)


@app.post("/v1/recheck/pack")
async def recheck_pack_buy(req: RecheckPackBuyRequest, request: Request):
    """Mint a watch pack. Runs only after the x402 middleware has
    verified the $0.10 payment; minting is idempotent on the payment's
    identity (see _payment_key), so a re-presented payment returns
    the pack it already bought instead of minting a second one. If
    settlement later fails, the middleware replaces this response
    with its own failure — the buyer never sees an unpaid pack."""
    url = req.url.strip()
    try:
        await asyncio.to_thread(fetch_svc.ssrf_check, url)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pack cannot be minted safely"},
            status_code=502,
        )
    pack, created = _recheck_store.mint_pack(
        payment_key, url, payer_hint=_payer_of(request, req.payer)
    )
    return {
        **pack,
        "expiry_days": recheck_svc.PACK_TTL_DAYS,
        "price_units": recheck_svc.PACK_PRICE_UNITS,
        "note": (
            "Spend credits with POST /v1/recheck: send this pack_id in "
            "the body or the X-Recheck-Pack header. Read the balance "
            "free at POST /v1/recheck/pack-balance."
            + ("" if created else " This payment already minted this pack; returning it.")
        ),
    }


@app.post("/v1/recheck/pack-balance")
async def recheck_pack_balance(req: RecheckPackBalanceRequest):
    """Free balance read: credits remaining + expiry for a pack.
    Spends nothing. An unknown pack — or a pack bound to a different
    endpoint than the one named — is a plain 404."""
    pack = _recheck_store.get_pack(req.pack_id.strip())
    if pack is None or (req.url is not None and pack["url"] != req.url.strip()):
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    return pack


class ToolkitPackBalanceRequest(BaseModel):
    pack_id: str = Field(description="Pack id returned by POST /v1/toolkit/pack")


@app.post("/v1/toolkit/pack")
async def toolkit_pack_buy(request: Request):
    """Mint a toolkit pack. Runs only after the x402 middleware has
    verified the $0.10 payment; minting is idempotent on the payment's
    identity (see _payment_key), so a re-presented payment returns
    the pack it already bought instead of minting a second one. The
    pack binds to the toolkit route FAMILY (sign-read / score-book /
    guard / tube-search / page-to-markdown / video-details /
    video-transcript / feed-digest) — no URL
    is named at buy time, because the tools take a different target
    per call."""
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pack cannot be minted safely"},
            status_code=502,
        )
    pack, created = _recheck_store.mint_toolkit_pack(
        payment_key, payer_hint=_payer_of(request)
    )
    return {
        **pack,
        "expiry_days": recheck_svc.TOOLKIT_PACK_TTL_DAYS,
        "price_units": recheck_svc.TOOLKIT_PACK_PRICE_UNITS,
        "note": (
            "Spend credits with POST /v1/sign-read, /v1/score-book, "
            "/v1/guard, /v1/tube-search, /v1/page-to-markdown, "
            "/v1/video-details, /v1/video-transcript or "
            "/v1/feed-digest: send this pack_id in the body or the "
            "X-Toolkit-Pack header. Read the balance free at "
            "POST /v1/toolkit/pack-balance."
            + ("" if created else " This payment already minted this pack; returning it.")
        ),
    }


@app.post("/v1/toolkit/pack-balance")
async def toolkit_pack_balance(req: ToolkitPackBalanceRequest):
    """Free balance read: credits remaining + expiry for a toolkit
    pack. Spends nothing. An unknown pack is a plain 404."""
    pack = _recheck_store.get_toolkit_pack(req.pack_id.strip())
    if pack is None:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    return pack


@app.get("/v1/recheck/feed")
async def recheck_feed(request: Request):
    """Free public feed of recent Recheck results: one JSON object
    per line (JSONL), newest first, bounded to the last
    recheck_svc.FEED_LIMIT recorded checks. This is the observatory
    surface promised to the aicom survey (alexar76/aicom#13): other
    graders read our own check responses next to their results.
    Records are the exact response objects POST /v1/recheck
    returned, recorded by the store at check time; checks from
    before the history existed are seeded from the stored watch
    state and carry only the fields that state persisted (no
    status/changes/summary — see services/recheck.py). Empty
    history returns an empty body with 200.

    Feed v2 (additive, backwards compatible): with NO parameters
    the body above is byte-identical to the original feed. Every
    history record also carries a monotonically increasing seq, a
    record_id, a schema_version, and a hash chain (prev_hash /
    record_hash). Pass ?v=2 — or any of ?watch_id=, ?url=,
    ?since_seq= — and each line is the envelope {seq, record_id,
    schema_version, prev_hash, record_hash, record}. since_seq=N
    is the cursor mode: records with seq > N, ascending, bounded by
    ?limit= (default FEED_LIMIT, max 1000); seq continuity across
    pages proves nothing was silently dropped. X-Recheck-Feed-
    Latest-Seq and X-Recheck-Feed-Count headers ride on every
    response so a poller can see the chain head either way.

    Feed v2 filters (additive): ?origin= (one origin like
    https://host[:port], or a comma-separated set), ?pay_to= (the
    records' current payTo, case-insensitive) and ?route= (a full
    resource URL, or its absolute path such as /v1/verdict) select
    a SUBSET of the same chain and combine with each other and
    with ?watch_id= / ?url= / the cursors. Filtering NEVER rewrites
    seq or hashes — envelopes are served exactly as recorded, so
    seq gaps in a filtered view are expected: they are the records
    the filter excluded, not records dropped from the chain (the
    unfiltered chain still verifies end to end). A filter that
    matches nothing returns a valid empty page (200, empty body)
    with the chain headers still set.

    Backfill: the history store is append-only (nothing is pruned),
    so the retained history runs from X-Recheck-Feed-Earliest-Seq
    to X-Recheck-Feed-Latest-Seq — both headers ride on every
    response, and no older history exists to promise. A new reader
    loads it either forwards (?since_seq=0, then advance the cursor
    page by page) or backwards (?before_seq=N: records with seq < N,
    newest first; the next page is before_seq=<smallest seq seen>,
    and X-Recheck-Feed-Next-Before-Seq names it while older
    matching records remain). since_seq and before_seq are
    alternative cursors — passing both is a 422."""
    params = request.query_params
    v2 = (
        params.get("v") == "2"
        or "watch_id" in params
        or "url" in params
        or "since_seq" in params
        or "before_seq" in params
        or "origin" in params
        or "pay_to" in params
        or "route" in params
    )
    headers = {
        "X-Recheck-Feed-Latest-Seq": str(_recheck_store.latest_seq()),
        "X-Recheck-Feed-Earliest-Seq": str(_recheck_store.earliest_seq()),
        "X-Recheck-Feed-Count": str(_recheck_store.check_history_count()),
        "X-Recheck-Feed-Retention": (
            "full retained history (append-only, never pruned); "
            "floor is X-Recheck-Feed-Earliest-Seq"
        ),
    }
    if not v2:
        records = _recheck_store.recent_checks()
        body = "".join(json.dumps(r, sort_keys=True) + "\n" for r in records)
        return PlainTextResponse(
            body, media_type="application/x-ndjson", headers=headers
        )
    try:
        since_seq = (
            int(params["since_seq"]) if "since_seq" in params else None
        )
        before_seq = (
            int(params["before_seq"]) if "before_seq" in params else None
        )
        limit = int(params.get("limit", recheck_svc.FEED_LIMIT))
    except ValueError:
        return JSONResponse(
            {"error": "since_seq, before_seq and limit must be integers"},
            status_code=422,
        )
    if since_seq is not None and before_seq is not None:
        return JSONResponse(
            {
                "error": "since_seq and before_seq are alternative "
                "cursors; pass only one"
            },
            status_code=422,
        )
    if before_seq is not None and before_seq < 0:
        return JSONResponse(
            {"error": "before_seq must be >= 0"}, status_code=422
        )
    origins = None
    if "origin" in params:
        origins = []
        for raw in params["origin"].split(","):
            candidate = raw.strip().rstrip("/")
            parts = urlsplit(candidate)
            if (
                parts.scheme not in ("http", "https")
                or not parts.netloc
                or parts.path
                or parts.query
                or parts.fragment
            ):
                return JSONResponse(
                    {
                        "error": "origin must be an http(s) origin "
                        "like https://host[:port] (comma-separated "
                        "for several)"
                    },
                    status_code=422,
                )
            origins.append(
                f"{parts.scheme.lower()}://{parts.netloc.lower()}"
            )
    pay_to = None
    if "pay_to" in params:
        pay_to = params["pay_to"].strip()
        if not pay_to:
            return JSONResponse(
                {"error": "pay_to must not be empty"}, status_code=422
            )
    route = None
    if "route" in params:
        route = params["route"].strip()
        if not route or ("://" not in route and not route.startswith("/")):
            return JSONResponse(
                {
                    "error": "route must be a full resource URL or "
                    "an absolute path starting with /"
                },
                status_code=422,
            )
    envelopes = _recheck_store.feed_rows(
        watch_id=params.get("watch_id"),
        url=params.get("url"),
        since_seq=since_seq,
        limit=limit,
        ascending=since_seq is not None,
        origins=origins,
        pay_to=pay_to,
        route=route,
        before_seq=before_seq,
    )
    if envelopes:
        headers["X-Recheck-Feed-First-Seq"] = str(envelopes[0]["seq"])
        headers["X-Recheck-Feed-Last-Seq"] = str(envelopes[-1]["seq"])
    filtered = (
        origins is not None or pay_to is not None or route is not None
    )
    if filtered or before_seq is not None:
        total_matched = _recheck_store.feed_match_count(
            watch_id=params.get("watch_id"),
            url=params.get("url"),
            since_seq=since_seq,
            before_seq=before_seq,
            origins=origins,
            pay_to=pay_to,
            route=route,
        )
        headers["X-Recheck-Feed-Total-Matched"] = str(total_matched)
        if (
            since_seq is None
            and envelopes
            and total_matched > len(envelopes)
        ):
            # Newest-first page with older matches remaining: the
            # next backfill page starts strictly below the smallest
            # seq just served.
            headers["X-Recheck-Feed-Next-Before-Seq"] = str(
                envelopes[-1]["seq"]
            )
    body = "".join(json.dumps(e, sort_keys=True) + "\n" for e in envelopes)
    return PlainTextResponse(
        body, media_type="application/x-ndjson", headers=headers
    )


def _serve_event_feed(topic: str, request: Request):
    """One page of a market event feed (services/eventfeed.py):
    hash-chained feed-v1 envelopes paged by ?since_seq= (the
    cursor; default 0) and ?limit= (default 100, max 500).

    Funding split, mirroring the Recheck feed's pattern and stated
    in skill.md/llms.txt: the first FREE_EVENTS events of the feed
    are free to anyone. A page containing events past the free page
    needs a Fleet Pass (X-Fleet-Pass header): those events are
    debited per event at Recheck arithmetic ($0.005 — the POST
    /v1/recheck price, eventfeed.PER_EVENT_UNITS). Without a pass
    the free events are served and the held-back count is stated
    (funding_required) — never a silent truncation."""
    params = request.query_params
    try:
        since_seq = int(params.get("since_seq", 0))
        limit = int(params.get("limit", eventfeed_svc.DEFAULT_LIMIT))
    except ValueError:
        return JSONResponse(
            {"error": "since_seq and limit must be integers"}, status_code=422
        )
    if since_seq < 0:
        return JSONResponse({"error": "since_seq must be >= 0"}, status_code=422)
    page = eventfeed_svc.feed_page(
        topic,
        index_store=_index_store,
        patrol_snapshot=eventfeed_svc.load_patrol(),
        since_seq=since_seq,
        limit=limit,
    )
    envelopes = page["events"]
    nonfree = [e for e in envelopes if e["seq"] > eventfeed_svc.FREE_EVENTS]
    if nonfree:
        pass_id = (request.headers.get(PASS_HEADER) or "").strip()
        if pass_id:
            cost = len(nonfree) * eventfeed_svc.PER_EVENT_UNITS
            try:
                _recheck_store.debit_pass(
                    pass_id, "stall-row", f"/v1/{topic}/feed", cost
                )
            except recheck_svc.PackError as e:
                return JSONResponse(
                    {"error": e.message, "code": e.code},
                    status_code=e.http_status,
                )
            page["funding_applied"] = {
                "funded_by": "fleet_pass",
                "events_charged": len(nonfree),
                "debited_units": cost,
                "per_event_units": eventfeed_svc.PER_EVENT_UNITS,
            }
        else:
            page["events"] = [
                e for e in envelopes if e["seq"] <= eventfeed_svc.FREE_EVENTS
            ]
            page["events_returned"] = len(page["events"])
            page["funding_required"] = True
            page["events_held_back"] = len(nonfree)
            page["funding_note"] = (
                "Events past the free first page "
                f"({eventfeed_svc.FREE_EVENTS}) are debited per event "
                "from a Fleet Pass (X-Fleet-Pass header) at $0.005 per "
                "event — the POST /v1/recheck price. Present a pass "
                "and re-request this page to receive them."
            )
    return page


@app.get("/v1/drift/feed")
async def drift_feed(request: Request):
    """Drift Event Feed (Next-20 #8): payTo rotations, amount/terms
    changes, and schema/description drift across the patrolled
    market — from the Verdict Index's snapshot diffs and Dima's
    patrol snapshot records (the two Nov 1 agents.tuski.ai
    payto_mismatch records ride it as patrol events). Feed-v1
    hash-chained envelopes; funding split in _serve_event_feed."""
    return _serve_event_feed("drift", request)


@app.get("/v1/firehose/feed")
async def firehose_feed(request: Request):
    """New-Stall Firehose (Next-20 #14): newly discovered
    stalls/routes as the Index and patrol find them — first-seen
    events from Index snapshot diffs plus new origins from the
    patrol snapshot. Same feed-v1 envelope, cursor discipline, and
    funding split as the Drift Event Feed."""
    return _serve_event_feed("firehose", request)


@app.get("/v1/recheck/history")
async def recheck_history(request: Request):
    """Free read of the recorded check history as feed-v2 envelopes
    (oldest first): ?watch_id= and/or ?url= filter, ?limit= bounds
    (default 100, max 1000). ?compare_seq=N adds a stateless
    baseline comparison: the newest record in the filtered history
    diffed against the record with seq N (which must be in the same
    filtered history) — {changes, field_changes} computed on the
    fly from the two stored fingerprints, nothing mutated."""
    params = request.query_params
    try:
        limit = int(params.get("limit", 100))
        compare_seq = (
            int(params["compare_seq"]) if "compare_seq" in params else None
        )
    except ValueError:
        return JSONResponse(
            {"error": "limit and compare_seq must be integers"},
            status_code=422,
        )
    envelopes = _recheck_store.feed_rows(
        watch_id=params.get("watch_id"),
        url=params.get("url"),
        limit=limit,
        ascending=True,
    )
    out: dict = {
        "count": len(envelopes),
        "latest_seq": _recheck_store.latest_seq(),
        "records": envelopes,
    }
    pin_key = None
    if params.get("watch_id") and params.get("url"):
        pin_key = f"{params['watch_id']}\n{params['url']}"
    if pin_key:
        out["baseline_pin"] = _recheck_store.get_pin(pin_key)
    if compare_seq is not None:
        base = next(
            (e for e in envelopes if e["seq"] == compare_seq), None
        )
        if base is None:
            return JSONResponse(
                {
                    "error": "compare_seq is not in the filtered history",
                },
                status_code=404,
            )
        newest = envelopes[-1] if envelopes else None
        if newest is None or newest["seq"] == compare_seq:
            out["comparison"] = {
                "against_seq": compare_seq,
                "changes": [],
                "field_changes": [],
            }
        else:
            before = base["record"].get("current") or {}
            after = newest["record"].get("current") or {}
            out["comparison"] = {
                "against_seq": compare_seq,
                "against_checked_at": base["record"].get("checked_at"),
                "changes": recheck_svc._diff(before, after),
                "field_changes": recheck_svc.fingerprint_field_changes(
                    before, after
                ),
            }
    return out


@app.get("/v1/recheck/history/{record_id}")
async def recheck_history_record(record_id: str):
    """One recorded check by record_id (or by seq, as ?seq=N on the
    collection read) — the individual snapshot read behind the
    history list."""
    envelope = _recheck_store.record_by_id(record_id)
    if envelope is None:
        return JSONResponse({"error": "unknown record_id"}, status_code=404)
    return envelope


@app.get("/v1/recheck/fingerprint-spec")
async def recheck_fingerprint_spec():
    """Free machine-readable specification of the Recheck
    fingerprint, exactly as implemented (improvement 6): the
    canonicalization rules for the x402 and web fingerprints plus
    test vectors whose expected hashes the test suite recomputes
    with the production functions — the spec cannot drift from the
    code without a test breaking (services/fingerprint_spec.py)."""
    return fingerprint_spec_svc.fingerprint_spec()


@app.get("/v1/recheck/corrections")
async def recheck_corrections(request: Request):
    """Free public read of the corrections log (improvement 10):
    append-only amendments to history records. The originals are
    never mutated — this log is where a wrong field is put right,
    in the open. ?record_id= scopes it to one record; ?limit=
    bounds (default 100). An empty list is a normal state."""
    params = request.query_params
    try:
        limit = int(params.get("limit", 100))
    except ValueError:
        return JSONResponse(
            {"error": "limit must be an integer"}, status_code=422
        )
    corrections = _recheck_store.list_corrections(
        params.get("record_id"), limit
    )
    return {"count": len(corrections), "corrections": corrections}


@app.get("/v1/sandbox/x402")
async def sandbox_x402(request: Request):
    """The Recheck sandbox: a TEST FIXTURE (improvement 7) serving a
    proper x402 402 challenge in the fleet's normal format, whose
    terms an operator can mutate through the internal-secret gate
    (POST /v1/internal/sandbox/mutate) so integrators can rehearse
    change detection — BASELINE, flip a schema type, CHANGED, raise
    the price, CHANGED — without spending anything or waiting for a
    real seller to move. NOT a priced route, NOT listed anywhere as
    a sellable resource, and no payment is ever settled against it:
    the challenge exists only to be fingerprinted."""
    state = sandbox_svc.current_state(_recheck_store, settings.pay_to)
    challenge = sandbox_svc.build_challenge(state, str(request.url))
    return JSONResponse(
        challenge,
        status_code=402,
        headers={
            "payment-required": base64.b64encode(
                json.dumps(challenge).encode("utf-8")
            ).decode("ascii")
        },
    )


@app.get("/v1/resource/timeline")
async def resource_timeline(url: str):
    """Free unified per-resource timeline: Recheck events from this
    service's history, RouteVerdict check events from that
    service's free /v1/history read, and the resource's state in
    the latest CDP catalogue snapshot held here — merged by time,
    each section naming its source and whether it contributed (see
    services/timeline.py). A source that cannot answer is reported
    unavailable, never filled in."""
    url = url.strip()
    if not url:
        return JSONResponse({"error": "url is required"}, status_code=422)
    return await timeline_svc.build_timeline(
        _fetch_client(), _recheck_store, _index_store, url
    )


@app.get("/v1/verdict-read")
async def verdict_read(url: str = ""):
    """Free public verdict read (Next-20 #13): the recorded state
    this service ALREADY HOLDS for one resource URL — latest
    recorded check, recorded terms, Score Book aggregates, the
    last recorded CHANGED event, and a verdict ONLY where one is
    honestly available (a recorded standing-watch RouteVerdict
    verdict, served verbatim, or a band derived from recorded
    checks — verdict_source states which). Guard verdicts are not
    persisted, so none is invented. This surface NEVER fetches,
    probes, or pays the target and triggers no paid call; an
    unrecorded URL answers found=false (see
    services/verdictread.py)."""
    try:
        return verdictread_svc.verdict_read(_recheck_store, _index_store, url)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)


@app.get("/widget/verdict.js")
async def verdict_widget_js():
    """The embeddable verdict widget script (free): an inspector
    or directory includes it with a data-target attribute and it
    renders the recorded verdict + last-change from
    GET /v1/verdict-read into a shadow-DOM element — no global CSS
    pollution, no paid call per page view."""
    return Response(
        verdictread_svc.WIDGET_JS, media_type="application/javascript"
    )


@app.get("/widget/verdict.html")
async def verdict_widget_html(url: str = ""):
    """The iframe form of the verdict widget (free): a
    self-contained page server-rendered from the same recorded
    read as GET /v1/verdict-read, inline styles, no client JS
    required. The url parameter is HTML-escaped in the render."""
    try:
        read = verdictread_svc.verdict_read(_recheck_store, _index_store, url)
    except ValueError:
        return HTMLResponse(
            verdictread_svc.render_widget_html(None, url), status_code=422
        )
    return HTMLResponse(verdictread_svc.render_widget_html(read, url))


# --- Fleet Pass ---------------------------------------------------------------
# The pass ledger lives in the recheck store. Buy is a paid route
# (minting idempotent on the payment identity, like packs); balance,
# debit and refund are free routes where the pass/debit id is the
# credential — debit is how the SIBLING services spend a buyer's pass
# (the price always comes from fleetpass.FLEET_ROUTES, never from the
# request body beyond naming service + route).

class FleetPassBalanceRequest(BaseModel):
    pass_id: str = Field(description="Pass id returned by POST /v1/fleet-pass")


class FleetPassDebitRequest(BaseModel):
    pass_id: str = Field(description="Pass id presented by the buyer (X-Fleet-Pass)")
    service: str = Field(description="Fleet service name, e.g. token-verdict")
    route: str = Field(description="Fleet route path, e.g. /v1/verdict")


class FleetPassRefundRequest(BaseModel):
    debit_id: str = Field(description="Debit id returned by POST /v1/fleet-pass/debit")


@app.post("/v1/fleet-pass")
async def fleet_pass_buy(request: Request):
    """Mint a Fleet Pass. Runs only after the x402 middleware has
    verified the $5.00 payment; idempotent on the payment identity."""
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pass cannot be minted safely"},
            status_code=502,
        )
    fleet_pass, created = _recheck_store.mint_pass(
        payment_key, fleetpass_svc.PASS_PRICE_UNITS, fleetpass_svc.PASS_TTL_DAYS,
        payer_hint=_payer_of(request),
    )
    return {
        **fleet_pass,
        "expiry_days": fleetpass_svc.PASS_TTL_DAYS,
        "price_units": fleetpass_svc.PASS_PRICE_UNITS,
        "note": (
            "Spend with the X-Fleet-Pass header on any fleet route; each "
            "call debits that route's listed price. Read the balance "
            "and debit history free at POST /v1/fleet-pass/balance."
            + ("" if created else " This payment already minted this pass; returning it.")
        ),
    }


@app.post("/v1/fleet-pass/balance")
async def fleet_pass_balance(req: FleetPassBalanceRequest):
    """Free holder read (the Pass Balance & Debit API): the pass id
    alone is the credential, mirroring the pack-balance reads. Serves
    ONLY that pass: balance (units + float + exact decimal), tier /
    original credit, expiry (an expired pass still reads, with
    expired=true — only an UNKNOWN pass 404s), debit totals, and the
    debit history from the persisted ledger rows (newest first,
    bounded at the store's PASS_DEBIT_HISTORY_LIMIT, the bound and
    the total count stated in the response; refunded debits are
    marked refunded on their own row — the ledger stores no separate
    refund event). Free: not a priced route, spends nothing."""
    pass_id = req.pass_id.strip()
    fleet_pass = _recheck_store.get_pass(pass_id)
    if fleet_pass is None:
        return JSONResponse({"error": "unknown pass_id"}, status_code=404)
    summary = _recheck_store.pass_debit_history(pass_id)
    if fleet_pass["total_units"] == fleetpass_svc.PASS_PRICE_UNITS:
        tier = "fleet-pass"
    elif fleet_pass["total_units"] == fleetpass_svc.PASS_V2_PRICE_UNITS:
        tier = "fleet-pass-20"
    else:
        tier = "custom"
    return {
        **fleet_pass,
        "tier": tier,
        "original_credit_units": fleet_pass["total_units"],
        "original_credit_usd_exact": recheck_svc.usd_exact(
            fleet_pass["total_units"]
        ),
        "balance_usd_exact": recheck_svc.usd_exact(fleet_pass["balance_units"]),
        # Back-compat: `debits` has always been the debit count.
        "debits": summary["debit_count"],
        "debit_count": summary["debit_count"],
        "total_debited_units": summary["total_debited_units"],
        "total_debited_usd_exact": summary["total_debited_usd_exact"],
        "total_refunded_units": summary["total_refunded_units"],
        "total_refunded_usd_exact": summary["total_refunded_usd_exact"],
        "net_debited_units": summary["net_debited_units"],
        "net_debited_usd_exact": summary["net_debited_usd_exact"],
        "debit_history": summary["history"],
        "history_limit": summary["history_limit"],
        "history_returned": summary["history_returned"],
        "history_truncated": summary["history_truncated"],
    }


@app.post("/v1/delivery-ledger/record")
async def delivery_ledger_record(payload: dict):
    """Fleet delivery ledger — record one paid delivery (2026-11-07).

    Called by a stall's delivery layer after settlement, before the
    delivery is released (fail-closed: a rejection here fails the
    delivery loudly; nothing records silently). The record is
    verified before it is accepted: per-call records must prove a
    matching USDC transfer in their settlement tx on Base; pass /
    pack records must name a funding row this hub's own ledger
    holds. See app/services/deliveryledger.py."""
    try:
        record = await deliveryledger_svc.write_record(
            _delivery_store(),
            payload,
            rpc_url=settings.rpc_url,
            pay_to=settings.pay_to,
        )
    except deliveryledger_svc.RecordRejected as e:
        return JSONResponse(
            {"error": e.message, "code": "delivery_record_rejected"},
            status_code=422,
        )
    return {"recorded": True, "record": record}


@app.get("/v1/delivery-ledger/recent")
async def delivery_ledger_recent(limit: int = 500, since_id: int = 0):
    """Fleet delivery ledger — read the durable records (free,
    read-only). The fleet checker harvests from here into its own
    durable ledger file and reconciles on-chain transfers to payTo
    against these records."""
    return {
        "records": _delivery_store().recent(
            limit=max(1, min(int(limit), 1000)), since_id=max(0, int(since_id))
        )
    }


@app.post("/v1/fleet-pass/debit")
async def fleet_pass_debit(req: FleetPassDebitRequest):
    """Debit one fleet call from a pass. The price is looked up in
    the fleet price table — the request names service + route only."""
    price = fleetpass_svc.price_for(req.service.strip(), req.route.strip())
    if price is None:
        return JSONResponse(
            {"error": "unknown fleet service/route"}, status_code=422
        )
    try:
        return _recheck_store.debit_pass(
            req.pass_id.strip(), req.service.strip(), req.route.strip(), price
        )
    except recheck_svc.PackError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )


@app.post("/v1/fleet-pass/refund")
async def fleet_pass_refund(req: FleetPassRefundRequest):
    """Re-credit a debit after the calling service failed to deliver.
    Idempotent per debit_id."""
    refunded = _recheck_store.refund_debit(req.debit_id.strip())
    return {"debit_id": req.debit_id.strip(), "refunded": refunded}


# --- Prepaid entitlements (W3 Build 1, services/entitlement.py) ---------------
# One x402 payment buys a signed Ed25519 entitlement token; later
# calls present it as X-Entitlement instead of paying per call (the
# middleware branch above verifies + spends). Buy is a paid route,
# minting idempotent on the payment identity like packs/passes;
# balance and revoke are free routes where the TOKEN itself is the
# credential (possession = authority, mirroring pack-balance reads).
# Issuance fails closed (502, unsettled) when no signing key is
# configured — nobody pays for a token this deployment cannot sign.

class EntitlementTokenRequest(BaseModel):
    token: str = Field(description="Entitlement token returned by POST /v1/entitlement-pass or /v1/entitlement-pack")


def _mint_entitlement(request: Request, kind: str):
    """Shared buy handler for the two entitlement products. Runs
    only after the x402 middleware has verified the payment."""
    terms = entitlement_svc.KINDS[kind]
    price_units = (
        entitlement_svc.PASS_PRICE_UNITS
        if kind == "pass"
        else entitlement_svc.PACK_PRICE_UNITS
    )
    try:
        private_key = entitlement_svc.load_private_key()
    except entitlement_svc.EntitlementError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    if private_key is None:
        return JSONResponse(
            {
                "error": "entitlement signing is not configured on this service",
                "code": "entitlement_unconfigured",
            },
            status_code=503,
        )
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; entitlement cannot be minted safely"},
            status_code=502,
        )
    view, created = _recheck_store.mint_entitlement(
        payment_key,
        kind,
        terms["credits"],
        terms["ttl_days"],
        payer_hint=_payer_of(request),
    )
    # Recompute the exact epochs the row was minted with so the
    # signed claims match the ledger row bit-for-bit.
    row = _recheck_store._ent_row("jti = ?", (view["jti"],))
    token = entitlement_svc.issue_token(
        private_key,
        jti=view["jti"],
        kind=kind,
        credits_total=view["credits_total"],
        issued_epoch=row["created_epoch"],
        expires_epoch=row["expires_epoch"],
        payer_hint=view.get("payer_hint"),
    )
    return {
        **view,
        "token": token,
        "price_units": price_units,
        "note": (
            "Spend with the X-Entitlement header on any StallRow paid "
            "route; each call spends one credit. Read the balance free "
            "at POST /v1/entitlement/balance; revoke free at POST "
            "/v1/entitlement/revoke. No auto-renewal."
            + ("" if created else " This payment already minted this entitlement; returning it.")
        ),
    }


@app.post("/v1/entitlement-pass")
async def entitlement_pass_buy(request: Request):
    """Mint the 30-day / 1,800-credit entitlement ($9.00)."""
    return _mint_entitlement(request, "pass")


@app.post("/v1/entitlement-pack")
async def entitlement_pack_buy(request: Request):
    """Mint the 1,000-credit / 90-day entitlement pack ($5.00)."""
    return _mint_entitlement(request, "pack")


def _verified_entitlement_claims(token: str):
    """(claims, error_response) — verify a presented token for the
    free holder routes; the ledger row is read separately by the
    caller so an unknown-but-well-signed token still 404s."""
    try:
        public_key = entitlement_svc.load_public_key()
        claims = entitlement_svc.parse_and_verify(token, public_key)
    except entitlement_svc.EntitlementError as e:
        return None, JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    return claims, None


@app.post("/v1/entitlement/balance")
async def entitlement_balance(req: EntitlementTokenRequest):
    """Free holder read: the token is the credential. Serves ONLY
    that entitlement's ledger state (credits remaining, expiry,
    revocation, spend count) — the ledger, not the token's claims,
    is the source of truth."""
    claims, error = _verified_entitlement_claims(req.token.strip())
    if error is not None:
        return error
    view = _recheck_store.get_entitlement(claims["jti"])
    if view is None:
        return JSONResponse({"error": "unknown entitlement"}, status_code=404)
    return {**view, "spends": _recheck_store.entitlement_spend_count(claims["jti"])}


@app.post("/v1/entitlement/revoke")
async def entitlement_revoke(req: EntitlementTokenRequest):
    """Free holder action: revoke this entitlement, effective
    immediately (every spend re-checks the ledger's revoked flag).
    The token is the credential — revoking is the holder's kill
    switch for a leaked token. Idempotent in effect: revoking an
    already-revoked token reports revoked=false (nothing changed)."""
    claims, error = _verified_entitlement_claims(req.token.strip())
    if error is not None:
        return error
    if _recheck_store.get_entitlement(claims["jti"]) is None:
        return JSONResponse({"error": "unknown entitlement"}, status_code=404)
    revoked = _recheck_store.revoke_entitlement(claims["jti"])
    return {"jti": claims["jti"], "revoked": revoked}


# --- Webhook Watch --------------------------------------------------------------

class WatchRegisterRequest(BaseModel):
    url: str = Field(description="Public http(s) URL to watch: an x402 resource or a web page")
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives change pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    interval_s: int | None = Field(default=None, ge=300, le=86400, description="Seconds between automatic checks (300–86400)")
    pack_id: str | None = Field(default=None, description="Fund runs with this recheck pack (bound to the watched URL)")
    fleet_pass_id: str | None = Field(default=None, description="Fund runs with this Fleet Pass ($0.005 per recheck run)")
    check_kind: str = Field(default="recheck", description="Which standing check to run: 'recheck' (default) or 'route_verdict' (RouteVerdict check of the watched URL; Fleet Pass only, $0.03 per run debited by RouteVerdict via X-Fleet-Pass)")
    watch_focus: str = Field(default="all", description="Change-detector focus (recheck leg): 'all' (default; any fingerprint field) or 'schema' — Contract Watch: alert only on output-schema fingerprint change, as SCHEMA_CHANGED, at the same $0.005 recheck run price funded from the pack/pass")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default — push each event as today) or 'digest' (events accumulate and are delivered as ONE batched digest per digest_interval)")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest': 'hourly' or 'daily' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as the registration's payer_hint")


class WatchIdRequest(BaseModel):
    watch_reg_id: str = Field(description="Watch registration id returned by POST /v1/watch/register")


@app.post("/v1/watch/register")
async def watch_register(req: WatchRegisterRequest, request: Request):
    """Register a webhook watch. Free to register; every run spends
    from the named funding credential. Both URLs are SSRF-checked and
    the credential must actually cover this watch. With
    watch_focus="schema" the registration is a Contract Watch: runs
    cost the same listed Recheck price ($0.005 from the pack/pass —
    no separate Contract Watch price) and push SCHEMA_CHANGED only
    when the target's declared output-schema fingerprint changes."""
    try:
        return await watch_svc.register(
            _recheck_store,
            req.url,
            req.webhook_url,
            req.email,
            req.interval_s,
            req.pack_id,
            req.fleet_pass_id,
            check_kind=req.check_kind,
            watch_focus=req.watch_focus,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except watch_svc.WatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/watch/status")
async def watch_status(req: WatchIdRequest):
    reg = _recheck_store.get_watch_reg(req.watch_reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown watch_reg_id"}, status_code=404)
    reg["deliveries"] = _recheck_store.deliveries_for(req.watch_reg_id.strip())
    return reg


@app.post("/v1/watch/run")
async def watch_run(req: WatchIdRequest):
    """Run one funded check for a registration right now (the periodic
    ticker runs the same code when a registration comes due)."""
    reg = _recheck_store.get_watch_reg(req.watch_reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown watch_reg_id"}, status_code=404)
    return await watch_svc.run_watch(_fetch_client(), _recheck_store, reg, index_store=_index_store)


async def _run_rotation_alerts() -> None:
    """Evaluate every rotation-alert registration whose watermark is
    behind the newest Index snapshot. Runs from the watch ticker
    (snapshots land ~4x/day, so the due-check is nearly free) and
    costs each evaluated registration one $0.005 Fleet Pass debit —
    the registration's own funding, never a silent free run."""
    snaps = _index_store.snapshots()
    if len(snaps) < 2:
        return
    newest = snaps[-1]["id"]
    for reg in _recheck_store.rotation_regs_to_eval(newest):
        try:
            await rotalerts_svc.evaluate(
                _fetch_client(), _recheck_store, _index_store, reg
            )
        except Exception:  # noqa: BLE001 — one alert must not kill the loop
            log.exception("rotation evaluation failed for %s", reg["reg_id"])
    for reg in _recheck_store.watchlist_regs_to_eval(newest):
        try:
            await watchlist_svc.evaluate(
                _fetch_client(), _recheck_store, _index_store, reg
            )
        except Exception:  # noqa: BLE001 — one watchlist must not kill the loop
            log.exception("watchlist evaluation failed for %s", reg["reg_id"])
    for reg in _recheck_store.index_subs_to_eval(newest):
        try:
            await indexsub_svc.evaluate(
                _fetch_client(), _recheck_store, _index_store, reg
            )
        except Exception:  # noqa: BLE001 — one subscription must not kill the loop
            log.exception("index subscription evaluation failed for %s", reg["reg_id"])
    for pack in _recheck_store.alert_packs_to_eval(newest):
        try:
            await alertpacks_svc.evaluate(
                _fetch_client(), _recheck_store, _index_store, pack
            )
        except Exception:  # noqa: BLE001 — one alert pack must not kill the loop
            log.exception("alert pack evaluation failed for %s", pack["pack_id"])
    for reg in _recheck_store.active_defect_subs():
        try:
            await defectwatch_svc.evaluate(
                _fetch_client(), _recheck_store, reg, index_store=_index_store
            )
        except Exception:  # noqa: BLE001 — one subscription must not kill the loop
            log.exception("defect subscription evaluation failed for %s", reg["reg_id"])
    for reg in _recheck_store.active_stall_watches():
        try:
            await stallwatch_svc.evaluate(_fetch_client(), _recheck_store, reg)
        except Exception:  # noqa: BLE001 — one stall watch must not kill the loop
            log.exception("stall watch evaluation failed for %s", reg["reg_id"])


async def _run_fleet_check_packs() -> None:
    """Run every Fleet Check pack whose interval has come due (the
    same reserve-then-run sweep POST /v1/fleet-check/run performs).
    An unfundable pack is never due, so a sweep here always has its
    credit; a PackError can only be a race with expiry — logged and
    skipped, never retried in a loop."""
    for pack in _recheck_store.due_fleet_check_packs():
        try:
            await fleetcheck_svc.run_pack_sweep(
                _fetch_client(), _recheck_store, pack
            )
        except recheck_svc.PackError as e:
            log.info(
                "fleet check sweep refused for %s: %s", pack["pack_id"], e.code
            )
        except Exception:  # noqa: BLE001 — one pack must not kill the loop
            log.exception("fleet check sweep failed for %s", pack["pack_id"])


async def _watch_ticker() -> None:
    """Periodic funded checks for due registrations. Sequential by
    design; a failing watch never stops the ticker."""
    tick = float(os.environ.get("STALLROW_WATCH_TICK_S", "300"))
    while True:
        await asyncio.sleep(tick)
        try:
            for reg in _recheck_store.due_watch_regs():
                try:
                    await watch_svc.run_watch(
                        _fetch_client(), _recheck_store, reg,
                        index_store=_index_store,
                    )
                except Exception:  # noqa: BLE001 — one watch must not kill the loop
                    log.exception("watch run failed for %s", reg["watch_reg_id"])
        except Exception:  # noqa: BLE001
            log.exception("watch ticker pass failed")
        try:
            await _run_fleet_check_packs()
        except Exception:  # noqa: BLE001
            log.exception("fleet check pack pass failed")
        try:
            for sub in _recheck_store.due_watch_subs():
                try:
                    await watchsubs_svc.evaluate(
                        _fetch_client(), _recheck_store, sub
                    )
                except Exception:  # noqa: BLE001 — one sub must not kill the loop
                    log.exception(
                        "watch subscription run failed for %s", sub["sub_id"]
                    )
        except Exception:  # noqa: BLE001
            log.exception("watch subscription ticker pass failed")
        try:
            await _run_rotation_alerts()
        except Exception:  # noqa: BLE001
            log.exception("rotation alert pass failed")
        try:
            for reg in _recheck_store.due_heartbeat_regs():
                try:
                    await heartbeat_svc.run_reg(
                        _fetch_client(), _recheck_store, reg
                    )
                except Exception:  # noqa: BLE001 — one watch must not kill the loop
                    log.exception("heartbeat run failed for %s", reg["reg_id"])
        except Exception:  # noqa: BLE001
            log.exception("heartbeat ticker pass failed")
        try:
            for reg in _recheck_store.due_portfolio_regs():
                try:
                    await portfoliowatch_svc.run_reg(
                        _fetch_client(), _recheck_store, _index_store, reg
                    )
                except Exception:  # noqa: BLE001 — one watch must not kill the loop
                    log.exception("portfolio run failed for %s", reg["reg_id"])
        except Exception:  # noqa: BLE001
            log.exception("portfolio ticker pass failed")
        try:
            await digest_svc.flush_digests(_fetch_client(), _recheck_store)
        except Exception:  # noqa: BLE001
            log.exception("digest flush pass failed")


@app.on_event("startup")
async def _start_watch_ticker() -> None:
    asyncio.get_event_loop().create_task(_watch_ticker())


# --- Rotation Alerts ------------------------------------------------------------
# The push form of the Verdict Index: free to register, funded per
# evaluation from a Fleet Pass ($0.005 per comparison run — the
# Webhook Watch run price), evaluated once per new catalog snapshot
# by the watch ticker above (and on demand via /run).

class RotationRegisterRequest(BaseModel):
    pay_to: str | None = Field(default=None, description="Watch every listing paying this 0x address")
    resource: str | None = Field(default=None, description="Watch exactly this one resource URL")
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives alert pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    fleet_pass_id: str = Field(description="Fleet Pass funding each evaluation ($0.005 per run)")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default) or 'digest' with digest_interval 'hourly'|'daily'")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as payer_hint")


class RotationIdRequest(BaseModel):
    reg_id: str = Field(description="Registration id returned by POST /v1/rotation-alerts/register")


@app.post("/v1/rotation-alerts/register")
async def rotation_register(req: RotationRegisterRequest, request: Request):
    """Register a rotation alert. Free to register; each evaluation
    spends $0.005 from the named Fleet Pass. The target (payTo and/or
    resource) and the webhook are validated before anything is
    stored."""
    try:
        return await rotalerts_svc.register(
            _recheck_store,
            req.pay_to,
            req.resource,
            req.webhook_url,
            req.email,
            req.fleet_pass_id,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except rotalerts_svc.RotationError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/rotation-alerts/status")
async def rotation_status(req: RotationIdRequest):
    reg = _recheck_store.get_rotation_reg(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    reg["deliveries"] = _recheck_store.deliveries_for(req.reg_id.strip())
    return reg


@app.post("/v1/rotation-alerts/run")
async def rotation_run(req: RotationIdRequest):
    """Evaluate one registration against the newest snapshot pair
    right now (the watch ticker runs the same code when a new
    snapshot lands). A registration already at the newest snapshot
    answers no_new_snapshot and charges nothing."""
    reg = _recheck_store.get_rotation_reg(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return await rotalerts_svc.evaluate(
        _fetch_client(), _recheck_store, _index_store, reg
    )


# --- Router Watchlist -------------------------------------------------------------
# The top-N catalog (default 100) by 30d calls, diffed per snapshot
# and pushed like a recheck pack's drift — but built on the watch
# store, because the pack machinery binds one pack to ONE endpoint
# and a watchlist is the whole catalog's head. Free to register;
# $0.005 per evaluation from a Fleet Pass, first evaluation a free
# silent baseline.

class WatchlistRegisterRequest(BaseModel):
    top_n: int | None = Field(default=None, description="Watchlist size by 30d calls (default 100, max 500)")
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives diff pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    fleet_pass_id: str = Field(description="Fleet Pass funding each evaluation ($0.005 per run)")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default) or 'digest' with digest_interval 'hourly'|'daily'")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as payer_hint")


class WatchlistIdRequest(BaseModel):
    reg_id: str = Field(description="Registration id returned by POST /v1/watchlist/register")


@app.post("/v1/watchlist/register")
async def watchlist_register(req: WatchlistRegisterRequest, request: Request):
    """Register a router watchlist. Free to register; each
    evaluation spends $0.005 from the named Fleet Pass."""
    try:
        return await watchlist_svc.register(
            _recheck_store,
            req.top_n,
            req.webhook_url,
            req.email,
            req.fleet_pass_id,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except watchlist_svc.WatchlistError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/watchlist/status")
async def watchlist_status(req: WatchlistIdRequest):
    reg = _recheck_store.get_watchlist_reg(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    reg["deliveries"] = _recheck_store.deliveries_for(req.reg_id.strip())
    return reg


@app.post("/v1/watchlist/run")
async def watchlist_run(req: WatchlistIdRequest):
    """Evaluate one watchlist registration against the newest
    snapshot pair right now. A registration already at the newest
    snapshot answers no_new_snapshot and charges nothing."""
    reg = _recheck_store.get_watchlist_reg(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return await watchlist_svc.evaluate(
        _fetch_client(), _recheck_store, _index_store, reg
    )


# --- Index subscriptions ---------------------------------------------------------
# The standing form of POST /v1/index/changes: free to register,
# funded per delivered evaluation from a Fleet Pass at the paid
# route's own $0.03 price, evaluated once per new catalog snapshot
# by the watch ticker above (and on demand via /run).

class IndexSubRegisterRequest(BaseModel):
    resource_contains: str | None = Field(default=None, description="Only resources whose URL contains this string")
    pay_to: str | None = Field(default=None, description="Only resources paying this 0x address")
    service_name: str | None = Field(default=None, description="Only resources whose service name contains this string")
    network: str | None = Field(default=None, description="Only this network (e.g. eip155:8453)")
    catalogue: str | None = Field(default=None, description="v2 per-catalogue slice: catalogue(s) this subscription cares about, comma-separated (the Index holds cdp_bazaar; omit for all)")
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives diff pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    fleet_pass_id: str = Field(description="Fleet Pass funding each evaluation ($0.03 per delivered diff)")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default) or 'digest' with digest_interval 'hourly'|'daily'")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as payer_hint")


class IndexSubIdRequest(BaseModel):
    reg_id: str = Field(description="Registration id returned by POST /v1/index/subscribe")


@app.post("/v1/index/subscribe")
async def index_subscribe(req: IndexSubRegisterRequest, request: Request):
    """Register an Index subscription. Free to register; each
    delivered evaluation spends $0.03 from the named Fleet Pass —
    the listed price of one POST /v1/index/changes call."""
    try:
        return await indexsub_svc.register(
            _recheck_store,
            req.resource_contains,
            req.pay_to,
            req.service_name,
            req.network,
            req.webhook_url,
            req.email,
            req.fleet_pass_id,
            catalogue=req.catalogue,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except indexsub_svc.IndexSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


class AlertPackBuyRequest(BaseModel):
    target_kind: str = Field(description="'wallet' (a payTo address) or 'token' (a token contract address)")
    target: str = Field(description="The watched wallet or token contract address, 0x…")
    webhook_url: str | None = Field(default=None, description="Optional public http(s) URL that receives alert pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored only — the webhook and the balance read are the live channels)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a ?payer= deep link (or this field); recorded as the pack's payer_hint")


class AlertPackIdRequest(BaseModel):
    pack_id: str = Field(description="Pack id returned by POST /v1/alert-pack")


@app.post("/v1/alert-pack")
async def alert_pack_buy(req: AlertPackBuyRequest, request: Request):
    """Buy an Alert Pack ($0.10 = 10 change alerts on one watched
    wallet or token). Runs only after the x402 middleware has
    verified the payment; minting is idempotent on the payment's
    identity, so a re-presented payment returns the pack it
    already bought. Alerts are generated by the index-subscription
    evaluation machinery on each new catalog snapshot: the first
    evaluation is a silent baseline, each later change event in
    the pack's filtered diff consumes one alert, pushed to the
    webhook when one is registered and always recorded for the
    free balance read."""
    try:
        kind, target, webhook_url, email = await alertpacks_svc.validate_buy(
            req.target_kind, req.target, req.webhook_url, req.email
        )
    except alertpacks_svc.AlertPackError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pack cannot be minted safely"},
            status_code=502,
        )
    pack, created = _recheck_store.mint_alert_pack(
        payment_key,
        kind,
        target,
        webhook_url,
        email,
        alertpacks_svc.ALERTS_PER_PACK,
        alertpacks_svc.PACK_TTL_DAYS,
        payer_hint=_payer_of(request, req.payer),
    )
    return {
        **pack,
        "price_units": alertpacks_svc.PACK_PRICE_UNITS,
        "expiry_days": alertpacks_svc.PACK_TTL_DAYS,
        "note": (
            "Alerts are generated when new Verdict Index catalog "
            "snapshots land (about every 6 hours): the first "
            "evaluation sets a silent baseline, then each change "
            "event for this target consumes one alert from the "
            "pack — pushed to your webhook if you registered one, "
            "and always readable free at POST /v1/alert-pack/balance."
            + ("" if created else " This payment already minted this pack; returning it.")
        ),
    }


@app.post("/v1/alert-pack/balance")
async def alert_pack_balance(req: AlertPackIdRequest):
    """Free balance + alert-history read: alerts remaining, expiry,
    and every alert generated so far (the poll shape for buyers
    with no webhook). Spends nothing; an unknown pack is a 404."""
    pack = _recheck_store.get_alert_pack(req.pack_id.strip())
    if pack is None:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    pack["alerts"] = _recheck_store.alert_pack_alerts(req.pack_id.strip())
    return pack


@app.post("/v1/alert-pack/run")
async def alert_pack_run(req: AlertPackIdRequest):
    """Free: evaluate one alert pack against the newest snapshot
    pair right now (the snapshot loop runs the same evaluation
    when new snapshots land)."""
    pack = _recheck_store.get_alert_pack(req.pack_id.strip())
    if pack is None:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    return await alertpacks_svc.evaluate(
        _fetch_client(), _recheck_store, _index_store, pack
    )


# --- Watch Subscriptions (Next-20 Round 2 item 16) ----------------------------
# The subscription form of the fleet's three watch one-shots
# (LockSmith contract-watch / approval-watch, Token Verdict
# verdict-watch — services/watchsubs.py): pay once ($0.30 = 10
# checks at the $0.03 one-shot list price, prepaid and pass-exempt
# like the alert pack), and the watch ticker runs the sibling
# engine on the subscription's cadence through the fleet-internal
# paths, delivering ONLY changes — pushed to the webhook when one
# is registered and always recorded for the free status read.


class WatchSubBuyRequest(BaseModel):
    watch_kind: str = Field(description="'contract' (LockSmith contract-watch), 'approval' (LockSmith approval-watch) or 'verdict' (Token Verdict verdict-watch)")
    target: str = Field(description="The watched contract address (contract), wallet address (approval) or token contract address (verdict), 0x…")
    chain: str | None = Field(default=None, description="Verdict watches only: base (default) | ethereum | solana")
    interval_hours: int | None = Field(default=None, description="Check cadence in hours: 1–168, default 24")
    webhook_url: str | None = Field(default=None, description="Optional public http(s) URL that receives change-delta pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored only — the webhook and the status read are the live channels)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a ?payer= deep link (or this field); recorded as the subscription's payer_hint")


class WatchSubIdRequest(BaseModel):
    sub_id: str = Field(description="Subscription id returned by POST /v1/watch-subscription")


@app.post("/v1/watch-subscription")
async def watch_subscription_buy(req: WatchSubBuyRequest, request: Request):
    """Buy a Watch Subscription ($0.30 = 10 recurring checks of one
    contract / approval / verdict watch target). Runs only after
    the x402 middleware has verified the payment; minting is
    idempotent on the payment's identity, so a re-presented payment
    returns the subscription it already bought. The first check
    runs at subscribe time and establishes the engine baseline
    free; the watch ticker then runs one check per interval,
    consuming one credit per check and delivering only changes."""
    try:
        kind, target, chain, interval, webhook_url, email = (
            await watchsubs_svc.validate_buy(
                req.watch_kind,
                req.target,
                req.chain,
                req.interval_hours,
                req.webhook_url,
                req.email,
            )
        )
    except watchsubs_svc.WatchSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; subscription cannot be minted safely"},
            status_code=502,
        )
    sub, created = _recheck_store.mint_watch_sub(
        payment_key,
        kind,
        target,
        chain,
        webhook_url,
        email,
        watchsubs_svc.CHECKS_PER_SUB,
        interval,
        watchsubs_svc.SUB_TTL_DAYS,
        payer_hint=_payer_of(request, req.payer),
    )
    baseline = None
    if created:
        # First subscribe call establishes the baseline via the
        # engine. A failed baseline never fails the buy: the
        # subscription records baseline_pending and the ticker (or
        # a manual /run) retries it at the next interval.
        try:
            baseline = await watchsubs_svc.evaluate(
                _fetch_client(), _recheck_store, sub
            )
            if baseline.get("status") == "engine_failed":
                baseline = {"status": "baseline_pending", "error": baseline.get("error")}
        except Exception:  # noqa: BLE001 — baseline is retryable, the buy is not
            log.exception("watch subscription baseline failed for %s", sub["sub_id"])
            baseline = {"status": "baseline_pending"}
        sub = _recheck_store.get_watch_sub(sub["sub_id"]) or sub
    return {
        **sub,
        "price_units": watchsubs_svc.SUB_PRICE_UNITS,
        "check_price_units": watchsubs_svc.CHECK_PRICE_UNITS,
        "expiry_days": watchsubs_svc.SUB_TTL_DAYS,
        "baseline": baseline,
        "note": (
            "Recurring watch: one engine check per interval "
            f"({sub['interval_hours']}h) against the sibling stall's "
            "watch engine — the first check established the baseline "
            "free, each later check consumes one of the 10 prepaid "
            "checks (at the $0.03 one-shot list price), and only a "
            "CHANGED check is delivered: pushed to your webhook if "
            "you registered one, and always readable free at POST "
            "/v1/watch-subscription/status. Expires in 90 days."
            + ("" if created else " This payment already minted this subscription; returning it.")
        ),
    }


@app.post("/v1/watch-subscription/status")
async def watch_subscription_status(req: WatchSubIdRequest):
    """Free status + delivery-history read (the poll shape):
    checks remaining, expiry, schedule, and every recorded run —
    changed runs carry their delta, failed runs carry the error
    and no delta. Spends nothing; an unknown sub is a 404."""
    sub = _recheck_store.get_watch_sub(req.sub_id.strip())
    if sub is None:
        return JSONResponse({"error": "unknown sub_id"}, status_code=404)
    sub["deliveries"] = _recheck_store.watch_sub_deliveries(req.sub_id.strip())
    return sub


@app.post("/v1/watch-subscription/run")
async def watch_subscription_run(req: WatchSubIdRequest):
    """Free: run one check of this subscription against its engine
    right now (the watch ticker runs the same evaluation when the
    subscription comes due). Consumes one credit unless the run is
    the baseline or the engine fails."""
    sub = _recheck_store.get_watch_sub(req.sub_id.strip())
    if sub is None:
        return JSONResponse({"error": "unknown sub_id"}, status_code=404)
    return await watchsubs_svc.evaluate(_fetch_client(), _recheck_store, sub)


@app.post("/v1/watch-subscription/cancel")
async def watch_subscription_cancel(req: WatchSubIdRequest):
    """Cancel one subscription (terminal, index-subscription
    discipline): no further checks will run. The row is kept so
    /status can still report the cancelled state and the delivery
    history. Unused checks are not refunded."""
    sub = _recheck_store.cancel_watch_sub(req.sub_id.strip())
    if sub is None:
        return JSONResponse({"error": "unknown sub_id"}, status_code=404)
    sub["note"] = (
        "Cancelled: no further checks will run or consume credits. "
        "Cancellation is terminal — buy a new subscription to "
        "restart the watch."
    )
    return sub


@app.post("/v1/index/subscription/status")
async def index_subscription_status(req: IndexSubIdRequest):
    reg = _recheck_store.get_index_sub(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    reg["deliveries"] = _recheck_store.deliveries_for(req.reg_id.strip())
    return reg


@app.post("/v1/index/subscription/run")
async def index_subscription_run(req: IndexSubIdRequest):
    """Evaluate one subscription against the newest snapshot pair
    right now. A registration already at the newest snapshot answers
    no_new_snapshot and charges nothing."""
    reg = _recheck_store.get_index_sub(req.reg_id.strip())
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return await indexsub_svc.evaluate(
        _fetch_client(), _recheck_store, _index_store, reg
    )


# --- Index Subscription v2 management (Next-20 #7) ------------------------------
# Console-free management, free, authenticated by the registration
# id alone — the only credential v1 ever issued (an unguessable id,
# like a pack id). Pause/resume/cancel flip the same `active` flag
# the ticker honours; cancel is terminal.

@app.post("/v1/index/subscription/pause")
async def index_subscription_pause(req: IndexSubIdRequest):
    """Pause one subscription: no evaluations, no debits, watermark
    held. Resume picks the feed up from the held watermark."""
    try:
        return indexsub_svc.pause(_recheck_store, req.reg_id)
    except indexsub_svc.IndexSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/index/subscription/resume")
async def index_subscription_resume(req: IndexSubIdRequest):
    """Resume a paused subscription. A cancelled subscription
    cannot be resumed (409) — register a new one."""
    try:
        return indexsub_svc.resume(_recheck_store, req.reg_id)
    except indexsub_svc.IndexSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/index/subscription/cancel")
async def index_subscription_cancel(req: IndexSubIdRequest):
    """Cancel one subscription (terminal): no further evaluations
    or debits. The registration row is kept so /status can still
    report the cancelled state."""
    try:
        return indexsub_svc.cancel(_recheck_store, req.reg_id)
    except indexsub_svc.IndexSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


class IndexSubUpdateRequest(BaseModel):
    reg_id: str = Field(description="Registration id returned by POST /v1/index/subscribe")
    resource_contains: str | None = Field(default=None, description="New resource_contains filter (null clears it)")
    pay_to: str | None = Field(default=None, description="New pay_to filter (null clears it)")
    service_name: str | None = Field(default=None, description="New service_name filter (null clears it)")
    network: str | None = Field(default=None, description="New network filter (null clears it)")
    catalogue: str | None = Field(default=None, description="New per-catalogue slice, comma-separated (null = all catalogues)")
    webhook_url: str | None = Field(default=None, description="New webhook URL (null clears it)")
    email: str | None = Field(default=None, description="New contact email (null clears it)")
    delivery_mode: str | None = Field(default=None, description="New delivery shape (Next-20 #20): 'instant' or 'digest'")
    digest_interval: str | None = Field(default=None, description="New digest cadence: 'hourly' or 'daily'")


@app.post("/v1/index/subscription/update")
async def index_subscription_update(req: IndexSubUpdateRequest):
    """Update one subscription's filters: exactly the fields named
    in the request change (a named field set to null clears that
    filter); unnamed fields are untouched. Validation mirrors
    registration (pay_to must be an address, catalogue must be one
    the Index holds, webhook must pass the SSRF check)."""
    fields = {
        name: getattr(req, name)
        for name in (
            "resource_contains", "pay_to", "service_name", "network",
            "catalogue", "webhook_url", "email",
            "delivery_mode", "digest_interval",
        )
        if name in req.model_fields_set
    }
    try:
        return await indexsub_svc.update_filters(_recheck_store, req.reg_id, fields)
    except indexsub_svc.IndexSubError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


# --- Fleet Pass v2 -----------------------------------------------------------------
# The $20 working pass for agent frameworks: same ledger, same
# 90-day TTL, same debit-at-listed-prices rule as the $5 pass — a
# bigger prepaid denomination, nothing else changes. Minting is
# idempotent on the payment identity, like the $5 pass.

@app.post("/v1/fleet-pass-20")
async def fleet_pass_20_buy(request: Request):
    """Mint a $20 Fleet Pass. Runs only after the x402 middleware
    has verified the $20.00 payment; idempotent on payment identity."""
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pass cannot be minted safely"},
            status_code=502,
        )
    fleet_pass, created = _recheck_store.mint_pass(
        payment_key,
        fleetpass_svc.PASS_V2_PRICE_UNITS,
        fleetpass_svc.PASS_TTL_DAYS,
        payer_hint=_payer_of(request),
    )
    return {
        **fleet_pass,
        "expiry_days": fleetpass_svc.PASS_TTL_DAYS,
        "price_units": fleetpass_svc.PASS_V2_PRICE_UNITS,
        "note": (
            "The $20 Fleet Pass: a prepaid balance for agent "
            "frameworks, spent with the X-Fleet-Pass header on any "
            "fleet route; each call debits that route's listed "
            "price. There are no holder discounts — passes debit at "
            "listed prices, exactly like the $5 pass. Read the "
            "balance and debit history free at POST /v1/fleet-pass/balance."
            + ("" if created else " This payment already minted this pass; returning it.")
        ),
    }


# --- Fleet Check ------------------------------------------------------------------
# Whole-fleet health sweeps for stall owners: the one-shot is a paid
# route; the pack is the standing form (paid mint, free run/status,
# pack id as the credential) mirroring the recheck pack. Sweeps probe
# the buyer's routes UNPAID — the checker never pays a route it
# checks. Automatic sweeps ride the watch ticker below.

class FleetCheckRequest(BaseModel):
    resources: list[str] | None = Field(
        default=None,
        description="Resource URLs to probe (max 40 across the whole sweep)",
    )
    origins: list[str] | None = Field(
        default=None,
        description="Origins whose /.well-known/x402 priced resources join the sweep (max 10)",
    )


class FleetCheckFreeRequest(BaseModel):
    wallet: str = Field(description="Your EVM wallet address — one free sweep per wallet, ever")
    resources: list[str] | None = Field(
        default=None,
        description="Resource URLs to probe (max 40 across the whole sweep)",
    )
    origins: list[str] | None = Field(
        default=None,
        description="Origins whose /.well-known/x402 priced resources join the sweep (max 10)",
    )


@app.post("/v1/fleet-check/free")
async def fleet_check_free(req: FleetCheckFreeRequest, request: Request):
    """Free first Fleet Check: one sweep per wallet, ever. NOT a
    priced route — absent from PRICE_UNITS and discovery, like the
    free probe. The claim is persistent in the watch store, so a
    restart does not mint a second freebie; a second call from the
    same wallet gets an honest 402 pointing at the paid route.
    Wallet is self-declared — the same trust level as the probe's
    per-IP brake, with the probe limiter reused as a second brake.
    A sweep that fails inside our machinery releases the claim."""
    client_ip = request.client.host if request.client else "unknown"
    if not probe_svc.RATE_LIMITER.allow(
        client_ip, probe_svc.batch_rate_limit_per_min()
    ):
        return JSONResponse(
            {"error": "rate limit: at most 3 free sweeps per minute from one address"},
            status_code=429,
        )
    try:
        return await fleetcheck_svc.free_sweep(
            _fetch_client(), _recheck_store, req.wallet, req.resources, req.origins
        )
    except fleetcheck_svc.FreeSweepError as e:
        body: dict = {"error": e.message, "code": e.code}
        if e.code == "free_call_used":
            body["paid_route"] = "POST /v1/fleet-check"
            body["price"] = "$0.03 per sweep"
        return JSONResponse(body, status_code=e.http_status)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    except Exception:  # noqa: BLE001 — our failure, stated as ours
        log.exception("free fleet check failed to run")
        return JSONResponse(
            {"error": "free sweep failed to run — your free call was not spent"},
            status_code=502,
        )


class FleetCheckPackBuyRequest(BaseModel):
    resources: list[str] | None = Field(
        default=None,
        description="Resource URLs in this pack's FIXED fleet definition (max 40)",
    )
    origins: list[str] | None = Field(
        default=None,
        description="Origins in this pack's FIXED fleet definition (max 10)",
    )
    webhook_url: str | None = Field(
        default=None,
        description="Public http(s) URL that receives new-failure / recovery pushes",
    )
    email: str | None = Field(
        default=None,
        description="Optional contact email (stored; webhook is the live channel)",
    )
    heartbeat: bool = Field(
        default=False,
        description="Also POST a heartbeat to the webhook on sweeps with no changes",
    )
    interval_s: int | None = Field(
        default=None, ge=300, le=86400,
        description="Seconds between automatic sweeps (300–86400, default 3600)",
    )


class FleetCheckPackIdRequest(BaseModel):
    pack_id: str = Field(description="Pack id returned by POST /v1/fleet-check/pack")


@app.post("/v1/fleet-check")
async def fleet_check(req: FleetCheckRequest):
    """One paid sweep of the buyer's fleet. Invalid definitions
    (empty, oversized, non-public targets) are refused 422 before
    anything is probed — and a refusal never settles. A sweep whose
    table is full of DOWN rows still delivered: the table is the
    product."""

    async def go():
        definition = await fleetcheck_svc.validate_definition(
            req.resources, req.origins
        )
        return await fleetcheck_svc.sweep(_fetch_client(), definition)

    return await _run(go)


@app.post("/v1/fleet-check/pack")
async def fleet_check_pack_buy(
    req: FleetCheckPackBuyRequest, request: Request
):
    """Mint a Fleet Check pack. Runs only after the x402 middleware
    has verified the $0.10 payment; minting is idempotent on the
    payment's identity, like every prepaid product on the row. The
    fleet definition is validated (SSRF included) BEFORE minting —
    a refused definition mints nothing."""
    try:
        definition = await fleetcheck_svc.validate_definition(
            req.resources, req.origins, req.webhook_url
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    payment_key = _payment_key(request)
    if payment_key is None:
        return JSONResponse(
            {"error": "payment identity unavailable; pack cannot be minted safely"},
            status_code=502,
        )
    pack, created = _recheck_store.mint_fleet_check_pack(
        payment_key,
        definition,
        req.webhook_url.strip() if req.webhook_url else None,
        req.email.strip() if req.email else None,
        bool(req.heartbeat),
        req.interval_s or fleetcheck_svc.DEFAULT_INTERVAL_S,
    )
    return {
        **pack,
        "expiry_days": fleetcheck_svc.PACK_TTL_DAYS,
        "price_units": fleetcheck_svc.PACK_PRICE_UNITS,
        "note": (
            "Sweeps of this fixed fleet definition run automatically "
            "on the pack interval and on demand via POST "
            "/v1/fleet-check/run — one credit per sweep, never per "
            "route. Read the latest table free at POST "
            "/v1/fleet-check/status."
            + ("" if created else " This payment already minted this pack; returning it.")
        ),
    }


@app.post("/v1/fleet-check/run")
async def fleet_check_run(req: FleetCheckPackIdRequest):
    """Run one sweep for a pack right now, spending one sweep
    credit (the watch ticker runs the same code when a pack comes
    due). Funding refusals are the pack refusal matrix: unknown
    404, expired 410, exhausted 402."""
    pack = _recheck_store.get_fleet_check_pack(req.pack_id.strip())
    if pack is None:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    try:
        return await fleetcheck_svc.run_pack_sweep(
            _fetch_client(), _recheck_store, pack
        )
    except recheck_svc.PackError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code, "pack_id": pack["pack_id"]},
            status_code=e.http_status,
        )


@app.post("/v1/fleet-check/status")
async def fleet_check_status(req: FleetCheckPackIdRequest):
    """Free read: the pack (definition, credits, expiry) plus its
    latest sweep table, that sweep's diff, and any webhook delivery
    record. Spends nothing."""
    pack = _recheck_store.get_fleet_check_pack(req.pack_id.strip())
    if pack is None:
        return JSONResponse({"error": "unknown pack_id"}, status_code=404)
    pack["latest_run"] = _recheck_store.latest_fleet_check_run(
        req.pack_id.strip()
    )
    # Framework Pack packaging (Item 13): the pack view already
    # carries its `renewal` terms (derived in the store from the
    # FLEET_CHECK_PACK_* constants); the latest sweep's verdicts are
    # also served as framework run-log entries. A pack that has
    # never run has an empty log — never a fabricated one.
    latest = pack["latest_run"] or {}
    pack["framework_log"] = fleetcheck_svc.framework_log_for_rows(
        latest.get("resources"), latest.get("checked_at")
    )
    pack["deliveries"] = _recheck_store.deliveries_for(req.pack_id.strip())
    return pack


# --- One-link probe (free) -------------------------------------------------------
# The public checker page's backend (services/probe.py): ONE route
# URL or origin in, Fleet Check's own classification out. Free and
# absent from PRICE_UNITS / discovery — the priced count does not
# move. Abuse brakes: the per-IP rate limiter in probe.py, the SSRF
# guard inside definition validation, and the probe timeout.

class ProbeRequest(BaseModel):
    url: str = Field(description="One x402 route URL, or one stall origin to expand from its /.well-known/x402")


@app.post("/v1/probe")
async def probe(req: ProbeRequest, request: Request):
    """Probe one route (or origin) unpaid and classify it with
    Fleet Check's machinery. Refused targets (non-http(s),
    private/loopback) are a 422 before anything is probed; a probe
    that cannot run at all on our side is a 502, never dressed up
    as a verdict on the target."""
    client_ip = request.client.host if request.client else "unknown"
    if not probe_svc.RATE_LIMITER.allow(
        client_ip, probe_svc.rate_limit_per_min()
    ):
        return JSONResponse(
            {"error": "rate limit: at most 10 probes per minute from one address"},
            status_code=429,
        )
    url = (req.url or "").strip()
    if not url:
        return JSONResponse({"error": "url is required"}, status_code=422)
    try:
        return await probe_svc.probe_one(_fetch_client(), url)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    except Exception:  # noqa: BLE001 — our failure, stated as ours
        log.exception("probe failed to run for %s", url)
        return JSONResponse(
            {"error": "probe failed to run — this says nothing about the target"},
            status_code=502,
        )


class ProbeBatchRequest(BaseModel):
    urls: list[str] = Field(description="Up to 10 x402 route URLs or stall origins to probe in one report")


@app.post("/v1/probe/batch")
async def probe_batch(req: ProbeBatchRequest, request: Request):
    """Batch form of the free one-link probe: up to 10 URLs in, one
    combined report out, every row classified by the same Fleet
    Check machinery. Free and unpriced, like /v1/probe; the per-IP
    limit is tighter because one batch costs up to 10 probes. An
    empty or oversized batch is a 422 before anything is probed;
    individual refused targets are rows in the report, not a
    failed batch."""
    client_ip = request.client.host if request.client else "unknown"
    if not probe_svc.RATE_LIMITER.allow(
        client_ip, probe_svc.batch_rate_limit_per_min()
    ):
        return JSONResponse(
            {"error": "rate limit: at most 3 batches per minute from one address"},
            status_code=429,
        )
    try:
        return await probe_svc.probe_many(_fetch_client(), req.urls)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    except Exception:  # noqa: BLE001 — our failure, stated as ours
        log.exception("probe batch failed to run")
        return JSONResponse(
            {"error": "probe batch failed to run — this says nothing about the targets"},
            status_code=502,
        )


# --- Stall claim flow (free) ------------------------------------------------------
# An operator proves control of a stall origin — EIP-191 signature
# by the payTo its own discovery doc publishes, or a token file
# under its /.well-known/ — and only then reads that origin's
# patrol defect history (services/claims.py). Free and absent from
# PRICE_UNITS / discovery — the priced route count does not move.
# Abuse brakes: the per-IP rate limiter in claims.py, and the SSRF
# discipline on every fetch verify makes of the claimed origin.

class ClaimStartRequest(BaseModel):
    origin: str = Field(description="The stall origin to claim, e.g. https://stall.example.com")


class ClaimVerifyRequest(BaseModel):
    origin: str = Field(description="The stall origin named at claim start")
    method: str = Field(description="'sign-message' or 'file'")
    signature: str | None = Field(
        default=None,
        description="EIP-191 signature over the challenge message (sign-message method only)",
    )


def _claim_rate_limited(request: Request) -> JSONResponse | None:
    client_ip = request.client.host if request.client else "unknown"
    if not claims_svc.RATE_LIMITER.allow(
        f"{request.url.path}:{client_ip}", claims_svc.rate_limit_per_min()
    ):
        return JSONResponse(
            {"error": "rate limit: too many claim attempts from one address"},
            status_code=429,
        )
    return None


@app.post("/v1/claim/start")
async def claim_start(req: ClaimStartRequest, request: Request):
    """Issue a claim challenge for one origin: a single-use token
    (≤1h) with both proof options — the exact EIP-191 message to
    sign with the origin's published payTo wallet, and the
    /.well-known/claim-<token> file to serve."""
    limited = _claim_rate_limited(request)
    if limited is not None:
        return limited
    try:
        return claims_svc.start_claim(_recheck_store, req.origin)
    except claims_svc.ClaimError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )


def _session_token_from(request: Request) -> str:
    """The claim session token, from the X-Claim-Session header, an
    Authorization: Bearer header, or the session_token query
    parameter — the three carriers the claim page uses."""
    token = (request.headers.get("x-claim-session") or "").strip()
    if not token:
        auth = (request.headers.get("authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    if not token:
        token = (request.query_params.get("session_token") or "").strip()
    return token


@app.post("/v1/claim/verify")
async def claim_verify(req: ClaimVerifyRequest, request: Request):
    """Verify one proof against the origin's active challenge. On
    success the challenge is consumed, the origin is marked claimed
    in the WatchStore, and a session token bound to that origin is
    returned. Every failure is a clean 4xx and consumes nothing.
    A successful claim also mints the origin's hosted inbox (see
    /v1/hosted-inbox below) and returns its kit block."""
    limited = _claim_rate_limited(request)
    if limited is not None:
        return limited
    try:
        result = await claims_svc.verify_claim(
            _fetch_client(),
            _recheck_store,
            req.origin,
            req.method,
            req.signature,
        )
    except claims_svc.ClaimError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    result["hosted_inbox"] = hosted_svc.inbox_block(
        _recheck_store, result["origin"], _public_base(request)
    )
    return result


@app.get("/v1/claim/status")
async def claim_status(request: Request, origin: str = ""):
    """One origin's patrol defect history + Managed Loop enrollment
    offer. Answers ONLY to a claim session token issued for the
    origin named in the query (X-Claim-Session header, an
    Authorization: Bearer header, or the session_token query
    parameter): no session 401, unknown/expired session 401, a
    session for a different origin 403 — and nothing about the
    origin is disclosed on any refusal path."""
    try:
        status = claims_svc.claim_status(
            _recheck_store, origin, _session_token_from(request)
        )
    except claims_svc.ClaimError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    status["hosted_inbox"] = hosted_svc.inbox_block(
        _recheck_store, status["origin"], _public_base(request)
    )
    return status


# --- Hosted inboxes (free) ----------------------------------------------------------
# The mailbox relay for claimed origins (services/hosted_inbox.py,
# spec §8): POST /v1/hosted-inbox/<origin-key> accepts spec-valid
# signed knocks for a CLAIMED origin with exactly the fleet inbox's
# discipline (malformed 400, forged 403, unclaimed 404); the owner
# reads the mail and configures webhook/email relays through the
# claim session. Free and absent from PRICE_UNITS / discovery.

class HostedInboxConfigRequest(BaseModel):
    origin: str = Field(description="The claimed origin whose mailbox to configure")
    webhook_url: str | None = Field(default=None, description="Webhook target (public https) or null to clear")
    webhook_enabled: bool | None = Field(default=None, description="Enable/disable webhook relay")
    email: str | None = Field(default=None, description="Relay email address or null to clear")
    email_enabled: bool | None = Field(default=None, description="Enable/disable email relay (relay itself is deployment-gated)")


async def _run_hosted_deliveries(origin: str) -> None:
    """Background relay pass after a knock is stored. Delivery
    outcomes land on the delivery rows; a relay fault is recorded
    there and never fails the knock that triggered it."""
    try:
        await hosted_svc.process_deliveries(
            _fetch_client(), _recheck_store, origin
        )
    except Exception as exc:  # noqa: BLE001 - background relay, rows carry the evidence
        print(
            f"hosted-inbox delivery pass for {origin} raised: "
            f"{type(exc).__name__}: {exc}",
            file=sys.stderr,
        )


@app.post("/v1/hosted-inbox/{origin_key}")
async def hosted_inbox_receive(
    origin_key: str, request: Request, background: BackgroundTasks
):
    """Receive one knock at a claimed origin's hosted address. The
    knock's stall must be the origin the address was minted for;
    opt-outs signed by the origin's published payTo bind here
    exactly as they do at a self-hosted inbox."""
    try:
        raw = await request.body()
        message = json.loads(raw) if raw else None
    except (ValueError, UnicodeDecodeError):
        return JSONResponse(
            {"ok": False, "error": "body_not_json",
             "detail": "the knock must be a JSON object"},
            status_code=400,
        )
    try:
        result = await hosted_svc.receive_knock(
            _fetch_client(), _recheck_store, origin_key, message
        )
    except hosted_svc.HostedError as e:
        return JSONResponse(e.body(), status_code=e.http_status)
    if result.get("stored"):
        background.add_task(_run_hosted_deliveries, result["stall"])
    return result


@app.get("/v1/claim/inbox")
async def claim_inbox(request: Request, origin: str = ""):
    """The owner's mailbox read: hosted-inbox kit block, stored
    knocks, and the relay delivery log — behind the same claim
    session gate as /v1/claim/status."""
    try:
        return hosted_svc.owner_inbox(
            _recheck_store,
            origin,
            _session_token_from(request),
            _public_base(request),
        )
    except claims_svc.ClaimError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    except hosted_svc.HostedError as e:
        return JSONResponse(e.body(), status_code=e.http_status)


@app.post("/v1/claim/inbox/config")
async def claim_inbox_config(req: HostedInboxConfigRequest, request: Request):
    """Configure a claimed origin's mailbox relays (webhook URL /
    email address) under its claim session. Only fields the caller
    actually sent are applied; an explicit null clears that field."""
    body = {
        name: getattr(req, name)
        for name in req.model_fields_set
        if name != "origin"
    }
    try:
        result = await hosted_svc.update_config(
            _recheck_store,
            req.origin,
            _session_token_from(request),
            body,
        )
    except claims_svc.ClaimError as e:
        return JSONResponse(
            {"error": e.message, "code": e.code}, status_code=e.http_status
        )
    except hosted_svc.HostedError as e:
        return JSONResponse(e.body(), status_code=e.http_status)
    result["hosted_inbox"] = hosted_svc.inbox_block(
        _recheck_store, result["origin"], _public_base(request)
    )
    return result


@app.post("/v1/internal/claims-history")
async def internal_claims_history(request: Request):
    """Fleet-internal upload of the claims history snapshot (the
    patrol census document the claim status read serves when no
    CLAIM_HISTORY_PATH file is configured on this deployment).
    Secret-gated exactly like /v1/internal/nudges: no secret
    configured on the service, no endpoint (404); wrong secret,
    403. The document is stored verbatim and replaces the last."""
    secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    if not secret:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    provided = request.headers.get("x-fleet-internal-secret", "")
    if not hmac.compare_digest(provided, secret):
        return JSONResponse(
            {"detail": "fleet internal secret required"}, status_code=403
        )
    try:
        raw = await request.body()
        doc = json.loads(raw) if raw else None
    except (ValueError, UnicodeDecodeError):
        return JSONResponse(
            {"detail": "body must be JSON"}, status_code=400
        )
    if not isinstance(doc, dict) or not any(
        key in doc for key in ("origins", "open_defects", "entries")
    ):
        return JSONResponse(
            {
                "detail": "document must carry origins, open_defects "
                "or entries"
            },
            status_code=400,
        )
    meta = _recheck_store.save_claims_history_snapshot(doc)
    origins: set[str] = set()
    rows = 0
    if isinstance(doc.get("origins"), dict):
        for origin, entry in doc["origins"].items():
            origins.add(str(origin))
            if isinstance(entry, dict):
                rows += len(entry.get("defects") or [])
    if isinstance(doc.get("open_defects"), dict):
        for key, defect in doc["open_defects"].items():
            origins.add(str(key).split("|", 1)[0])
            if isinstance(defect, dict):
                rows += 1
    if isinstance(doc.get("entries"), list):
        for entry in doc["entries"]:
            if isinstance(entry, dict):
                for origin in entry.get("origins") or []:
                    origins.add(str(origin))
                rows += len(entry.get("defects") or [])
    return {
        "ok": True,
        **meta,
        "origins": len(origins),
        "defect_rows": rows,
    }


# --- Recheck watch mutations (baseline pins/imports, change webhooks) ------------
# Mutations on a watch's state, gated by the fleet-internal secret
# exactly like /v1/internal/claims-history: secret unset = 404,
# wrong secret = 403. Why not claim sessions: those bind to a
# CLAIMED ORIGIN; a Recheck watch (watch_id + URL) has no owner
# session in the existing model, so the internal secret is the only
# existing credential that can authorize watch-level mutation
# without inventing a new auth system. Reads stay public (the feed
# already publishes the same records); only writes are gated.

def _internal_gate(request: Request) -> JSONResponse | None:
    secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    if not secret:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    provided = request.headers.get("x-fleet-internal-secret", "")
    if not hmac.compare_digest(provided, secret):
        return JSONResponse(
            {"detail": "fleet internal secret required"}, status_code=403
        )
    return None


def _watch_key_of(watch_id: str | None, url: str) -> str:
    wid = (watch_id or "").strip() or recheck_svc.default_watch_id(url.strip())
    return f"{wid}\n{url.strip()}"


class BaselinePinRequest(BaseModel):
    watch_id: str | None = Field(default=None, description="Watch id; defaults to the URL's implicit watch")
    url: str = Field(description="The watch's target URL")
    seq: int = Field(description="History seq of the snapshot to pin as the baseline")


class BaselineUnpinRequest(BaseModel):
    watch_id: str | None = None
    url: str


class BaselineImportRequest(BaseModel):
    watch_id: str | None = None
    url: str
    kind: str = Field(description="'x402' or 'web'")
    current: dict = Field(description="The snapshot's fingerprint, in the shape Recheck stores")
    checked_at: str = Field(description="ISO timestamp the snapshot claims")
    source: str = Field(description="Where this snapshot came from (provenance, stored verbatim)")
    schema_: dict | None = Field(
        default=None,
        alias="schema",
        description="For x402 snapshots claiming a schema_hash: the raw output schema; it must hash to the claimed schema_hash or the import is refused",
    )


class ChangeWebhookRequest(BaseModel):
    watch_id: str | None = None
    url: str
    webhook_url: str = Field(description="Public https URL; SSRF-checked before storing")
    secret: str = Field(description="HMAC-SHA256 key for X-Recheck-Signature")
    enabled: bool = True


@app.post("/v1/internal/recheck/baseline/pin")
async def internal_baseline_pin(req: BaselinePinRequest, request: Request):
    """Pin one recorded history snapshot as the watch's baseline:
    while pinned, recheck() diffs against the pinned fingerprint
    instead of the latest state. The pin must name a record that
    belongs to this watch."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    key = _watch_key_of(req.watch_id, req.url)
    envelope = _recheck_store.pin_baseline(key, req.seq, source="internal-pin")
    if envelope is None:
        return JSONResponse(
            {"error": "no history record with that seq for this watch"},
            status_code=404,
        )
    return {"ok": True, "watch_key": key, "pin": _recheck_store.get_pin(key)}


@app.post("/v1/internal/recheck/baseline/unpin")
async def internal_baseline_unpin(req: BaselineUnpinRequest, request: Request):
    if (gate := _internal_gate(request)) is not None:
        return gate
    key = _watch_key_of(req.watch_id, req.url)
    removed = _recheck_store.unpin_baseline(key)
    return {"ok": True, "watch_key": key, "was_pinned": removed}


@app.post("/v1/internal/recheck/baseline/import")
async def internal_baseline_import(req: BaselineImportRequest, request: Request):
    """Import an external snapshot as a watch's baseline. The
    snapshot is validated by recomputation BEFORE anything is
    stored (services/recheck.py validate_imported_snapshot): an
    x402 snapshot claiming a schema_hash must carry the raw schema
    and the schema must hash to the claim — a forged import is a
    loud 422 and stores nothing. What lands carries its provenance
    (imported=true, source, imported_at)."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    try:
        recheck_svc.validate_imported_snapshot(
            req.kind, req.current, req.schema_
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    key = _watch_key_of(req.watch_id, req.url)
    envelope = _recheck_store.import_baseline(
        key, req.kind, req.current, req.checked_at, req.source.strip() or "unspecified"
    )
    return {"ok": True, "watch_key": key, "record": envelope}


@app.post("/v1/internal/recheck/webhooks")
async def internal_change_webhook(req: ChangeWebhookRequest, request: Request):
    """Configure a watch's change webhook. The target must be a
    public https URL under the fleet's SSRF discipline — checked
    before storing and again at send time. On every CHANGED result
    for the watch, the recorded event is POSTed signed with
    HMAC-SHA256 (X-Recheck-Signature) over the raw body; deliveries
    retry bounded, record every attempt, and dead-letter readably.
    The secret is never echoed back."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    webhook_url = req.webhook_url.strip()
    if not webhook_url.startswith("https://"):
        return JSONResponse(
            {"error": "webhook_url must be an https URL"}, status_code=422
        )
    try:
        await asyncio.to_thread(fetch_svc.ssrf_check, webhook_url)
    except ValueError as e:
        return JSONResponse(
            {"error": f"webhook_url refused by the SSRF guard: {e}"},
            status_code=422,
        )
    if not req.secret.strip():
        return JSONResponse(
            {"error": "secret is required"}, status_code=422
        )
    key = _watch_key_of(req.watch_id, req.url)
    _recheck_store.set_change_webhook(
        key, webhook_url, req.secret, req.enabled
    )
    return {
        "ok": True,
        "watch_key": key,
        "webhook_url": webhook_url,
        "enabled": req.enabled,
    }


@app.get("/v1/internal/recheck/webhooks/deliveries")
async def internal_change_deliveries(request: Request):
    """Authenticated read of change-webhook deliveries (status,
    attempts, last error, full payload) — where a dead_letter is
    found and diagnosed. Optional ?watch_id= + ?url= scope it to
    one watch."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    params = request.query_params
    key = None
    if params.get("url"):
        key = _watch_key_of(params.get("watch_id"), params["url"])
    try:
        limit = int(params.get("limit", 50))
    except ValueError:
        return JSONResponse(
            {"error": "limit must be an integer"}, status_code=422
        )
    deliveries = _recheck_store.list_change_deliveries(key, limit)
    return {"count": len(deliveries), "deliveries": deliveries}


class HookSubRegisterRequest(BaseModel):
    callback_url: str = Field(description="Public https URL that receives signed change events")
    secret: str = Field(description="Your secret: management credential AND the HMAC-SHA256 key deliveries are signed with (16+ chars; never echoed back)")
    url: str | None = Field(default=None, description="Optional filter: only this exact resource URL's changes")
    origin: str | None = Field(default=None, description="Optional filter: only changes under this origin (https://host); ignored when url is set — send one or neither")
    pack_id: str | None = Field(default=None, description="Funding credential (exactly one of pack_id / fleet_pass_id required): a Recheck pack — must be live with credits left, and the subscription's url filter must exactly equal the pack's URL")
    fleet_pass_id: str | None = Field(default=None, description="Funding credential (exactly one of pack_id / fleet_pass_id required): a Fleet Pass — must be live with balance for at least one Recheck check ($0.005)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as the subscription's payer_hint")


class HookSubSecretRequest(BaseModel):
    secret: str = Field(description="The secret the subscriptions were registered with")


class HookSubDeleteRequest(BaseModel):
    secret: str = Field(description="The secret the subscription was registered with")
    sub_id: str = Field(description="The subscription id to remove")


class HookSubDeliveriesRequest(BaseModel):
    secret: str = Field(description="The secret the subscriptions were registered with")
    sub_id: str | None = Field(default=None, description="Optional: one subscription's deliveries only")
    limit: int | None = Field(default=None, description="Max deliveries to return (default 50, cap 500)")


@app.post("/v1/recheck/webhooks")
async def hooksub_register(req: HookSubRegisterRequest, request: Request):
    """Self-serve Recheck change webhook: register a callback for
    CHANGED events — feed-wide, one resource URL, or one origin.
    No operator gate; registration is pack/pass-gated: exactly one
    funding credential (a live Recheck pack_id, or a fleet_pass_id
    with balance for at least one Recheck check) is required, and
    a pack-funded subscription must filter to exactly the pack's
    URL. The checks that produce events are funded by their
    callers as before — deliveries themselves are not debited, and
    registration is not debited either; the credential is the gate
    and is re-validated at fan-out (a lapsed credential disables
    the subscription). The callback is SSRF-checked before storing
    and again at send time, deliveries are HMAC-SHA256 signed with
    your secret and ride the same bounded retry / dead-letter
    pipeline as the fleet's own watch webhooks. Abuse caps live in
    services/hooksubs.py."""
    try:
        view = await hooksubs_svc.register(
            _recheck_store,
            req.callback_url,
            req.secret,
            req.url,
            req.origin,
            pack_id=req.pack_id,
            fleet_pass_id=req.fleet_pass_id,
            payer=_payer_of(request, req.payer),
        )
    except hooksubs_svc.SubsError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    return {"subscription": view}


@app.post("/v1/recheck/webhooks/list")
async def hooksub_list(req: HookSubSecretRequest):
    subs = hooksubs_svc.list_subs(_recheck_store, req.secret)
    return {"count": len(subs), "subscriptions": subs}


@app.post("/v1/recheck/webhooks/delete")
async def hooksub_delete(req: HookSubDeleteRequest):
    removed = hooksubs_svc.delete_sub(_recheck_store, req.secret, req.sub_id)
    if not removed:
        return JSONResponse(
            {"error": "unknown subscription for this secret"}, status_code=404
        )
    return {"ok": True, "removed": req.sub_id.strip()}


@app.post("/v1/recheck/webhooks/deliveries")
async def hooksub_deliveries(req: HookSubDeliveriesRequest):
    try:
        rows = hooksubs_svc.deliveries(
            _recheck_store, req.secret, req.sub_id, req.limit or 50
        )
    except hooksubs_svc.SubsError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    return {"count": len(rows), "deliveries": rows}


class CorrectionRequest(BaseModel):
    record_id: str | None = Field(default=None, description="The record to correct, by record_id…")
    seq: int | None = Field(default=None, description="…or by feed seq (record_id wins when both are sent)")
    reason: str = Field(description="Why this correction exists (stored verbatim, served publicly)")
    corrected_fields: dict = Field(description="Object of field -> corrected value; the original record is NOT modified")
    source: str | None = Field(default=None, description="Where the correction came from (provenance)")


@app.post("/v1/internal/recheck/corrections")
async def internal_recheck_correction(req: CorrectionRequest, request: Request):
    """Append a correction to a history record (improvement 10).
    Internal-secret gated like every watch mutation here. The
    original record is never mutated — the correction is its own
    row, linked to the record_id + record_hash it amends, served
    publicly at GET /v1/recheck/corrections and surfaced beside the
    record in the feed, history, and timeline. The feed hash chain
    covers records as recorded and stays verifiable; corrections
    live outside it by design."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    if not req.reason.strip():
        return JSONResponse({"error": "reason is required"}, status_code=422)
    if not req.corrected_fields:
        return JSONResponse(
            {"error": "corrected_fields must name at least one field"},
            status_code=422,
        )
    ref: str | int | None = req.record_id or req.seq
    if ref is None:
        return JSONResponse(
            {"error": "record_id or seq is required"}, status_code=422
        )
    correction = _recheck_store.add_correction(
        ref, req.reason.strip(), req.corrected_fields,
        (req.source or "").strip() or None,
    )
    if correction is None:
        return JSONResponse({"error": "unknown record"}, status_code=404)
    return {"ok": True, "correction": correction}


class SandboxMutateRequest(BaseModel):
    op: str = Field(description="set_price | flip_schema_type | add_required | remove_required | set_payto | reset")
    amount: str | None = Field(default=None, description="set_price: new amount in base units")
    field: str | None = Field(default=None, description="flip_schema_type / add_required / remove_required: schema field name")
    pay_to: str | None = Field(default=None, description="set_payto: the new payTo address (operator-set, fleet-controlled)")


@app.post("/v1/internal/sandbox/mutate")
async def internal_sandbox_mutate(req: SandboxMutateRequest, request: Request):
    """Mutate the sandbox fixture's terms (improvement 7).
    Internal-secret gated; a refused mutation is a loud 422 and
    stores nothing. The sandbox is a test fixture — see
    GET /v1/sandbox/x402 — and this endpoint is the only way its
    terms move."""
    if (gate := _internal_gate(request)) is not None:
        return gate
    params = {
        "amount": req.amount,
        "field": req.field,
        "pay_to": req.pay_to,
    }
    try:
        view = sandbox_svc.apply_mutation(
            _recheck_store, req.op.strip(), params, settings.pay_to
        )
    except ValueError as e:
        return JSONResponse({"error": str(e)}, status_code=422)
    return {"ok": True, "op": req.op.strip(), "sandbox": view}


# --- Human payment rail (internal mint) -------------------------------------------
# A buyer who cannot pay via x402 sends exactly $0.10 USDC on Base
# directly to the payTo wallet; the payment-rail watcher
# (fleet-checker/payment_rail.py) detects the transfer and calls
# this endpoint. Fleet-internal secret gate, mirroring
# /v1/internal/nudges exactly: secret unset = 404, wrong = 403.
# The endpoint verifies the payment ON-CHAIN (receipt + USDC
# Transfer log: to payTo, from buyer_wallet, exactly $0.10) before
# minting, and a tx hash may mint exactly once, ever — consumed
# hashes persist in the WatchStore beside the packs.

class HumanRailMintRequest(BaseModel):
    buyer_wallet: str = Field(description="Wallet that sent the $0.10 USDC payment, 0x…")
    tx_hash: str = Field(description="Base transaction hash of the payment, 0x… (66 chars)")
    definition: dict | None = Field(
        default=None,
        description=(
            "Optional fleet definition {resources, origins} for the pack; "
            "defaults to an empty definition the buyer configures later"
        ),
    )


@app.post("/v1/internal/fleet-check/pack/mint")
async def internal_fleet_check_pack_mint(
    req: HumanRailMintRequest, request: Request
):
    secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    if not secret:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    presented = request.headers.get("x-fleet-internal-secret", "")
    if not hmac.compare_digest(presented, secret):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    buyer = (req.buyer_wallet or "").strip()
    tx_hash = (req.tx_hash or "").strip()
    if not is_address(buyer):
        return JSONResponse(
            {"error": "buyer_wallet must be a 0x EVM address"}, status_code=422
        )
    if not is_tx_hash(tx_hash):
        return JSONResponse(
            {"error": "tx_hash must be a 0x transaction hash"}, status_code=422
        )
    if _recheck_store.is_tx_consumed(tx_hash):
        return JSONResponse(
            {"error": "this transaction already minted a pack", "code": "tx_consumed"},
            status_code=409,
        )
    # Definition: default empty (buyer configures origins later);
    # when one is supplied it must be a {resources, origins} object
    # of string lists — stored verbatim, capped like a normal pack.
    definition: dict = {"resources": [], "origins": []}
    if req.definition is not None:
        if not isinstance(req.definition, dict):
            return JSONResponse(
                {"error": "definition must be an object"}, status_code=422
            )
        resources = req.definition.get("resources") or []
        origins = req.definition.get("origins") or []
        if not all(
            isinstance(v, list) and all(isinstance(x, str) for x in v)
            for v in (resources, origins)
        ):
            return JSONResponse(
                {"error": "definition resources/origins must be string lists"},
                status_code=422,
            )
        if len(resources) > fleetcheck_svc.MAX_RESOURCES or len(origins) > fleetcheck_svc.MAX_ORIGINS:
            return JSONResponse(
                {"error": "definition exceeds Fleet Check pack limits"},
                status_code=422,
            )
        definition = {"resources": list(resources), "origins": list(origins)}
    client, rpc, _scout = _clients()
    try:
        async with client:
            await paymentrail_svc.verify_usdc_payment(
                rpc,
                tx_hash=tx_hash,
                buyer_wallet=buyer,
                pay_to=settings.pay_to,
            )
    except paymentrail_svc.PaymentRailError as e:
        return JSONResponse(
            {"error": str(e), "code": e.code}, status_code=e.http_status
        )
    except UpstreamError as e:
        return JSONResponse(
            {"error": _scrub_upstreams(str(e))}, status_code=502
        )
    pack, created = _recheck_store.mint_fleet_check_pack(
        f"human-rail:{tx_hash.lower()}",
        definition,
        None,
        None,
        False,
        fleetcheck_svc.DEFAULT_INTERVAL_S,
    )
    recorded = _recheck_store.record_consumed_tx(tx_hash, pack["pack_id"], buyer)
    if not recorded:
        # Lost a race with a concurrent mint of the same tx: the
        # pack above is the idempotent replay of that same payment
        # key, so returning it is correct — never a second pack.
        return {"pack_id": pack["pack_id"], "created": False}
    return {
        "pack_id": pack["pack_id"],
        "created": created,
        "credits_total": pack["credits_total"],
        "credits_remaining": pack["credits_remaining"],
        "expires_at": pack["expires_at"],
        "definition": pack["definition"],
    }


# --- Nudge inbox ------------------------------------------------------------------
# The two-way leg of Fleet Check (app/services/nudge.py; spec:
# x402-loop-kits/nudge-inbox.md). POST /v1/nudge is FREE — inbound
# mail is not a product, and it is absent from PRICE_UNITS and every
# paid surface, so the priced route count does not move. Every
# message is EIP-191-signed; unsigned or wrongly-signed mail is a
# clean 4xx, never a 5xx. The owner reads the inbox through the
# fleet-internal gate, same discipline as the siblings' internal
# routes: secret unset = 404, wrong secret = 403.

class NudgeInboxReadRequest(BaseModel):
    limit: int = Field(default=50, ge=1, le=500)


async def _stall_pay_to(stall: str) -> str | None:
    """The payTo a stall's own discovery doc publishes — the
    opt-out verifier's ground truth for who controls that stall.
    Fetched under the recheck prober's SSRF discipline."""
    try:
        status, _headers, body, _redirs = await recheck_svc._get_once(
            _fetch_client(), f"{stall.rstrip('/')}/.well-known/x402", "GET"
        )
    except Exception:  # noqa: BLE001 — an unreadable doc proves nothing
        return None
    if status != 200 or not body:
        return None
    try:
        doc = json.loads(body)
    except ValueError:
        return None
    pay_to = doc.get("payTo") if isinstance(doc, dict) else None
    return pay_to if isinstance(pay_to, str) else None


@app.post("/v1/nudge")
async def nudge_inbox(request: Request):
    """Receive one fleet-health nudge (or opt-out). The message is
    validated structurally, then its signature must recover to the
    claimed sender wallet, then — for nudges — the per-sender rate
    limit applies. Verified nudges are stored deduped; opt-outs
    must be signed by the payTo the named stall's own discovery
    doc publishes, and are recorded for the sender engine."""
    try:
        raw = await request.body()
        message = json.loads(raw) if raw else None
    except ValueError:
        return JSONResponse(
            {"error": "body must be a JSON object"}, status_code=400
        )
    try:
        nudge_svc.validate_message(message)
        nudge_svc.verify_sender(message)
    except nudge_svc.NudgeError as e:
        return JSONResponse({"error": str(e)}, status_code=e.http_status)
    if message["kind"] == nudge_svc.KIND_OPT_OUT:
        pay_to = await _stall_pay_to(message["stall"])
        if pay_to is None:
            return JSONResponse(
                {
                    "error": "could not read the stall's discovery "
                    "doc to verify payTo control"
                },
                status_code=422,
            )
        if pay_to.lower() != message["sender"].lower():
            return JSONResponse(
                {
                    "error": "opt-out must be signed by the stall's "
                    "published payTo wallet"
                },
                status_code=403,
            )
        _recheck_store.record_optout(message["stall"], message["sender"])
        return {
            "ok": True,
            "kind": message["kind"],
            "opted_out": message["stall"].rstrip("/"),
        }
    if not nudge_svc.RATE_LIMITER.allow(
        message["sender"], nudge_svc.rate_limit_per_hour()
    ):
        return JSONResponse(
            {"error": "rate limit: too many nudges from this sender"},
            status_code=429,
        )
    stored = _recheck_store.store_nudge(message, nudge_svc.dedupe_key(message))
    return {
        "ok": True,
        "kind": message["kind"],
        "stored": stored,
        "duplicate": not stored,
    }


@app.post("/v1/internal/nudges")
async def nudge_inbox_read(
    req: NudgeInboxReadRequest | None = None, request: Request = None
):
    """Owner read of the nudge inbox: stored nudges (newest first)
    plus the opt-out registry. Fleet-internal secret gate, mirroring
    the siblings' /v1/internal/* routes exactly."""
    secret = os.environ.get("FLEET_INTERNAL_SECRET", "")
    if not secret:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    presented = request.headers.get("x-fleet-internal-secret", "")
    if not hmac.compare_digest(presented, secret):
        return JSONResponse({"error": "forbidden"}, status_code=403)
    limit = req.limit if req is not None else 50
    return {
        "count": _recheck_store.nudge_count(),
        "nudges": _recheck_store.list_nudges(limit),
        "optouts": _recheck_store.list_optouts(),
    }


# --- the watch-machinery cluster (Next-20 #9/#10/#11/#12/#20) --------------
# Free-registration surfaces on the funded-debit pattern: nothing
# here is a priced route. Registrations name a Recheck pack or a
# Fleet Pass; the machinery debits that credential as it works
# ($0.001 per heartbeat knock, $0.005 per defect event / underlying
# watch run) and pauses on funding_failed rather than going
# negative. Registration ids are the management credentials
# (index-subscription v2 style). Every registration accepts
# delivery_mode=instant (default, unchanged) or digest.


class FundingDeliveryFields(BaseModel):
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives alert pushes")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    pack_id: str | None = Field(default=None, description="Funding credential: a Recheck pack (exactly one of pack_id / fleet_pass_id)")
    fleet_pass_id: str | None = Field(default=None, description="Funding credential: a Fleet Pass (exactly one of pack_id / fleet_pass_id)")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default) or 'digest' with digest_interval 'hourly'|'daily'")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as payer_hint")


class RegIdRequest(BaseModel):
    reg_id: str = Field(description="The registration id (the credential)")


class HeartbeatRegisterRequest(FundingDeliveryFields):
    resources: list[str] = Field(description="The resource URLs (or origins) to knock — at least one, at most 100; a Recheck pack funds ONE resource only, a Fleet Pass any set")
    interval_s: int | None = Field(default=None, description="Knock interval in seconds (default 3600, floor 300, cap 86400)")


@app.post("/v1/heartbeat/register")
async def heartbeat_register(req: HeartbeatRegisterRequest, request: Request):
    """Register a Heartbeat Watch (Next-20 #9): a liveness-only
    standing watch over a SET of resources. Free to register; the
    ticker knocks each resource on the interval with UNPAID probes
    (reachability + 402-presence + challenge-decodability — a
    heartbeat never pays the target), debits $0.001 per knock from
    the pack/pass, and pushes ONLY on up/down/degraded transitions,
    never on steady state. Unfunded registrations pause."""
    try:
        return await heartbeat_svc.register(
            _recheck_store,
            req.resources,
            req.webhook_url,
            req.email,
            req.interval_s,
            req.pack_id,
            req.fleet_pass_id,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except heartbeat_svc.HeartbeatError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/heartbeat/status")
async def heartbeat_status(req: RegIdRequest):
    """One Heartbeat Watch registration: config, per-resource
    liveness states and recent deliveries."""
    reg = _recheck_store.get_heartbeat_reg(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return {
        "registration": reg,
        "states": reg.get("states", {}),
        "deliveries": _recheck_store.deliveries_for(reg["reg_id"]),
    }


@app.post("/v1/heartbeat/run")
async def heartbeat_run(req: RegIdRequest):
    """Knock every resource in the set now: one $0.001 debit per
    knock from the registration's credential, transition-only
    alerts."""
    reg = _recheck_store.get_heartbeat_reg(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    result = await heartbeat_svc.run_reg(_fetch_client(), _recheck_store, reg)
    return {"registration": reg["reg_id"], **result}


def _cluster_manage_response(table: str, getter, reg_id: str, action: str):
    try:
        reg = watchfund_svc.manage(_recheck_store, table, getter, reg_id, action)
    except watchfund_svc.ClusterError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    return {"registration": reg}


@app.post("/v1/heartbeat/pause")
async def heartbeat_pause(req: RegIdRequest):
    """Pause a Heartbeat Watch (no knocks, no debits) until resumed."""
    return _cluster_manage_response(
        "heartbeat_regs", _recheck_store.get_heartbeat_reg, req.reg_id, "pause"
    )


@app.post("/v1/heartbeat/resume")
async def heartbeat_resume(req: RegIdRequest):
    """Resume a paused Heartbeat Watch."""
    return _cluster_manage_response(
        "heartbeat_regs", _recheck_store.get_heartbeat_reg, req.reg_id, "resume"
    )


@app.post("/v1/heartbeat/cancel")
async def heartbeat_cancel(req: RegIdRequest):
    """Cancel a Heartbeat Watch (terminal; register a new one to
    watch again)."""
    return _cluster_manage_response(
        "heartbeat_regs", _recheck_store.get_heartbeat_reg, req.reg_id, "cancel"
    )


class DefectWatchRegisterRequest(FundingDeliveryFields):
    defect_class: str = Field(description="The defect class to watch — one of: " + ", ".join(defectwatch_svc.DEFECT_CLASSES))
    origin: str | None = Field(default=None, description="Optional scope: only events on exactly this origin")
    resource_contains: str | None = Field(default=None, description="Optional scope: only events whose resource URL contains this text (a pack-funded subscription must use exactly this, equal to the pack's URL)")
    service_name: str | None = Field(default=None, description="Optional scope: only events whose service name contains this text (case-insensitive) — e.g. an LLM route family")


@app.post("/v1/defect-watch/register")
async def defect_watch_register(req: DefectWatchRegisterRequest, request: Request):
    """Register a Defect-Class Watch (Next-20 #10): subscribe to
    one defect class from the fleet's patrol/drift taxonomy,
    optionally scoped by origin, resource substring or service
    name. Free to register; each CONFIRMED event (drift/firehose
    machinery) is delivered and debited $0.005 from the pack/pass.
    The first evaluation baselines silently. Management is
    console-free, Index-Subscription v2 style."""
    try:
        return await defectwatch_svc.register(
            _recheck_store,
            req.defect_class,
            origin=req.origin,
            resource_contains=req.resource_contains,
            service_name=req.service_name,
            webhook_url=req.webhook_url,
            email=req.email,
            pack_id=req.pack_id,
            fleet_pass_id=req.fleet_pass_id,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except defectwatch_svc.DefectWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/defect-watch/status")
async def defect_watch_status(req: RegIdRequest):
    """One Defect-Class Watch subscription and its deliveries."""
    reg = _recheck_store.get_defect_sub(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return {
        "registration": reg,
        "deliveries": _recheck_store.deliveries_for(reg["reg_id"]),
    }


@app.post("/v1/defect-watch/run")
async def defect_watch_run(req: RegIdRequest):
    """Evaluate now against the latest confirmed events: each new
    matching event is delivered and debited $0.005."""
    reg = _recheck_store.get_defect_sub(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    result = await defectwatch_svc.evaluate(
        _fetch_client(), _recheck_store, reg, index_store=_index_store
    )
    return {"registration": reg["reg_id"], **result}


@app.post("/v1/defect-watch/pause")
async def defect_watch_pause(req: RegIdRequest):
    """Pause a Defect-Class Watch (no evaluations, no debits)."""
    try:
        return {"registration": defectwatch_svc.pause(_recheck_store, req.reg_id)}
    except defectwatch_svc.DefectWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/defect-watch/resume")
async def defect_watch_resume(req: RegIdRequest):
    """Resume a paused Defect-Class Watch."""
    try:
        return {"registration": defectwatch_svc.resume(_recheck_store, req.reg_id)}
    except defectwatch_svc.DefectWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/defect-watch/cancel")
async def defect_watch_cancel(req: RegIdRequest):
    """Cancel a Defect-Class Watch (terminal)."""
    try:
        return {"registration": defectwatch_svc.cancel(_recheck_store, req.reg_id)}
    except defectwatch_svc.DefectWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


class PortfolioRegisterRequest(FundingDeliveryFields):
    operator: str = Field(description="The operator family: a service_name or origin exactly as the Index holds it")
    tier: str = Field(default="heartbeat", description="Watch tier for every route in the family: 'heartbeat' ($0.001 knocks), 'recheck' ($0.005 full checks) or 'digest' ($0.005 per evaluation family diff)")
    interval_s: int | None = Field(default=None, description="Evaluation interval in seconds (heartbeat/recheck tiers; default 3600, floor 300)")
    fleet_pass_id: str = Field(description="Fleet Pass funding the whole family (one balance for every route)")


@app.post("/v1/portfolio-watch/register")
async def portfolio_register(req: PortfolioRegisterRequest, request: Request):
    """Register a Portfolio Watch (Next-20 #11): ONE registration
    per operator family — name the operator (service_name or
    origin, as the Index holds it) once and every route in the
    family is watched under one Fleet Pass balance, one webhook,
    one family-level event digest. The family is expanded from the
    Index's current snapshot at registration AND re-expanded on
    every evaluation, so later-added family routes join
    automatically. Debits are the underlying watch products' rates
    (heartbeat $0.001/knock, recheck $0.005/route, digest
    $0.005/evaluation) — no portfolio price."""
    try:
        return await portfoliowatch_svc.register(
            _recheck_store,
            _index_store,
            req.operator,
            req.tier,
            req.webhook_url,
            req.email,
            req.interval_s,
            req.fleet_pass_id,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except portfoliowatch_svc.PortfolioError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/portfolio-watch/status")
async def portfolio_status(req: RegIdRequest):
    """One Portfolio Watch registration, its current family routes
    and recent deliveries."""
    reg = _recheck_store.get_portfolio_reg(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    return {
        "registration": reg,
        "deliveries": _recheck_store.deliveries_for(reg["reg_id"]),
    }


@app.post("/v1/portfolio-watch/run")
async def portfolio_run(req: RegIdRequest):
    """Evaluate the family now: re-expand from the Index, watch
    every route at the registration's tier rates, deliver one
    family-level payload."""
    reg = _recheck_store.get_portfolio_reg(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    result = await portfoliowatch_svc.run_reg(
        _fetch_client(), _recheck_store, _index_store, reg
    )
    return {"registration": reg["reg_id"], **result}


@app.post("/v1/portfolio-watch/pause")
async def portfolio_pause(req: RegIdRequest):
    """Pause a Portfolio Watch."""
    return _cluster_manage_response(
        "portfolio_regs", _recheck_store.get_portfolio_reg, req.reg_id, "pause"
    )


@app.post("/v1/portfolio-watch/resume")
async def portfolio_resume(req: RegIdRequest):
    """Resume a paused Portfolio Watch."""
    return _cluster_manage_response(
        "portfolio_regs", _recheck_store.get_portfolio_reg, req.reg_id, "resume"
    )


@app.post("/v1/portfolio-watch/cancel")
async def portfolio_cancel(req: RegIdRequest):
    """Cancel a Portfolio Watch (terminal)."""
    return _cluster_manage_response(
        "portfolio_regs", _recheck_store.get_portfolio_reg, req.reg_id, "cancel"
    )


class StallWatchRegisterRequest(BaseModel):
    origin: str = Field(description="The claimed stall origin (https://host) — must match the claim session")
    pack_id: str = Field(description="Your $0.10 Recheck pack, bound to a URL on the claimed origin: funds the composed Standing Watch")
    webhook_url: str | None = Field(default=None, description="Public http(s) URL that receives drift/defect/recovery alerts")
    email: str | None = Field(default=None, description="Optional contact email (stored; webhook is the live channel)")
    delivery_mode: str | None = Field(default=None, description="Alert Digest Mode (Next-20 #20): 'instant' (default) or 'digest' with digest_interval 'hourly'|'daily'")
    digest_interval: str | None = Field(default=None, description="Digest cadence when delivery_mode='digest' (default daily)")
    payer: str | None = Field(default=None, description="Item 5 rider: payer identity pre-bound by a deep link; recorded as payer_hint")


@app.post("/v1/stall-watch/register")
async def stall_watch_register(req: StallWatchRegisterRequest, request: Request):
    """Register Stall Watch (Next-20 #12) for YOUR OWN stall:
    claim-verified (send the claim session as X-Claim-Session, the
    same credential as /v1/claims/status). One call composes the
    existing pieces — the verified claim, your $0.10 Recheck pack,
    a Standing Watch on the pack's URL, and recovery-receipt
    attachment — into one registration that alerts on your stall's
    drift/defect/recovery events, with the patrol's signed
    recovery receipt attached to every recovery event. No new
    price: the composed watch's runs spend the pack's own credits
    at the listed $0.005 Recheck rate."""
    token = _session_token_from(request)
    if not token:
        return JSONResponse(
            {"error": "a claim-session credential is required (X-Claim-Session header)"},
            status_code=401,
        )
    try:
        return await stallwatch_svc.register(
            _recheck_store,
            req.origin,
            token,
            req.pack_id,
            webhook_url=req.webhook_url,
            email=req.email,
            delivery_mode=req.delivery_mode,
            digest_interval=req.digest_interval,
            payer=_payer_of(request, req.payer),
        )
    except claims_svc.ClaimError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    except stallwatch_svc.StallWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    except watch_svc.WatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.get("/v1/stall-watch/status")
async def stall_watch_status_get(request: Request, origin: str):
    """Stall Watch status for a claimed origin (claim-session
    gated, like /v1/claims/status): registration, composed watch,
    pack and recent deliveries."""
    token = _session_token_from(request)
    if not token:
        return JSONResponse(
            {"error": "a claim-session credential is required (X-Claim-Session header)"},
            status_code=401,
        )
    try:
        return stallwatch_svc.status(_recheck_store, origin, token)
    except claims_svc.ClaimError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)
    except stallwatch_svc.StallWatchError as e:
        return JSONResponse({"error": e.message}, status_code=e.http_status)


@app.post("/v1/stall-watch/evaluate")
async def stall_watch_evaluate(req: RegIdRequest):
    """Evaluate one Stall Watch now against the patrol book:
    deliver any new drift/defect/recovery events for the stall
    (recovery events carry the signed recovery receipt)."""
    reg = _recheck_store.get_stall_watch(req.reg_id)
    if reg is None:
        return JSONResponse({"error": "unknown reg_id"}, status_code=404)
    result = await stallwatch_svc.evaluate(_fetch_client(), _recheck_store, reg)
    return {"registration": reg["reg_id"], **result}


@app.post("/v1/stall-watch/pause")
async def stall_watch_pause(req: RegIdRequest):
    """Pause a Stall Watch."""
    return _cluster_manage_response(
        "stall_watch_regs", _recheck_store.get_stall_watch, req.reg_id, "pause"
    )


@app.post("/v1/stall-watch/resume")
async def stall_watch_resume(req: RegIdRequest):
    """Resume a paused Stall Watch."""
    return _cluster_manage_response(
        "stall_watch_regs", _recheck_store.get_stall_watch, req.reg_id, "resume"
    )


@app.post("/v1/stall-watch/cancel")
async def stall_watch_cancel(req: RegIdRequest):
    """Cancel a Stall Watch (terminal). The composed Standing
    Watch registration is left as-is; manage it via /v1/watch/*."""
    return _cluster_manage_response(
        "stall_watch_regs", _recheck_store.get_stall_watch, req.reg_id, "cancel"
    )


class DigestFlushRequest(BaseModel):
    kind: str = Field(description="Registration family: watch | rotation | watchlist | index_sub | heartbeat | defect_class | portfolio | stall_watch")
    reg_id: str = Field(description="The registration id whose queued digest should flush now")


_DIGEST_GETTERS = {
    "watch": ("watch", _recheck_store.get_watch_reg),
    "rotation": ("rotation", _recheck_store.get_rotation_reg),
    "watchlist": ("watchlist", _recheck_store.get_watchlist_reg),
    "index_sub": ("index_sub", _recheck_store.get_index_sub),
    "heartbeat": ("heartbeat", _recheck_store.get_heartbeat_reg),
    "defect_class": ("defect_class", _recheck_store.get_defect_sub),
    "portfolio": ("portfolio", _recheck_store.get_portfolio_reg),
    "stall_watch": ("stall_watch", _recheck_store.get_stall_watch),
}


def _digest_reg(kind: str | None, reg_id: str | None):
    entry = _DIGEST_GETTERS.get((kind or "").strip().lower())
    if entry is None:
        return None, None, None
    queue_kind, getter = entry
    reg = getter((reg_id or "").strip())
    if reg is None:
        return queue_kind, None, None
    rid = reg.get("reg_id") or reg.get("watch_reg_id")
    return queue_kind, reg, rid


@app.post("/v1/watch/digest/pending")
async def digest_pending(req: DigestFlushRequest):
    """The events currently queued for a digest registration
    (Alert Digest Mode, Next-20 #20): what the next batched
    delivery will carry. Free; the registration id is the
    credential."""
    queue_kind, reg, rid = _digest_reg(req.kind, req.reg_id)
    if reg is None:
        return JSONResponse(
            {"error": "unknown registration for that kind"}, status_code=404
        )
    key = digest_svc.queue_key_for(queue_kind, rid, reg.get("digest_interval"))
    rows = _recheck_store.pending_digests(key)
    return {
        "kind": queue_kind,
        "reg_id": rid,
        "delivery_mode": reg.get("delivery_mode"),
        "digest_interval": reg.get("digest_interval"),
        "pending_events": len(rows),
        "events": [json.loads(r["payload_json"]) for r in rows],
    }


@app.post("/v1/watch/digest/flush")
async def digest_flush(req: DigestFlushRequest):
    """Flush a digest registration's queue now: ONE batched
    digest delivery (counts by class, events, period bounds) to
    its webhook. The ticker also flushes automatically once the
    oldest queued event ages past the digest interval. Free —
    debits already happened per underlying event/knock."""
    queue_kind, reg, rid = _digest_reg(req.kind, req.reg_id)
    if reg is None:
        return JSONResponse(
            {"error": "unknown registration for that kind"}, status_code=404
        )
    key = digest_svc.queue_key_for(queue_kind, rid, reg.get("digest_interval"))
    results = await digest_svc.flush_digests(
        _fetch_client(), _recheck_store, queue_key=key, force=True
    )
    return {"kind": queue_kind, "reg_id": rid, "flush": results}



# --- free routes -----------------------------------------------------------------

LANDING_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>StallRow — a row of x402 micro-services</title>
<style>
  body { font-family: system-ui, sans-serif; max-width: 820px; margin: 40px auto;
         padding: 0 20px 60px; line-height: 1.55; color: #16202a; }
  code { font-family: ui-monospace, Menlo, monospace; }
  table { border-collapse: collapse; width: 100%; }
  td, th { border-bottom: 1px solid #dde5ec; padding: 6px 8px; text-align: left; vertical-align: top; }
</style>
</head>
<body>
<h1>StallRow</h1>
<p>Thirteen small x402 stalls under one roof: Base chain reads, a wallet
trust verdict, fetch tools, seller tools, a digest of open agent
jobs, and scheduled change detection for x402 resources and web pages. Every stall names its data sources and marks what it cannot
supply as <em>unknown</em> — nothing is fabricated, and if an upstream
fails the call returns 502 and the payment does not settle.
No accounts, no API keys: payment is the authentication.</p>
<p>See <a href="/quote">/quote</a> for prices, <a href="/skill.md">/skill.md</a>
for agent docs, and <a href="/.well-known/x402">/.well-known/x402</a>
for the machine-readable manifest.</p>
</body>
</html>
"""


A2A_HOW = (
    "A row of priced x402 routes on Base (x402 v2, exact scheme) — e.g. "
    "POST /v1/wallet-snapshot, /v1/wallet-verdict, "
    "/v1/counterparty-report, /v1/orchestrate; see "
    "GET /.well-known/agent-card.json for the full route list with "
    "prices, or GET /llms.txt. Unpaid calls return the 402 payment "
    "challenge. Free: GET /quote, GET /health, "
    "GET /.well-known/agent-card.json."
)


@app.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    # Content negotiation: browsers (Accept: text/html) keep the landing
    # page; agent clients and marketplace probes, which ask for JSON (or
    # send no HTML preference), get a machine-readable agent document —
    # an HTML-only root reads as "not an agent" to A2A health checks
    # (AgentBazaar, observed 2026-12-06; see app/a2a.py).
    accept = request.headers.get("accept", "")
    if "text/html" not in accept:
        card = agent_card(settings, settings.canonical_base_url)
        return JSONResponse({
            "name": card["name"],
            "description": card["description"],
            "url": card["url"],
            "status": "ok",
            "protocols": ["a2a", "x402"],
            "agent_card": card["url"] + "/.well-known/agent-card.json",
            "health": card["url"] + "/health",
            "how": A2A_HOW,
        })
    return LANDING_HTML


async def _a2a_dispatch(request: Request):
    """A2A JSON-RPC at the root and at /a2a. Non-JSON-RPC POSTs keep the
    pre-A2A behaviour (405, as FastAPI answered before these routes)."""
    try:
        payload = await request.json()
    except Exception:
        return Response(status_code=405)
    if not isinstance(payload, dict) or "method" not in payload:
        return Response(status_code=405)
    card = agent_card(settings, settings.canonical_base_url)
    method = payload.get("method") or ""
    if method in ("message/send", "SendMessage", "message/stream",
                  "SendStreamingMessage"):
        # Payment-gated skill dispatch (Next-20 item 17): a message
        # that names a paid skill is handled there; anything else
        # returns None and keeps the free probe behaviour below.
        handled = await _a2a_skill_dispatch(payload, request)
        if handled is not None:
            return JSONResponse(handled)
    body = a2a_svc.handle_rpc(
        payload,
        name=card["name"],
        description=card["description"],
        how=A2A_HOW,
        version_header=request.headers.get("a2a-version"),
        card_provider=lambda: card,
    )
    return JSONResponse(body)


@app.post("/")
async def root_a2a(request: Request):
    return await _a2a_dispatch(request)


@app.post("/a2a")
async def a2a_endpoint(request: Request):
    return await _a2a_dispatch(request)


# --- A2A payment-gated skill dispatch (Next-20 item 17) ---------------------
# message/send requests that name one of this stall's paid skills are
# bought through the a2a-x402 extension (app/a2a.py holds the wire
# conventions): unpaid -> input-required Task carrying the route's
# payment requirements (built by the SAME x402 resource server that
# serves the HTTP 402); paid -> verified + settled through that same
# resource server/facilitator, then dispatched INTERNALLY to the
# route's own handler; Fleet Pass -> debited via the StallRow ledger
# exactly as the HTTP middleware debits it, refunded on failure.
# Plain probe messages never reach here (parse returns None) and keep
# the free intro behaviour in handle_rpc.

from pydantic import ValidationError
from x402.schemas import PaymentPayload, ResourceInfo
from x402.schemas.config import ResourceConfig

A2A_SKILLS = {
    "counterparty-report": {"route": "/v1/counterparty-report", "price": settings.prices["/v1/counterparty-report"],
                            "model": CounterpartyReportRequest, "handler": counterparty_report, "needs_request": True},
    "recheck": {"route": "/v1/recheck", "price": settings.prices["/v1/recheck"],
                "model": RecheckRequest, "handler": recheck, "needs_request": True},
    "wallet-ping": {"route": "/v1/wallet-ping", "price": settings.prices["/v1/wallet-ping"],
                    "model": AddressRequest, "handler": wallet_ping},
}


def _a2a_requirements(entry):
    """PaymentRequirements for a route, from the same accepts builder
    the HTTP RouteConfigs use (_accepts_for: Base always, Solana on
    the SOLANA_ACCEPT_PATHS routes)."""
    reqs = []
    for opt in _accepts_for(entry["route"]):
        reqs.extend(resource_server.build_payment_requirements(
            ResourceConfig(scheme=opt.scheme, network=opt.network,
                           pay_to=opt.pay_to, price=opt.price)))
    return reqs


async def _a2a_run_handler(entry, req_obj, request=None):
    """Invoke the route handler internally; normalize to (body, status)."""
    if entry.get("needs_request"):
        result = await entry["handler"](req_obj, request)
    else:
        result = await entry["handler"](req_obj)
    if isinstance(result, JSONResponse):
        try:
            body = json.loads(result.body.decode()) if result.body else {}
        except Exception:  # noqa: BLE001 — a non-JSON error body still fails the task
            body = {"error": "handler returned a non-JSON error body"}
        return body, result.status_code
    if isinstance(result, dict):
        return result, 200
    return {"error": "unexpected handler result"}, 502


def _a2a_reply(req_id, task):
    return {"jsonrpc": "2.0", "id": req_id, "result": task}


async def _a2a_payment_required(entry, parsed, v1, request, req_id, note=None):
    reqs = _a2a_requirements(entry)
    pr = await resource_server.create_payment_required_response(
        requirements=reqs,
        resource=ResourceInfo(
            url=f"{_public_base(request)}{entry['route']}",
            description=f"A2A skill dispatch for {entry['route']}",
            mime_type="application/json",
        ),
    )
    task = a2a_svc.payment_required_task(
        skill=parsed["skill"],
        skill_params=parsed["params"],
        payment_required=pr.model_dump(mode="json", by_alias=True),
        v1=v1,
        note=note,
    )
    return _a2a_reply(req_id, task)



async def _a2a_record_delivery(entry, *, payer, tx, network, funding, ref, request):
    """Record one A2A delivery in the fleet delivery ledger (the
    HTTP middleware never sees this internal dispatch). StallRow is
    the hub, so the record goes through the same verified local
    write_record path its HTTP deliveries use — same store, same
    payload shape, plus channel="a2a". Fail-closed like the HTTP
    path: a record failure raises and the delivery fails loudly."""
    payload = deliveryledger_svc.build_a2a_payload(
        service=settings.service_name,
        route=entry["route"],
        amount_units=PRICE_UNITS[entry["route"]],
        payer=payer, tx=tx, network=network, funding=funding, ref=ref,
        request=request,
        facilitator=deliveryledger_svc.facilitator_label(settings),
    )
    await deliveryledger_svc.write_record(
        _delivery_store(),
        payload,
        rpc_url=settings.rpc_url,
        pay_to=settings.pay_to,
    )


async def _a2a_pass_dispatch(entry, parsed, req_obj, v1, req_id, request=None):
    """Fleet Pass funding, local form: stall-row IS the pass ledger,
    so the debit is the store's own debit_pass at the fleet price
    table's price for this route — the identical debit the HTTP
    middleware and the /v1/fleet-pass/debit endpoint perform —
    refunded on any delivery failure."""
    pass_id = parsed["fleet_pass"]
    price = fleetpass_svc.price_for("stall-row", entry["route"])
    if price is None:
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"route {entry['route']} is not Fleet-Pass eligible", v1))
    try:
        debit = _recheck_store.debit_pass(pass_id, "stall-row", entry["route"], price)
    except recheck_svc.PackError as e:
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"fleet pass refused: {e.message}", v1))
    debit_id = debit["debit_id"]
    try:
        result, status = await _a2a_run_handler(entry, req_obj, request)
    except Exception:  # noqa: BLE001 — refund, then fail the task
        _recheck_store.refund_debit(debit_id)
        log.exception("a2a pass-funded dispatch failed for %s", entry["route"])
        return _a2a_reply(req_id, a2a_svc.failed_task("check failed", v1))
    if status >= 400:
        _recheck_store.refund_debit(debit_id)
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"check failed ({status}): {result.get('error', 'error')}", v1))
    try:
        await _a2a_record_delivery(
            entry, payer=f"fleet-pass:{pass_id}", tx=None, network=None,
            funding="fleet_pass", ref=debit_id, request=request)
    except Exception:
        # Fail-closed recording, mirroring the HTTP pass path: a
        # delivery whose ledger record cannot be written must not
        # keep the debit either — refund, then fail loudly.
        _recheck_store.refund_debit(debit_id)
        raise
    return _a2a_reply(req_id, a2a_svc.completed_task(
        skill=parsed["skill"], result=result, v1=v1,
        settlement={"funding": "fleet-pass", "debit_id": debit_id}))


async def _a2a_paid_dispatch(entry, parsed, req_obj, v1, request, req_id):
    """x402 funding: verify + settle through the stall's own resource
    server (the facilitator machinery behind the HTTP paywall). The
    check runs between verify and settle, mirroring the HTTP flow —
    a failed check never settles."""
    reqs = _a2a_requirements(entry)
    try:
        payload_obj = PaymentPayload.model_validate(parsed["payment"])
    except ValidationError:
        return await _a2a_payment_required(
            entry, parsed, v1, request, req_id,
            note="payment payload was malformed; pay this fresh challenge instead")
    accepted = payload_obj.accepted
    match = None
    for r in reqs:
        if accepted is None:
            break
        if (accepted.scheme == r.scheme and accepted.network == r.network
                and str(accepted.amount) == str(r.amount)
                and (accepted.pay_to == r.pay_to
                     or (str(accepted.pay_to).startswith("0x")
                         and str(accepted.pay_to).lower() == str(r.pay_to).lower()))):
            match = r
            break
    if match is None:
        return await _a2a_payment_required(
            entry, parsed, v1, request, req_id,
            note="payment does not match this skill's accepts (scheme/network/amount/payTo); pay this challenge instead")
    vres = await resource_server.verify_payment(payload_obj, match)
    if not vres.verify.is_valid:
        return await _a2a_payment_required(
            entry, parsed, v1, request, req_id,
            note=f"payment failed verification ({vres.verify.invalid_reason or 'invalid'}); pay this challenge instead")
    result, status = await _a2a_run_handler(entry, req_obj, request)
    if status >= 400:
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"check failed ({status}): {result.get('error', 'error')} — payment NOT settled", v1))
    sres = await resource_server.settle_payment(payload_obj, match)
    if not sres.success:
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"settlement failed ({sres.error_reason or 'unknown'}) after a successful check; re-send to retry", v1))
    settlement = {"transaction": sres.transaction, "network": match.network,
                  "payer": sres.payer, "amount": str(match.amount)}
    # Record BEFORE the delivery is released, exactly like the HTTP
    # delivery layer records before releasing its response; a
    # record failure raises and fails the delivery loudly — never
    # a settled-but-unrecorded A2A sale.
    await _a2a_record_delivery(
        entry, payer=sres.payer or "", tx=sres.transaction,
        network=str(match.network), funding="per_call", ref=None,
        request=request)
    return _a2a_reply(req_id, a2a_svc.completed_task(
        skill=parsed["skill"], result=result, v1=v1, settlement=settlement))


async def _a2a_skill_dispatch(payload: dict, request: Request):
    """Handle a message/send that requests a paid skill, or return
    None (no skill intent — the caller falls back to the free probe
    response in handle_rpc)."""
    params = payload.get("params") or {}
    method = payload.get("method") or ""
    v1 = method[:1].isupper() or (request.headers.get("a2a-version") or "").startswith("1.")
    parsed = a2a_svc.parse_skill_request(params)
    if parsed is None:
        return None
    req_id = payload.get("id")
    skill_key = parsed["skill"].lower().lstrip("/").removeprefix("v1/")
    entry = A2A_SKILLS.get(skill_key)
    if entry is None:
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"unknown skill '{parsed['skill']}'; available: {', '.join(sorted(A2A_SKILLS))}", v1))
    if not parsed["fleet_pass"]:
        header_pass = (request.headers.get("x-fleet-pass") or "").strip()
        if header_pass:
            parsed["fleet_pass"] = header_pass
    try:
        req_obj = entry["model"](**parsed["params"])
    except ValidationError as e:
        first = e.errors()[0] if e.errors() else {}
        field = ".".join(str(p) for p in first.get("loc", ())) or "params"
        return _a2a_reply(req_id, a2a_svc.failed_task(
            f"invalid parameters for skill '{skill_key}': '{field}': {first.get('msg', 'invalid value')}", v1))
    if parsed["fleet_pass"]:
        return await _a2a_pass_dispatch(entry, parsed, req_obj, v1, req_id, request)
    if parsed["payment"]:
        return await _a2a_paid_dispatch(entry, parsed, req_obj, v1, request, req_id)
    return await _a2a_payment_required(entry, parsed, v1, request, req_id)



@app.get("/health")
async def health():
    return {
        "ok": True,
        "service": settings.service_name,
        "routes": len(PRICE_UNITS),
        # Durability of the recheck baseline/pack store, measured at
        # startup (config.resolve_recheck_db) — "persistent" only
        # when the store file lives on a mounted volume.
        "storage": {
            "recheck_store": (
                "persistent" if settings.recheck_db_persistent else "ephemeral"
            ),
            "recheck_db_path": settings.recheck_db_path,
        },
    }


@app.get("/quote")
async def quote():
    return {
        "service": settings.service_name,
        "endpoints": {
            path: {"price": settings.prices[path], "price_units": PRICE_UNITS[path]}
            for path in PRICE_UNITS
        },
        "asset": "USDC",
        "network": settings.network,
        "payTo": settings.pay_to,
        "protocol": "x402 v2 (exact scheme)",
    }


@app.get("/fleet-pass")
async def fleet_pass_landing_page(request: Request):
    """Free: the mini-bundles page (Next-20 Round 3 item 7) — this
    route was Round 2's Fleet Pass landing; the pass sales pitch
    is removed and the page now presents the sub-$5 mini-bundles
    derived in discovery.mini_bundles_landing from the enforcing
    constants. The URL is kept so existing links land somewhere
    truthful. JSON by default; a small HTML rendering when the
    caller accepts text/html. A free read, NOT a priced route: it
    never enters PRICE_UNITS or the priced counts."""
    catalogue = mini_bundles_landing()
    accept = request.headers.get("accept") or ""
    if "text/html" not in accept:
        return catalogue
    sections = []
    for b in catalogue["bundles"]:
        legs = "".join(
            "<li>{stall} {route} — ${price:.3f} "
            "(<a href='{link}'>buy leg</a>)</li>".format(
                stall=c["stall"],
                route=c["route"],
                price=c["price_usd"],
                link=c["deep_link"],
            )
            for c in b["components"]
        )
        sections.append(
            f"<h2>{b['name']} — ${b['total_usd']:.3f} total</h2>"
            f"<p>{b['why']}</p><ul>{legs}</ul>"
            f"<p>{b['terms_note']}</p>"
        )
    html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<title>Mini-Bundles — Verdict Row</title></head><body>"
        "<h1>Mini-Bundles</h1>"
        f"<p>{catalogue['what_it_is']}</p>"
        + "".join(sections)
        + f"<p>{catalogue['not_covered']}</p>"
        "</body></html>"
    )
    return HTMLResponse(html)


@app.get("/v1/fleet-card")
async def fleet_card():
    """Free: the Fleet Card — every priced route in the fleet (all
    five stalls) with service, method, path, price, a short
    description and a worked input example where StallRow carries
    one, composed at request time from the committed fleet data
    (Tools Index + Fleet Discovery Bundle + this stall's discovery
    registry — see services/fleetcard.py). No payment, no pack/pass:
    an agent that finds one route can map the entire fleet in this
    single step. The card is a free route, so it is not itself
    listed among the priced routes it returns."""
    return fleetcard_svc.build_card()


# --- Round 6 discovery latency/cache ---------------------------------
# Discovery + OpenAPI change only on deploy / env change (both restart
# the service), so serialized bytes are cached in memory: manifest
# precomputed here, OpenAPI on first request (sandbox twins register
# after this point). ETag/304, Cache-Control, Server-Timing. No
# per-request DB/ledger/schema work. Gzip stays at the edge.
_DISCOVERY_CACHE: dict[str, tuple[bytes, str]] = {}


def _cached_json(key: str, build, request: Request) -> Response:
    start = time.perf_counter()
    hit = key in _DISCOVERY_CACHE
    if not hit:
        body = json.dumps(build(), ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode()
        _DISCOVERY_CACHE[key] = (body, '"' + hashlib.sha256(body).hexdigest() + '"')
    body, etag = _DISCOVERY_CACHE[key]
    dur = (time.perf_counter() - start) * 1000
    headers = {"ETag": etag, "Cache-Control": "public, max-age=300",
               "Server-Timing": f'{"cache" if hit else "generate"};dur={dur:.2f}'}
    inm = request.headers.get("if-none-match") or ""
    if etag in [t.strip() for t in inm.split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json", headers=headers)


_DISCOVERY_CACHE["x402"] = (
    lambda b: (b, '"' + hashlib.sha256(b).hexdigest() + '"')
)(json.dumps(x402_manifest(settings, settings.canonical_base_url),
             ensure_ascii=False, allow_nan=False,
             separators=(",", ":")).encode())


@app.get("/.well-known/x402")
@app.get("/.well-known/x402.json", include_in_schema=False)
async def well_known(request: Request):
    return _cached_json(
        "x402",
        lambda: x402_manifest(settings, settings.canonical_base_url),
        request)


@app.get("/openapi.json", include_in_schema=False)
async def openapi_document(request: Request):
    return _cached_json("openapi", app.openapi, request)


@app.get("/.well-known/402index-verify.txt", response_class=PlainTextResponse)
async def index402_verify():
    # 402index domain-ownership verification: serves the hash of the claim token.
    return "601fe28b27d1c454c6d900b5d52007d86743b77de9452f7fbd9ec7e86766e4ef"


@app.get("/.well-known/aipaygen-x402.txt", response_class=PlainTextResponse)
async def aipaygen_verify():
    # AIPayGen domain-ownership verification: serves the payTo wallet address.
    return settings.pay_to


@app.get("/.well-known/x402-trust.txt", response_class=PlainTextResponse)
async def x402_trust_verify():
    # x402 Trust provider verification: serves the operator public key
    # line (EC P-256, SPKI base64url). The private key stays off-host;
    # the matching claim was filed by the operator on 2027-01-01.
    return "x402-trust-verification=v1:MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAENnzJtYIINeMKHfwPHSiUzDwAQbpF3M6PAlLa0BJwn21JMCECXnaGDFACS5zJdwzQ3U7J1bV4t6xUycU7KDfWvw"


@app.get("/.well-known/agent-card.json")
async def agent_card_document(request: Request):
    return JSONResponse(agent_card(settings, settings.canonical_base_url))


@app.post("/mcp")
async def hosted_mcp_endpoint(request: Request):
    """Hosted MCP (Next-20 Item 2): streamable-HTTP MCP over the
    fleet's cheap tools — see app/services/hosted_mcp.py. Free
    transport (NOT a priced x402 resource, never in the manifest's
    resources): the JSON-RPC layer is stateless, and tools/call
    proxies to the target stall forwarding the caller's own
    payment/pack/pass headers, so the paywall it meets is the target
    route's own."""
    try:
        payload = await request.json()
    except Exception:  # noqa: BLE001 — a non-JSON body is a parse error
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error: body is not valid JSON"},
            },
            status_code=400,
        )
    status, body = await hosted_mcp_svc.handle_request(
        payload,
        hosted_mcp_svc.extract_forward_headers(request.headers),
        http_client=_fetch_client(),
    )
    if body is None:  # notification: accepted, no body
        return Response(status_code=status)
    return JSONResponse(body, status_code=status)


@app.get("/mcp")
@app.delete("/mcp")
async def hosted_mcp_no_stream():
    """Stateless mode offers no server-initiated stream: GET/DELETE
    on the MCP endpoint are 405 per the streamable-HTTP spec."""
    return JSONResponse(
        {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32000, "message": "method not allowed: this MCP endpoint is stateless; POST JSON-RPC messages"},
        },
        status_code=405,
        headers={"Allow": "POST"},
    )


@app.get("/.well-known/stability-manifest.json")
async def stability_manifest_document():
    # The signed pinned-route stability manifest, served VERBATIM as
    # committed at app/data/stability-manifest.json (generated + signed
    # VM-side by the fleet's stability_manifest.py). Absent file -> 404,
    # never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", "stability-manifest.json")
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type="application/json")

@app.get("/.well-known/verdict-row.json")
async def verdict_row_bundle_document():
    # The Fleet Discovery Bundle, served VERBATIM as committed at
    # app/data/verdict-row.json (generated + signed VM-side by the
    # fleet's discovery_bundle.py from route_registry.json). Absent
    # file -> 404, never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", "verdict-row.json")
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type="application/json")


@app.get("/.well-known/a2a-agent-card.json")
async def a2a_agent_card_document():
    # The registry-generated A2A dialect card, served VERBATIM as
    # committed at app/data/a2a-agent-card.json (generated VM-side by
    # discovery_bundle.py). The existing /.well-known/agent-card.json
    # is untouched. Absent file -> 404, never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", "a2a-agent-card.json")
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type="application/json")

@app.get("/.well-known/gradeability-report.json")
async def gradeability_report_document():
    # The Gradeability Self-Test Report, served VERBATIM as committed
    # at app/data/gradeability-report.json (generated + signed VM-side
    # by the fleet's gradeability_report.py from live discovery, fresh
    # unpaid probes, and the standing checker's state). Absent file ->
    # 404, never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", "gradeability-report.json")
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type="application/json")



def _serve_data_text(filename: str):
    # Committed text served VERBATIM (same pattern as the stability
    # manifest above): the canonical Inspector Quickstart Pack pages
    # live at app/data/quickstart-<lang>.txt. Absent file -> 404,
    # never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", filename)
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type="text/plain; charset=utf-8")


def _serve_data_file(filename: str, media_type: str):
    # Committed file served VERBATIM (same pattern as _serve_data_text):
    # the Verdict Row Tools Index pages live at app/data/tools-index.*
    # (generated VM-side by the fleet's tools_index.py from the five
    # stalls' live discovery docs). Absent file -> 404, never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", filename)
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return Response(content=payload, media_type=media_type)


@app.get("/tools", response_class=HTMLResponse)
async def tools_index_page():
    return _serve_data_file("tools-index.html", "text/html; charset=utf-8")


@app.get("/tools.json")
async def tools_index_json():
    return _serve_data_file("tools-index.json", "application/json")


@app.get("/changelog.atom")
async def changelog_atom():
    # Public changelog feed (Batch 2 #8): committed files served
    # VERBATIM, generated VM-side by the fleet's changelog_feed.py
    # from live stability manifests + checker history + build-log
    # backfill. Docs surface only — no priced route, no discovery
    # entry, /health's route count does not move.
    return _serve_data_file("changelog.atom", "application/atom+xml; charset=utf-8")


@app.get("/changelog.json")
async def changelog_json():
    return _serve_data_file("changelog.json", "application/json")


@app.get("/status", response_class=HTMLResponse)
async def fleet_status_page():
    # Fleet status page (Batch 2 #10): committed files served
    # VERBATIM, generated VM-side by the fleet's fleet_status.py
    # from the standing checker's own state (latest run only —
    # the page labels its window and timestamps honestly). Docs
    # surface only — no priced route, no discovery entry,
    # /health's route count does not move.
    return _serve_data_file("fleet-status.html", "text/html; charset=utf-8")


@app.get("/status.json")
async def fleet_status_json():
    return _serve_data_file("fleet-status.json", "application/json")


@app.get("/echo", response_class=HTMLResponse)
async def catalogue_echo_page():
    # Catalogue Echo page (Next-20 Item 6): committed files served
    # VERBATIM, generated VM-side by the fleet's echo_auditor.py from
    # a fresh catalogue read against the canonical route registry.
    # Docs surface only — no priced route, no discovery entry,
    # /health's route count does not move.
    return _serve_data_file("echo-status.html", "text/html; charset=utf-8")


@app.get("/echo.json")
async def catalogue_echo_json():
    return _serve_data_file("echo-status.json", "application/json")


@app.get("/quickstart/curl")
async def quickstart_curl():
    return _serve_data_text("quickstart-curl.txt")


@app.get("/quickstart/python")
async def quickstart_python():
    return _serve_data_text("quickstart-python.txt")


@app.get("/quickstart/typescript")
async def quickstart_typescript():
    return _serve_data_text("quickstart-typescript.txt")


@app.get("/skill.md", response_class=PlainTextResponse)
async def skill(request: Request):
    return skill_md(settings, _public_base(request))


@app.get("/llms.txt", response_class=PlainTextResponse)
async def llms(request: Request):
    return llms_txt(settings, _public_base(request))


@app.get("/llms-full.txt", response_class=PlainTextResponse)
async def llms_full_document():
    # llms-full.txt, served VERBATIM as committed at
    # app/data/llms-full.txt (generated VM-side by the fleet's
    # llms_full.py from route_registry.json + this stall's served
    # discovery/OpenAPI). Absent file -> 404, never fabricated.
    path = os.path.join(os.path.dirname(__file__), "data", "llms-full.txt")
    try:
        with open(path, "rb") as f:
            payload = f.read()
    except OSError:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return PlainTextResponse(payload.decode("utf-8"))


@app.get("/samples")
async def samples_index_route():
    """Free: index of this stall's sample responses (one per priced
    route), each labelled recorded vs schema-example with its target
    and recorded_at. Static committed data — never live."""
    return JSONResponse(samples_svc.index())


@app.get("/sample/{slug}")
async def sample_route(slug: str):
    """Free: one sample response body, served verbatim from the
    committed sample file. Carries sample=true + live=false in-band."""
    body = samples_svc.get(slug)
    if body is None:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return JSONResponse(body)


# --- sandbox twins (Next-20 #19) -------------------------------------------
# Free rehearsal twins of every priced route, registered after all
# priced routes exist (twins bind to their request models). Twin
# paths are absent from PRICE_UNITS: no paywall, no pack/pass
# debit, no loop block, no payer-memory record.
from .services import sandbox_twins as sandbox_twins_svc
sandbox_twins_svc.register_sandbox_twins(
    app,
    service="stall-row",
    priced_paths=PRICE_UNITS,
    manifest_samples=samples_svc._manifest()["samples"],
    sample_get=samples_svc.get,
)

def main() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=settings.port, reload=False)



# --- x402 browser-agent CORS (fleet upgrade 2026-12-05, item 8) -------------
# Browser-based agents can only pay a route if the 402 challenge is
# readable cross-origin and the payment retry is preflightable: the 402
# must expose PAYMENT-REQUIRED and preflight must allow PAYMENT-SIGNATURE
# (x402 v2) / X-PAYMENT (v1). Before this block, paid routes carried no
# CORS headers at all and OPTIONS returned 405. Payment remains the only
# auth; CORS here grants no data access. Registered last = outermost.
_X402_CORS_ALLOW_HEADERS = "Content-Type, PAYMENT-SIGNATURE, PAYMENT-REQUIRED, X-PAYMENT, Authorization"
_X402_CORS_EXPOSE_HEADERS = "PAYMENT-REQUIRED, PAYMENT-RESPONSE, X-PAYMENT-RESPONSE"


@app.middleware("http")
async def _x402_browser_cors(request: Request, call_next):
    # Priced routes only: the probe/claim surfaces keep their own
    # deliberately scoped CORS (see _probe_cors above) and free routes
    # stay header-free, as their tests pin. The path is matched on its
    # /v1/... tail: the PC host runs uvicorn with --root-path /<stall>,
    # and requests arrive prefixed (/stall-row/v1/...).
    _p = request.url.path
    _i = _p.find("/v1/")
    _rel = _p[_i:] if _i >= 0 else _p
    if _rel not in PRICE_UNITS:
        return await call_next(request)
    if request.method == "OPTIONS":
        return JSONResponse(
            {},
            status_code=204,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": _X402_CORS_ALLOW_HEADERS,
                "Access-Control-Expose-Headers": _X402_CORS_EXPOSE_HEADERS,
                "Access-Control-Max-Age": "600",
                "Vary": "Origin",
            },
        )
    response = await call_next(request)
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Expose-Headers"] = _X402_CORS_EXPOSE_HEADERS
    response.headers["Vary"] = "Origin"
    return response

if __name__ == "__main__":
    main()
