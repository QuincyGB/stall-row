"""Worked request/response examples for this stall's priced routes,
injected into the served OpenAPI document (Item 3 of the 2026-10-31
fleet build pass).

The example VALUES are this stall's canonical discovery examples
(app/discovery.py — the same input/output examples the Bazaar
extension and the free /sample payloads are built from), so the
OpenAPI pair can never drift from the shapes the stall already
publishes. They are FIXTURE values, marked in-band three ways: the
OpenAPI example object is named "worked_example", its summary says
"fixture values — not live data", and the operation carries
x-worked-example: {fixture: true}. No grader should mistake them
for live results; buy the route for live data.

Round 6 (AgentCash): the 200 schema is the SAME output-schema object
the bazaar extension publishes (discovery.ROUTES, single source — it
was {}), and body-less pack/pass buys declare their real empty-object
input schema. No route or price changes.
"""

from __future__ import annotations

import copy

from .discovery import ROUTES

WORKED_EXAMPLES: dict[str, tuple[dict, dict]] = {
    path: (route["input_example"], route["output_example"])
    for path, route in ROUTES.items()
}

FIXTURE_SUMMARY = (
    "Worked example — fixture values, not live data "
    "(same example this stall's discovery doc and free /sample publish)"
)


def add_worked_examples(schema: dict) -> dict:
    """Attach the worked request/response example pair to every
    priced operation in a generated OpenAPI document, in place."""
    paths = schema.get("paths") or {}
    for path, (request_example, response_example) in WORKED_EXAMPLES.items():
        op = (paths.get(path) or {}).get("post")
        if op is None:
            continue
        extension = {
            "fixture": True,
            "note": (
                "The request/response examples on this operation are "
                "worked examples with fixture values — real shapes, "
                "not live data."
            ),
        }
        if "requestBody" in op:
            content = op["requestBody"].setdefault("content", {}).setdefault(
                "application/json", {}
            )
            content["examples"] = {
                "worked_example": {
                    "summary": FIXTURE_SUMMARY,
                    "value": copy.deepcopy(request_example),
                }
            }
        else:
            # Body-less route (a pack/pass buy: the x402 payment alone
            # creates it). Declare the route's real input schema from
            # discovery.ROUTES (empty object for these buys), optional
            # so unpaid/no-body calls still reach the 402.
            _in = copy.deepcopy(ROUTES[path]["input_schema"])
            _in.setdefault("additionalProperties", False)
            op["requestBody"] = {
                "required": False,
                "content": {"application/json": {
                    "schema": _in,
                    "examples": {"worked_example": {
                        "summary": FIXTURE_SUMMARY,
                        "value": copy.deepcopy(request_example)}}}},
            }
            extension["request_example"] = copy.deepcopy(request_example)
            extension["request_note"] = (
                "This route takes no request body — the worked "
                "request example is the empty body {}."
            )
        op["x-worked-example"] = extension
        ok = op.setdefault("responses", {}).setdefault(
            "200", {"description": "Successful Response"}
        )
        rcontent = ok.setdefault("content", {}).setdefault(
            "application/json", {}
        )
        rcontent["schema"] = copy.deepcopy(ROUTES[path]["output_schema"])
        rcontent["examples"] = {
            "worked_example": {
                "summary": FIXTURE_SUMMARY,
                "value": copy.deepcopy(response_example),
            }
        }
    return schema


# --- AgentCash canonical discovery (x-payment-info) ---------------------------
# AgentCash / x402scan read /openapi.json as the canonical discovery
# document: every paid operation must carry x-payment-info (protocols +
# a fixed decimal-USD price) and declare responses.402, and the info
# block must carry x-guidance and a contact email (W8 spec section 3b,
# 2026-11-20). The amounts, network and payTo are passed in by main.py
# from the service's own settings -- the same values the x402 route
# configs charge and the live 402 challenge carries -- never restated
# here, so this metadata cannot drift from the runtime price.

PAYMENT_CONTACT = {"name": "Verdict Row", "email": "patrol@verdictrow.com"}


def add_payment_info(schema: dict, payment_ops: dict, guidance: str) -> dict:
    """Add info.x-guidance / info.contact and, for each paid operation
    in `payment_ops` (path -> {"amount": decimal-USD string,
    "protocols": [{"x402": {...}}, ...]}), its x-payment-info block and
    402 response declaration, in place."""
    info = schema.setdefault("info", {})
    info["x-guidance"] = guidance
    info["contact"] = dict(PAYMENT_CONTACT)
    paths = schema.get("paths") or {}
    for path, terms in payment_ops.items():
        op = (paths.get(path) or {}).get("post")
        if op is None:
            continue
        op["x-payment-info"] = {
            "protocols": copy.deepcopy(terms["protocols"]),
            "price": {
                "mode": "fixed",
                "currency": "USD",
                "amount": terms["amount"],
            },
        }
        op.setdefault("responses", {})["402"] = {
            "description": "Payment Required"
        }
    return schema
