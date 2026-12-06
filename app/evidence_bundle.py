"""Evidence bundle export (Next-20 item 12).

When a buyer opts in (request field ``evidence_bundle: true`` on a
report-producing route), the response gains an ``evidence_bundle``
object wrapping the exact report object delivered:

    {bundle_version, stall, route, issued_at, report, report_hash,
     signature, ...}

``report_hash`` is the SHA-256 over the canonical JSON of the report
(sorted keys, compact separators) — anyone holding the report can
recompute it.

Signing-key inventory for THIS app (checked 2026-12-06): stall-row
holds exactly one private key — the Ed25519 entitlement signing key,
loaded from the environment only (STALLROW_ENTITLEMENT_PRIVATE_KEY_B64,
app/services/entitlement.py ``load_private_key()``). It holds no EVM
private key (its eth-account use is signature RECOVERY in the claims
and nudge services), so bundles are signed with that Ed25519 key
over the raw bytes of the bundle hash when the key is configured,
and ship ``signature: null`` with the note below when it is not.
No key is ever invented or embedded here.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Callable

BUNDLE_VERSION = "1.0"

UNSIGNED_NOTE = (
    "unsigned: the entitlement Ed25519 signing key "
    "(STALLROW_ENTITLEMENT_PRIVATE_KEY_B64) is not configured in "
    "this deployment's environment, and this service holds no other "
    "signing key; the bundle is hash-sealed only. Verify "
    "report_hash over the canonical JSON of report."
)


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def report_hash(report: dict) -> str:
    return hashlib.sha256(canonical_json(report).encode("utf-8")).hexdigest()


def attach_evidence_bundle(
    response,
    *,
    stall: str,
    route: str,
    sign: Callable[[str], dict | None] | None = None,
    unsigned_note: str = UNSIGNED_NOTE,
):
    """Return `response` with an evidence_bundle attached. Non-dict
    responses (error JSONResponses) pass through untouched, and a
    response already carrying a bundle is never double-wrapped: the
    hashed report is the response exactly as delivered without the
    bundle. ``sign`` receives the hex report_hash and returns the
    signature fields to merge into the bundle, or None to ship the
    unsigned form."""
    if not isinstance(response, dict):
        return response
    report = {k: v for k, v in response.items() if k != "evidence_bundle"}
    digest = report_hash(report)
    bundle: dict = {
        "bundle_version": BUNDLE_VERSION,
        "stall": stall,
        "route": route,
        "issued_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "report": report,
        "report_hash": digest,
    }
    signed = sign(digest) if sign is not None else None
    if signed:
        bundle.update(signed)
    else:
        bundle["signature"] = None
        bundle["signature_note"] = unsigned_note
    return {**report, "evidence_bundle": bundle}
