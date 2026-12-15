"""Public browser/crawler surfaces (2026-12-15).

Crawler files list public docs only. (Browser CORS for priced routes
already lives in app/main.py, scoped to priced paths; nothing here
widens it.) The paycheck.json shape is
Lumiere PayCheck's published seller format: {"payTo": ["<wallet>", ...]}
(https://lumierepaycheck.org/docs/sellers, read 2026-12-15); no tests
block is published. Operated by Verdict Row.
"""
from __future__ import annotations

import hashlib
import json

from fastapi.responses import JSONResponse, PlainTextResponse, Response

DOCS = ("/llms.txt", "/llms-full.txt", "/skill.md", "/openapi.json",
        "/.well-known/x402", "/.well-known/agent-card.json")


def install_public_surfaces(app, settings) -> None:
    base = settings.canonical_base_url.rstrip("/")

    @app.get("/robots.txt", include_in_schema=False)
    async def robots_txt():
        return PlainTextResponse(
            f"User-agent: *\nAllow: /\nSitemap: {base}/sitemap.xml\n")

    @app.get("/sitemap.xml", include_in_schema=False)
    async def sitemap_xml():
        urls = "".join(f"  <url><loc>{base}{p}</loc></url>\n" for p in DOCS)
        return Response(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + urls + "</urlset>\n", media_type="application/xml")

    @app.get("/.well-known/security.txt", include_in_schema=False)
    async def security_txt():
        return PlainTextResponse(
            "Contact: mailto:patrol@verdictrow.com\n"
            "Expires: 2027-06-14T00:00:00.000Z\n"
            "Preferred-Languages: en\n"
            f"Canonical: {base}/.well-known/security.txt\n"
            "Policy: https://verdictrow.com/security/\n")

    @app.get("/.well-known/paycheck.json", include_in_schema=False)
    async def paycheck_json():
        wallets = [settings.pay_to]
        solana = getattr(settings, "solana_pay_to", None)
        if solana:
            wallets.append(solana)
        return JSONResponse({"payTo": wallets})


def etag_json(payload, request) -> Response:
    """Discovery JSON with a strong ETag. Body is rebuilt per request
    (never a stale in-process copy); identical bytes revalidate to 304."""
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()
    etag = '"' + hashlib.sha256(body).hexdigest() + '"'
    headers = {"ETag": etag, "Cache-Control": "public, max-age=300"}
    inm = request.headers.get("if-none-match") or ""
    if etag in [t.strip() for t in inm.split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(content=body, media_type="application/json",
                    headers=headers)
