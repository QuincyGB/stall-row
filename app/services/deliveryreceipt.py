"""Signed delivery receipts (2026-12-25, inspector-wholesale item 5).

Probe-50 item 9 built a local prototype with a test key only. This
module production-izes the shape with a hard rule: it signs ONLY
when an operator-supplied signing key is present in the stall
environment, and it never generates, stores, or defaults a key.

  DELIVERY_RECEIPT_SIGNING_KEY — hex private key (0x…) whose address
  becomes `signer`; set it in the stall's Railway + PC environment
  to turn signing on. Unset (the current production state) every
  receipt is issued UNSIGNED and says so in-band: signature_status
  "unsigned_no_key_configured". Nothing here invents a signature.

A receipt binds: route, price_units, pay_to, issued_at (UTC), and a
SHA-256 digest of the delivered result (canonical JSON, sorted
keys). It does NOT claim a payer or a settlement tx — at delivery
time inside a handler the settlement identity is not yet known, and
a receipt that guessed it would be a fabricated proof. Settlement
linkage stays with the delivery ledger, which matches txs after the
fact. The canonical message is EIP-191 signed (personal_sign), the
same scheme the fleet's claims/nudge surfaces verify, and
`verify_receipt` recovers the signer with eth_account so any
inspector can check a receipt offline.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone

ENV_KEY = "DELIVERY_RECEIPT_SIGNING_KEY"

RECEIPT_KIND = "verdict-row-delivery-receipt/v1"


def _canonical(obj: dict) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def result_digest(result: dict) -> str:
    return hashlib.sha256(_canonical(result).encode("utf-8")).hexdigest()


def receipt_message(receipt_body: dict) -> str:
    """The exact EIP-191 message signed for a receipt body (the
    receipt dict without its signature fields)."""
    return RECEIPT_KIND + "\n" + _canonical(receipt_body)


def _signer_key() -> str | None:
    key = (os.environ.get(ENV_KEY) or "").strip()
    return key or None


def signer_address() -> str | None:
    """The address receipts would be signed by, or None when no key
    is configured. Never exposes the key itself."""
    key = _signer_key()
    if not key:
        return None
    try:
        from eth_account import Account

        return Account.from_key(key).address
    except Exception:  # noqa: BLE001 — a malformed key disables signing
        return None


def issue_receipt(
    *,
    route: str,
    price_units: int,
    pay_to: str,
    result: dict,
    issued_at: str | None = None,
) -> dict:
    """Build a delivery receipt for one delivered paid call.

    Signed when DELIVERY_RECEIPT_SIGNING_KEY is configured in the
    environment; otherwise returned unsigned with the status stated
    in-band. Never raises on a missing/bad key — an unsigned receipt
    is honest data, a crash would break a paid delivery."""
    body = {
        "kind": RECEIPT_KIND,
        "route": route,
        "price_units": price_units,
        "pay_to": pay_to,
        "issued_at": issued_at
        or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "result_sha256": result_digest(result),
    }
    key = _signer_key()
    if not key:
        return {
            **body,
            "signer": None,
            "signature": None,
            "signature_status": "unsigned_no_key_configured",
        }
    try:
        from eth_account import Account
        from eth_account.messages import encode_defunct

        acct = Account.from_key(key)
        sig = acct.sign_message(encode_defunct(text=receipt_message(body)))
        return {
            **body,
            "signer": acct.address,
            "signature": sig.signature.hex(),
            "signature_status": "signed_eip191",
        }
    except Exception:  # noqa: BLE001 — bad key material must not break delivery
        return {
            **body,
            "signer": None,
            "signature": None,
            "signature_status": "unsigned_key_unusable",
        }


def verify_receipt(receipt: dict) -> dict:
    """Recover the signer of a receipt and compare it to the
    receipt's claimed signer. Offline-checkable by any inspector."""
    if not isinstance(receipt, dict) or receipt.get("signature_status") != (
        "signed_eip191"
    ):
        return {"valid": False, "reason": "receipt is not signed"}
    body = {
        k: receipt.get(k)
        for k in ("kind", "route", "price_units", "pay_to", "issued_at",
                  "result_sha256")
    }
    try:
        from eth_account import Account
        from eth_account.messages import encode_defunct

        recovered = Account.recover_message(
            encode_defunct(text=receipt_message(body)),
            signature=receipt.get("signature"),
        )
    except Exception as e:  # noqa: BLE001
        return {"valid": False, "reason": f"recovery failed: {type(e).__name__}"}
    claimed = receipt.get("signer")
    return {
        "valid": bool(claimed) and recovered.lower() == str(claimed).lower(),
        "recovered_signer": recovered,
        "claimed_signer": claimed,
    }
