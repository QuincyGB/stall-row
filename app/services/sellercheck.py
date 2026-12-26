"""Seller Check: POST /v1/seller-check ($0.03) — a seller's
self-audit: how do MY endpoints look from the buyer's side?

Fleet Check sweeps a fleet for health. Seller Check is the same
machinery pointed at the CALLER's own stall, packaged as the
report a seller actually needs before buyers and catalogues
judge them:

  sweep      — services/fleetcheck.py on the seller's origin
               (expanded from its own /.well-known/x402) plus any
               resource URLs named: every endpoint probed UNPAID
               and classified OK / DEGRADED / DOWN with the
               specific defect, and a per-origin grade. The
               declared-vs-live comparison inside the sweep IS
               the price-consistency check: a live amount or
               payTo that disagrees with the seller's own
               discovery declaration is named as a defect.
  presence   — services/catalogues.py per resource: LIVE
               lookups at CDP Bazaar (merchant read under the
               resource's own payTo), PayAI (listing-status) and
               Settled (peek). A failed lookup reads "unknown",
               never "not listed"; x402scan has no public
               per-resource lookup and is reported not_covered.
               Presence is checked for at most
               PRESENCE_RESOURCE_CAP resources per call; the cap
               is stated in the response, never silent.
  delivery   — the delivery-check record this service holds
               for the origin (services/scorebook.py): recorded
               check totals plus the patrol snapshot's open
               defects and recoveries (recoveries carry signed
               receipt ids), under the snapshot's own provenance
               stamps. Patrol data is as of its snapshot, never
               presented as live.

Read-only, structurally: every probe and lookup inside is
unpaid. No code path here can pay, sign, or settle anything —
a checker that pays the routes it checks would be grading its
own homework with the seller's money.

Delta shape (2026-12-25): a seller running this daily wants
the REGRESSION answer, not a static dump — so the response
carries changes_since_last_check against the baselines this
service actually holds (the recheck store's recorded checks
and the patrol snapshot), and every defect — live or patrol —
carries a STABLE incident_id (a hash of origin + resource +
defect kind), so the same defect reads as the same incident
on every check until it clears. Where no baseline exists the
block says so (no_baseline_first_check); nothing is diffed
against data we do not hold.

Settlement tests are a separate product, by design: a paid
settlement test is NEVER bundled into this check's price and
never runs without its own named price and a cost ceiling set
below the value of the monitoring that commissions it — a
test must never cost more than the check it supports. The
response states this under settlement_tests.
"""

from __future__ import annotations

import hashlib
import logging

import httpx

from . import catalogues as catalogues_svc
from . import fleetcheck as fleetcheck_svc
from . import scorebook as scorebook_svc

log = logging.getLogger("stall-row.sellercheck")

PRICE_UNITS = 30_000  # $0.03 — mirrors config.PRICE_UNITS

# Presence lookups per call are bounded (three live catalogue
# reads per resource); the sweep itself covers up to fleetcheck's
# MAX_RESOURCES. The cap is reported in the response.
PRESENCE_RESOURCE_CAP = 10

LIMITS = (
    "Unpaid probes and live catalogue lookups at call time. "
    "Price consistency compares the live challenge against the "
    "origin's own /.well-known/x402 declaration; an origin that "
    "publishes none is checked live-only, never guessed about. "
    "Catalogue lookups that fail read unknown, never not "
    "listed; x402scan is not covered (no public per-resource "
    "lookup exists). Delivery-check facts are the patrol "
    "snapshot's, as of its own stamps — periodic walks, not "
    "live data. This checker never pays, signs, or settles any "
    "route it probes. The delta block diffs against the "
    "recorded-check store and the patrol snapshot only — the "
    "baselines this service holds; patrol defect classes and "
    "live sweep defect codes are different vocabularies, so a "
    "patrol defect is called not-reproduced only when its "
    "resource sweeps completely clean in this check."
)

SETTLEMENT_TESTS = {
    "included_in_price": False,
    "performed": False,
    "priced_separately": True,
    "budget_rule": (
        "a paid settlement test is never bundled into this "
        "check and never runs without its own named price and "
        "a cost ceiling set below the value of the monitoring "
        "that commissions it — testing must never cost more "
        "than the check it supports"
    ),
    "note": (
        "every probe in this check is an unpaid 402 read; "
        "settlement-backed delivery testing is a separate, "
        "separately priced product"
    ),
}


def _incident_id(origin: str, url: str | None, kind: str | None) -> str:
    """Stable incident identifier: the same origin + resource +
    defect kind hashes to the same id on every check, so a
    seller's incident list diffs cleanly across days."""
    raw = f"{origin}|{url or ''}|{kind or ''}".encode()
    return "inc_" + hashlib.sha256(raw).hexdigest()[:12]


async def seller_check(
    client: httpx.AsyncClient,
    store,
    index_store,
    *,
    origin: str,
    resources: list[str] | None = None,
) -> dict:
    """One seller self-check. Raises ValueError (the handler's
    422) on an empty/oversized/SSRF-refused definition, before
    anything is probed."""
    origin = origin.strip().rstrip("/")
    definition = await fleetcheck_svc.validate_definition(
        resources, [origin]
    )
    # Which resources does the origin's own discovery declare?
    # (The sweep fetches it too; this read decides the
    # price-consistency denominator.)
    declared_entries, _priced = await fleetcheck_svc._fetch_discovery(
        client, origin
    )
    declared_urls = set(declared_entries.keys())

    result = await fleetcheck_svc.sweep(client, definition)
    rows = result["resources"]

    out_rows = []
    presence_checked = 0
    listed_in_counts = {"cdp_bazaar": 0, "payai": 0, "settled": 0}
    amount_mismatches = 0
    payto_mismatches = 0
    declared_checked = 0
    for row in rows:
        url = row["url"]
        defects = [
            {
                **defect,
                "incident_id": _incident_id(
                    origin, url, defect.get("code")
                ),
            }
            for defect in (row.get("defects") or [])
        ]
        for defect in defects:
            if defect.get("code") == "amount_mismatch":
                amount_mismatches += 1
            elif defect.get("code") == "payto_mismatch":
                payto_mismatches += 1
        is_declared = url.rstrip("/") in declared_urls or url in declared_urls
        if is_declared:
            declared_checked += 1
        presence = None
        if presence_checked < PRESENCE_RESOURCE_CAP:
            first = (row.get("accepts") or [None])[0]
            presence = await catalogues_svc.presence_for(
                client,
                pay_to=first.get("payTo") if first else None,
                resource_url=url,
            )
            presence_checked += 1
            for name in listed_in_counts:
                if name in presence["listed_in"]:
                    listed_in_counts[name] += 1
        out_rows.append(
            {
                "url": url,
                "origin": row.get("origin"),
                "verdict": row.get("verdict"),
                "alive": row.get("alive"),
                "http_status": row.get("http_status"),
                "challenge_ok": row.get("challenge_ok"),
                "accepts": row.get("accepts"),
                "defects": defects,
                "declared_in_discovery": is_declared,
                "presence": presence,
            }
        )

    book = scorebook_svc.score_book(store, index_store, origin=origin)
    patrol = book.get("patrol") or {}
    totals = book.get("totals") or {}
    recorded = book.get("resources") or {}

    # --- delta vs the baselines we hold -------------------------
    patrol_open = patrol.get("open_defects") or []
    patrol_keys = {
        ((d.get("url") or "").rstrip("/"), d.get("defect_class"))
        for d in patrol_open
    }
    clean_urls = {
        row["url"].rstrip("/")
        for row in out_rows
        if not row["defects"]
    }
    new_incidents = []
    for row in out_rows:
        for defect in row["defects"]:
            if (row["url"].rstrip("/"), defect.get("code")) not in patrol_keys:
                new_incidents.append(
                    {
                        "incident_id": defect["incident_id"],
                        "url": row["url"],
                        "code": defect.get("code"),
                    }
                )
    not_reproduced = [
        {
            "incident_id": _incident_id(
                origin, d.get("url"), d.get("defect_class")
            ),
            "url": d.get("url"),
            "defect_class": d.get("defect_class"),
        }
        for d in patrol_open
        if (d.get("url") or "").rstrip("/") in clean_urls
    ]
    firsts = [
        s.get("first_checked_at") for s in recorded.values()
    ]
    lasts = [s.get("last_checked_at") for s in recorded.values()]
    has_baseline = bool(totals.get("checks")) or bool(patrol_open) or bool(
        patrol.get("recovery_count")
    )
    changes = {
        "state": (
            "baseline_available" if has_baseline else "no_baseline_first_check"
        ),
        "baseline": {
            "recorded_checks": totals.get("checks", 0),
            "recorded_first_checked_at": min(
                [f for f in firsts if f], default=None
            ),
            "recorded_last_checked_at": max(
                [l for l in lasts if l], default=None
            ),
            "recorded_fingerprint_changes": totals.get("changed_count", 0),
            "patrol_provenance": patrol.get("provenance"),
        },
        "new_incidents": new_incidents,
        "new_incident_count": len(new_incidents),
        "patrol_defects_not_reproduced_live": not_reproduced,
        "patrol_defects_not_reproduced_count": len(not_reproduced),
        "note": (
            "New = a live defect in this check that the patrol "
            "snapshot baseline does not already hold open for "
            "that resource. Not-reproduced = a patrol open "
            "defect whose resource swept completely clean in "
            "this check. Incident ids are stable across checks."
            if has_baseline
            else "no recorded checks or patrol rows for this "
            "origin — this response is the first baseline; "
            "future checks diff against the recorded-check "
            "store and the patrol snapshot"
        ),
    }

    grade = None
    for entry in result["origins"]:
        if entry.get("origin") == origin:
            grade = entry
            break

    return {
        "origin": origin,
        "checked_at": result["checked_at"],
        "grade": grade,
        "origins": result["origins"],
        "summary": result["summary"],
        "resources": out_rows,
        "price_consistency": {
            "resources_declared_in_discovery": declared_checked,
            "amount_mismatches": amount_mismatches,
            "payto_mismatches": payto_mismatches,
            "note": (
                "Mismatches are the sweep's declared-vs-live "
                "defects: the live challenge disagrees with the "
                "amount or payTo in your own /.well-known/x402. "
                "Resources your discovery does not declare are "
                "checked live-only."
            ),
        },
        "presence_summary": {
            "resources_checked": presence_checked,
            "resources_cap": PRESENCE_RESOURCE_CAP,
            "listed_in_counts": listed_in_counts,
            "x402scan": "not_covered — no public per-resource lookup exists",
        },
        "delivery_check": {
            "recorded_checks": totals.get("checks", 0),
            "recorded_resources": totals.get("resources_seen", 0),
            "recorded_changed_count": totals.get("changed_count", 0),
            "patrol_open_defects": [
                {
                    **d,
                    "incident_id": _incident_id(
                        origin, d.get("url"), d.get("defect_class")
                    ),
                }
                for d in (patrol.get("open_defects") or [])
            ],
            "patrol_open_defect_count": patrol.get("open_defect_count", 0),
            "patrol_recoveries": patrol.get("recoveries") or [],
            "patrol_recovery_count": patrol.get("recovery_count", 0),
            "patrol_receipt_ids": patrol.get("receipt_ids") or [],
            "patrol_provenance": patrol.get("provenance"),
        },
        "changes_since_last_check": changes,
        "settlement_tests": SETTLEMENT_TESTS,
        "limits": LIMITS,
    }
