"""Preflight: POST /v1/preflight ($0.005) — the go / caution /
avoid an agent reads BEFORE paying an x402 endpoint.

Guard ($0.01) answers "is this sign sound and is this payTo
flagged?" Preflight answers the payment-moment question in full:
what will it cost me right now (the LIVE 402 quote), is it alive,
where is it listed, and what delivery evidence exists for it —
one cheap call designed to ride in front of every payment an
agent makes, including payments to sellers we have never seen.

Legs (all reads; the only probe is unpaid — this route never
pays, signs, or settles the target it judges):

  quote      — services/signread.py on the live endpoint: the
               challenge parsed (v1 + v2), the first accept's
               exact terms (amount, payTo, network, asset), and
               the SDK-compatibility verdict. A sign no standard
               client can parse is a hard AVOID: the buyer
               literally cannot pay it correctly.
  flags      — the Bad-payTo Registry (services/registry.py):
               the live challenge's payTo screened against the
               OFAC snapshot and the catalogue rotation/vanishing
               flags. A flagged payTo is a hard AVOID.
  presence   — services/catalogues.py: LIVE per-catalogue
               lookups (CDP Bazaar merchant read, PayAI
               listing-status, Settled peek). A failed lookup
               reads "unknown", never "not listed"; x402scan has
               no public per-resource lookup and is reported
               not_covered, never guessed.
  delivery   — the delivery-proof summary from this service's
               own records (services/scorebook.py): recorded
               check history for the target plus the patrol
               snapshot's defect/recovery rows — recoveries carry
               signed receipt ids, the strongest delivery proof
               this fleet holds. No records is stated as NO DATA,
               never dressed up as a pass: an unexamined endpoint
               caps the verdict at CAUTION.

Verdict words are the buyer's own: GO / CAUTION / AVOID. Hard
avoids override everything; every verdict carries its reasons —
a verdict without reasons is not delivered.

Targets: exactly one of url (one priced endpoint) or origin
(one seller). An origin names a seller, not one priced
endpoint, so an origin preflight carries quote=null and judges
the seller's known resources instead: discovery-doc liveness,
per-resource PayAI/Settled presence (first 5 resources), CDP
snapshot presence, and the origin's patrol record.

Decision shape (the developer sets policy; this route supplies
evidence): every response carries decision + reason_codes +
an evidence block (observations count, evidence_as_of,
evidence_age_seconds, evidence_state, confidence). The
insufficient-evidence state is explicit — evidence_state reads
"insufficient_evidence" and confidence "low" when nothing was
observed; an unexamined target is never dressed up as safe.

Pricing tiers (design, 2026-12-25): this route ships ONE tier —
the standard live check at $0.005 (live probe + live catalogue
lookups + records). Two further tiers are DESIGNED, NOT BUILT:
a cached-evidence answer for previously observed suppliers in
the $0.001–0.002 band (records only, no live probe), and a
batch mode (10 suppliers, ~$0.01) shaped for routers. The
headline price was not cut on zero demand data; the response
names the tier it served under "tier".

Recursion: a preflight is a terminal read. This route never
pays, signs, or settles the target, and never calls preflight
on anything — so a preflight payment cannot recursively
trigger another preflight. A target that IS a preflight route
is answered CAUTION with reason target_is_preflight instead of
being probed into a loop.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from . import catalogues as catalogues_svc
from . import fleetcheck as fleetcheck_svc
from . import registry as registry_svc
from . import scorebook as scorebook_svc
from . import signread as signread_svc

log = logging.getLogger("stall-row.preflight")

PRICE_UNITS = 5_000  # $0.005 — mirrors config.PRICE_UNITS

# An origin preflight presence-checks at most this many of the
# seller's known resources (each is two live catalogue lookups);
# the cap is stated in the response, never silent.
ORIGIN_PRESENCE_RESOURCES = 5

LIMITS = (
    "One unpaid probe plus live catalogue lookups and this "
    "service's own records, at call time. A settlement is not a "
    "delivery: the delivery-proof leg rests on recorded checks "
    "and the patrol snapshot's defect/recovery rows (patrol data "
    "as of the snapshot's own stamps — see its provenance), not "
    "on payment counts. Catalogue lookups that fail read "
    "unknown, never not listed; x402scan is not covered (no "
    "public per-resource lookup exists). The flags leg covers "
    "only the registry's two sources — a payTo absent from them "
    "is 'not flagged here', never 'clean everywhere'. This "
    "check is a terminal read: it never pays the target and "
    "never triggers a further preflight."
)

# The tier this build serves. Cached-evidence ($0.001–0.002)
# and batch (10 suppliers, ~$0.01) tiers are designed, not
# built — see the module docstring.
TIER = {
    "name": "standard_live",
    "price_usd": 0.005,
    "note": (
        "the standard live check; cached-evidence and batch "
        "tiers are designed but not yet built"
    ),
}


def _parse_ts(value) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _evidence_block(
    *,
    observations: int,
    stamps: list,
    hard_direct: bool,
    strong: bool,
) -> dict:
    """The evidence summary the decision rests on: how many
    observations, how fresh the newest one is, and an explicit
    state + confidence. Nothing observed is SAID, in the
    insufficient_evidence state — never smoothed over."""
    parsed = [p for p in (_parse_ts(s) for s in stamps) if p]
    as_of = max(parsed) if parsed else None
    age = None
    if as_of is not None:
        age = max(
            0, int((datetime.now(timezone.utc) - as_of).total_seconds())
        )
    if observations <= 0:
        state, confidence = "insufficient_evidence", "low"
    elif hard_direct or strong:
        state, confidence = "sufficient", "high"
    else:
        state, confidence = "sufficient", "medium"
    return {
        "observations": observations,
        "evidence_as_of": as_of.isoformat() if as_of else None,
        "evidence_age_seconds": age,
        "evidence_state": state,
        "confidence": confidence,
    }


def _decision_fields(verdict: str, reasons: list[dict], evidence: dict) -> dict:
    """decision + reason_codes + evidence, the shape a policy
    layer consumes (the developer sets policy; we supply the
    decision evidence)."""
    return {
        "decision": verdict,
        "reason_codes": [r.get("code") for r in reasons],
        "evidence": evidence,
        "tier": TIER,
        "payment_made_by_this_check": False,
    }


def _origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def _delivery_proof(book: dict) -> dict:
    """The delivery-proof block from a score book (url shape):
    recorded checks + patrol defects/recoveries, each under its
    own source label. Empty means NO DATA — the caller caps the
    verdict on exactly that."""
    live = book.get("live_checks") or {}
    patrol = book.get("patrol") or {}
    return {
        "checks_recorded": live.get("checks", 0),
        "by_status": live.get("by_status") or {},
        "first_checked_at": live.get("first_checked_at"),
        "last_checked_at": live.get("last_checked_at"),
        "patrol_open_defects": patrol.get("open_defects") or [],
        "patrol_open_defect_count": patrol.get("open_defect_count", 0),
        "patrol_recoveries": patrol.get("recoveries") or [],
        "patrol_recovery_count": patrol.get("recovery_count", 0),
        "patrol_receipt_ids": patrol.get("receipt_ids") or [],
        "patrol_provenance": patrol.get("provenance"),
        "has_data": bool(live.get("checks"))
        or bool(patrol.get("open_defect_count"))
        or bool(patrol.get("recovery_count")),
    }


async def _url_preflight(client, store, index_store, url: str) -> dict:
    # Recursion guard: a preflight route is never a preflight
    # target. Answered from the shape alone — no probe, no legs.
    if urlsplit(url).path.rstrip("/").endswith("/v1/preflight"):
        reasons = [
            {
                "code": "target_is_preflight",
                "detail": (
                    "the target is a preflight route itself; a "
                    "preflight payment must never trigger another "
                    "preflight — judge the endpoint the preflight "
                    "would have judged instead"
                ),
            }
        ]
        return {
            "target": {"type": "url", "value": url},
            "verdict": "CAUTION",
            "reasons": reasons,
            "quote": None,
            "liveness": {
                "http_status": None,
                "challenge_found": False,
                "x402_version": None,
                "sdk_compat": None,
                "defects": [],
            },
            "payto_flag": None,
            "presence": None,
            "delivery_proof": None,
            **_decision_fields(
                "CAUTION",
                reasons,
                _evidence_block(
                    observations=0, stamps=[], hard_direct=False, strong=False
                ),
            ),
            "limits": LIMITS,
        }
    sign = await signread_svc.sign_read(client, url)
    reasons: list[dict] = []
    hard_avoid = False
    caution = False

    # --- quote / liveness leg ------------------------------------
    first = (sign.get("accepts") or [None])[0]
    if not sign.get("challenge_found"):
        hard_avoid = True
        detail = (
            sign["defects"][0]["detail"]
            if sign.get("defects")
            else "no readable 402 challenge"
        )
        reasons.append({"code": "no_readable_sign", "detail": detail})
    else:
        compat = sign.get("sdk_compat") or {}
        python_ok = (compat.get("python") or {}).get("parses")
        if python_ok is False:
            hard_avoid = True
            failures = "; ".join(
                (compat.get("python") or {}).get("failures") or []
            )
            reasons.append(
                {
                    "code": "sdk_unparseable",
                    "detail": f"standard clients cannot resolve this sign: {failures}",
                }
            )
        for mismatch in sign.get("mismatches") or []:
            caution = True
            reasons.append(
                {
                    "code": "declared_mismatch",
                    "detail": (
                        f"declared {mismatch.get('field')} "
                        f"{mismatch.get('declared')!r} != live "
                        f"{mismatch.get('live')!r}"
                    ),
                }
            )

    # --- flags leg -------------------------------------------------
    flagged_entry = None
    pay_to = first.get("payTo") if first else None
    if pay_to:
        feed = registry_svc.build_feed(index_store)
        for entry in feed.get("entries") or []:
            if entry.get("pay_to") == pay_to.lower():
                flagged_entry = entry
                break
        if flagged_entry is not None:
            hard_avoid = True
            reasons.append(
                {
                    "code": "payto_flagged",
                    "detail": (
                        "payTo is in the bad-payTo registry: "
                        + ", ".join(flagged_entry.get("reasons") or [])
                    ),
                }
            )
        else:
            reasons.append(
                {
                    "code": "payto_not_flagged",
                    "detail": "payTo absent from the bad-payTo registry's sources",
                }
            )

    # --- presence leg ------------------------------------------------
    presence = await catalogues_svc.presence_for(
        client, pay_to=pay_to, resource_url=url
    )
    measured = [
        entry
        for name, entry in presence["catalogues"].items()
        if entry.get("status") in ("listed", "not_listed")
    ]
    if measured and presence["listed_count"] == 0:
        caution = True
        reasons.append(
            {
                "code": "listed_nowhere_measured",
                "detail": (
                    "no measured catalogue lists this resource "
                    f"({len(measured)} catalogue(s) answered)"
                ),
            }
        )
    elif presence["listed_count"]:
        reasons.append(
            {
                "code": "listed",
                "detail": (
                    "listed in: " + ", ".join(presence["listed_in"])
                ),
            }
        )

    # --- delivery-proof leg -------------------------------------------
    book = scorebook_svc.score_book(store, index_store, url=url)
    proof = _delivery_proof(book)
    if proof["patrol_open_defect_count"]:
        caution = True
        classes = sorted(
            {d.get("defect_class") for d in proof["patrol_open_defects"]}
        )
        reasons.append(
            {
                "code": "patrol_open_defects",
                "detail": (
                    "patrol snapshot holds open defect(s) for this "
                    f"resource: {', '.join(c for c in classes if c)} "
                    "(as of the snapshot's stamps, not live)"
                ),
            }
        )
    if not proof["has_data"] and presence["listed_count"] == 0:
        caution = True
        reasons.append(
            {
                "code": "no_delivery_proof",
                "detail": (
                    "no recorded checks, patrol rows, or measured "
                    "catalogue listing for this target — unexamined "
                    "is never called safe"
                ),
            }
        )
    live = book.get("live_checks") or {}
    if (live.get("payto_changes") or 0) > 0:
        caution = True
        reasons.append(
            {
                "code": "payto_moved_before",
                "detail": (
                    f"this resource has carried {live['payto_changes'] + 1} "
                    "distinct payTos across recorded checks"
                ),
            }
        )

    verdict = "AVOID" if hard_avoid else ("CAUTION" if caution else "GO")
    if verdict == "GO":
        reasons.append(
            {
                "code": "all_legs_clear",
                "detail": (
                    "sign parses for standard clients, payTo "
                    "unflagged, and delivery evidence or a measured "
                    "catalogue listing is on record"
                ),
            }
        )
    stamps = [proof.get("last_checked_at")]
    stamps += [d.get("last_seen") for d in proof["patrol_open_defects"]]
    stamps += [r.get("recovered_at") for r in proof["patrol_recoveries"]]
    if proof.get("patrol_provenance") and (
        proof["patrol_open_defect_count"] or proof["patrol_recovery_count"]
    ):
        # The snapshot's stamps date THIS target's evidence only
        # when the snapshot actually holds rows for it.
        stamps.append(proof["patrol_provenance"].get("generated_at"))
        stamps.append(proof["patrol_provenance"].get("patrol_as_of"))
    observations = (
        proof["checks_recorded"]
        + len(measured)
        + proof["patrol_open_defect_count"]
        + proof["patrol_recovery_count"]
    )
    evidence = _evidence_block(
        observations=observations,
        stamps=stamps,
        hard_direct=hard_avoid,
        strong=bool(proof["has_data"] and measured),
    )
    return {
        "target": {"type": "url", "value": url},
        "verdict": verdict,
        "reasons": reasons,
        **_decision_fields(verdict, reasons, evidence),
        "quote": first,
        "liveness": {
            "http_status": sign.get("http_status"),
            "challenge_found": bool(sign.get("challenge_found")),
            "x402_version": sign.get("x402_version"),
            "sdk_compat": sign.get("sdk_compat"),
            "defects": sign.get("defects"),
        },
        "payto_flag": flagged_entry,
        "presence": presence,
        "delivery_proof": proof,
        "limits": LIMITS,
    }


async def _origin_preflight(client, store, index_store, origin: str) -> dict:
    reasons: list[dict] = []
    caution = False

    # Discovery-doc liveness + the seller's declared resources.
    entries, priced_urls = await fleetcheck_svc._fetch_discovery(client, origin)
    discovery_live = bool(entries) or bool(priced_urls)

    book = scorebook_svc.score_book(store, index_store, origin=origin)
    known = sorted(set(priced_urls) | set((book.get("resources") or {}).keys()))
    checked = known[:ORIGIN_PRESENCE_RESOURCES]

    per_resource = []
    listed_somewhere = 0
    for resource in checked:
        payai, settled = await _payai_settled(client, resource)
        snap = scorebook_svc._catalogue_for_url(index_store, resource)
        cdp_listed = bool(snap.get("in_latest_snapshot"))
        row_listed = (
            cdp_listed
            or payai.get("status") == "listed"
            or settled.get("status") == "listed"
        )
        listed_somewhere += 1 if row_listed else 0
        per_resource.append(
            {
                "resource": resource,
                "cdp_bazaar_snapshots": {
                    "present_in_snapshots": snap.get("present_in_snapshots"),
                    "in_latest_snapshot": cdp_listed,
                },
                "payai": payai,
                "settled": settled,
                "listed_somewhere_measured": row_listed,
            }
        )

    patrol = book.get("patrol") or {}
    if patrol.get("open_defect_count"):
        caution = True
        reasons.append(
            {
                "code": "patrol_open_defects",
                "detail": (
                    f"patrol snapshot holds {patrol['open_defect_count']} "
                    "open defect(s) across this origin's routes "
                    "(as of the snapshot's stamps, not live)"
                ),
            }
        )
    if not discovery_live and not known:
        caution = True
        reasons.append(
            {
                "code": "origin_unexamined",
                "detail": (
                    "no live discovery document and no recorded "
                    "resources for this origin in our stores"
                ),
            }
        )
    if checked and listed_somewhere == 0:
        caution = True
        reasons.append(
            {
                "code": "listed_nowhere_measured",
                "detail": (
                    f"none of the {len(checked)} presence-checked "
                    "resources is listed in a measured catalogue"
                ),
            }
        )
    if listed_somewhere:
        reasons.append(
            {
                "code": "listed",
                "detail": (
                    f"{listed_somewhere} of {len(checked)} "
                    "presence-checked resources listed somewhere measured"
                ),
            }
        )

    verdict = "CAUTION" if caution else "GO"
    if verdict == "GO":
        reasons.append(
            {
                "code": "all_legs_clear",
                "detail": (
                    "discovery document live, resources listed in "
                    "measured catalogues, no open patrol defects"
                ),
            }
        )
    totals = book.get("totals") or {}
    measured_lookups = 0
    for row in per_resource:
        for key in ("payai", "settled"):
            if (row.get(key) or {}).get("status") in ("listed", "not_listed"):
                measured_lookups += 1
    stamps = [d.get("last_seen") for d in patrol.get("open_defects") or []]
    stamps += [r.get("recovered_at") for r in patrol.get("recoveries") or []]
    if patrol.get("provenance") and (
        patrol.get("open_defect_count") or patrol.get("recovery_count")
    ):
        stamps.append(patrol["provenance"].get("generated_at"))
        stamps.append(patrol["provenance"].get("patrol_as_of"))
    observations = (
        totals.get("checks", 0)
        + measured_lookups
        + patrol.get("open_defect_count", 0)
        + patrol.get("recovery_count", 0)
    )
    evidence = _evidence_block(
        observations=observations,
        stamps=stamps,
        hard_direct=False,
        strong=bool(
            discovery_live and totals.get("checks") and listed_somewhere
        ),
    )
    return {
        "target": {"type": "origin", "value": origin},
        "verdict": verdict,
        "reasons": reasons,
        **_decision_fields(verdict, reasons, evidence),
        "quote": None,
        "quote_note": (
            "an origin names a seller, not one priced endpoint — "
            "the live quote is per-endpoint; preflight the URL for it"
        ),
        "liveness": {
            "discovery_document_live": discovery_live,
            "declared_resources": len(priced_urls),
            "recorded_resources": totals.get("resources_seen", 0),
            "recorded_checks": totals.get("checks", 0),
        },
        "payto_flag": None,
        "presence": {
            "resources_known": len(known),
            "resources_checked": len(checked),
            "resources_checked_cap": ORIGIN_PRESENCE_RESOURCES,
            "listed_somewhere_measured": listed_somewhere,
            "per_resource": per_resource,
            "limits": (
                "CDP presence from the Index store's held CDP "
                "snapshots; PayAI and Settled from live lookups at "
                "call time; x402scan not covered (no public "
                "per-resource lookup exists)."
            ),
        },
        "delivery_proof": {
            "checks_recorded": totals.get("checks", 0),
            "resources_seen": totals.get("resources_seen", 0),
            "patrol_open_defects": patrol.get("open_defects") or [],
            "patrol_open_defect_count": patrol.get("open_defect_count", 0),
            "patrol_recoveries": patrol.get("recoveries") or [],
            "patrol_recovery_count": patrol.get("recovery_count", 0),
            "patrol_receipt_ids": patrol.get("receipt_ids") or [],
            "patrol_provenance": patrol.get("provenance"),
            "has_data": bool(totals.get("checks"))
            or bool(patrol.get("open_defect_count"))
            or bool(patrol.get("recovery_count")),
        },
        "limits": LIMITS,
    }


async def _payai_settled(client, resource: str):
    import asyncio

    return await asyncio.gather(
        catalogues_svc.payai_presence(client, resource),
        catalogues_svc.settled_presence(client, resource),
    )


async def preflight(client, store, index_store, *, url=None, origin=None) -> dict:
    """The preflight verdict for exactly one target. Raises
    ValueError (the handler's 422) when no target — or both — is
    named, and when the sign reader's SSRF guard refuses a URL
    target."""
    named = [bool(url), bool(origin)]
    if sum(named) != 1:
        raise ValueError("name exactly one target: url or origin")
    if url:
        return await _url_preflight(
            client, store, index_store, url.strip().rstrip("/")
        )
    return await _origin_preflight(
        client, store, index_store, origin.strip().rstrip("/")
    )
