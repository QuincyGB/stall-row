"""Checks routes (deploy-all50 Phase 2, 2026-12-20).

#13 PDF-to-markdown: buyer supplies a base64 PDF (max 5 MB decoded);
the text layer is extracted with pypdf and returned as Markdown with
per-page provenance. No OCR: a scanned/image-only PDF returns
text_found=false rather than invented text. Buyer-supplied URLs are
never fetched (no SSRF surface).

#17 Email-domain deliverability verdict: MX / SPF / DMARC (+ DKIM for
buyer-supplied selectors) read from public DNS via DNS-over-HTTPS
(dns.google). Judgement only — mailboxes are never probed.

#18 Certificate/TLS check: one live TLS handshake to the buyer's host
on port 443 after a public-IP SSRF guard (every resolved address must
be a global address). Returns only what the peer certificate states.
Where outbound sockets are blocked the call fails closed
(UpstreamError, unsettled) — a certificate is never invented.
"""
from __future__ import annotations

import asyncio
import base64
import io
import ipaddress
import socket
import ssl
from datetime import datetime, timezone

from ..rpc import UpstreamError

UA = {"User-Agent": "Verdict Row Patrol patrol@verdictrow.com"}
MAX_PDF_BYTES = 5 * 1024 * 1024


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --- #13 PDF-to-markdown ---------------------------------------------------------

def pdf_to_markdown(pdf_b64: str) -> dict:
    try:
        raw = base64.b64decode(pdf_b64 or "", validate=True)
    except Exception as e:
        raise UpstreamError("pdf_markdown: body is not valid base64") from e
    if not raw:
        raise UpstreamError("pdf_markdown: empty PDF")
    if len(raw) > MAX_PDF_BYTES:
        raise UpstreamError("pdf_markdown: PDF exceeds 5 MB limit")
    if not raw.startswith(b"%PDF"):
        raise UpstreamError("pdf_markdown: bytes are not a PDF")
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        pages = [(p.extract_text() or "") for p in reader.pages]
    except Exception as e:
        raise UpstreamError(f"pdf_markdown: could not parse PDF: {e}") from e
    if not pages:
        raise UpstreamError("pdf_markdown: PDF has no pages")
    text_found = any(t.strip() for t in pages)
    out = [f"<!-- page {i} -->\n{t.strip()}" for i, t in enumerate(pages, 1)]
    return {"ok": True, "source": "pdf_text_layer", "pages": len(pages),
            "text_found": text_found, "ocr_used": False,
            "markdown": "\n\n".join(out),
            "limits": "Text layer only; no OCR. An image-only PDF returns "
                      "text_found=false with empty pages.",
            "checked_at": _now()}


# --- #17 Deliverability verdict (DNS-over-HTTPS) ---------------------------------

async def _doh(client, name: str, rtype: str) -> list[str]:
    r = await client.get("https://dns.google/resolve",
                         params={"name": name, "type": rtype}, headers=UA)
    if r.status_code == 429:
        raise UpstreamError("doh: rate limited (429, hard stop)")
    if r.status_code != 200:
        raise UpstreamError(f"doh: HTTP {r.status_code}")
    try:
        answers = r.json().get("Answer") or []
    except ValueError as e:
        raise UpstreamError("doh: non-JSON response") from e
    return [a.get("data", "") for a in answers]


async def deliverability_verdict(client, *, domain: str,
                                 dkim_selectors=None) -> dict:
    d = (domain or "").strip().lower().rstrip(".")
    if not d or "." not in d or " " in d:
        raise UpstreamError("deliverability: bad domain")
    mx = await _doh(client, d, "MX")
    txt = await _doh(client, d, "TXT")
    dmarc = await _doh(client, f"_dmarc.{d}", "TXT")
    joined = " ".join(txt)
    dmarc_joined = " ".join(dmarc)
    checks = {
        "mx_present": bool(mx),
        "spf_present": "v=spf1" in joined,
        "dmarc_present": "v=DMARC1" in dmarc_joined,
    }
    dkim = {}
    for sel in (dkim_selectors or [])[:5]:
        recs = await _doh(client, f"{sel}._domainkey.{d}", "TXT")
        dkim[sel] = any("v=DKIM1" in x or "p=" in x for x in recs)
    if dkim:
        checks["dkim_checked_selectors_present"] = all(dkim.values())
    issues = [k for k, v in checks.items() if not v]
    return {"ok": True, "source": "public_dns (dns.google DoH)", "domain": d,
            "checks": checks, "dkim": dkim, "issues": issues,
            "verdict": "pass" if not issues else "fix_needed",
            "limits": "DNS records only; mailboxes are never probed and "
                      "inbox placement is not predicted.",
            "checked_at": _now()}


# --- #19 ERC-8004 agent lookup -----------------------------------------------------

async def agent_lookup(rpc, *, agent_id: int) -> dict:
    """Identity-only ERC-8004 registry read on Base: resolves the
    agent's registered URI. Reputation is never asserted — the
    registry's reputation fields are self-reported and Sybil-able.
    Full card verification lives in the agent-card verifier service."""
    from .agentcard import resolve_agent_uri
    if not isinstance(agent_id, int) or agent_id < 0:
        raise UpstreamError("agent_lookup: agent_id must be a non-negative integer")
    uri = await resolve_agent_uri(rpc, agent_id)
    return {"ok": True, "source": "erc8004_registry_base",
            "agent_id": agent_id, "agent_uri": uri,
            "note": "identity only; reputation is not asserted by this route",
            "checked_at": _now()}


# --- #18 TLS / certificate check ---------------------------------------------------

def _tls_sync(host: str, port: int = 443, timeout: float = 6.0) -> dict:
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except Exception as e:
        raise UpstreamError(f"tls_check: cannot resolve {host}: {e}") from e
    ips = {info[4][0] for info in infos}
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
        raise UpstreamError(
            "tls_check: host resolves to a non-public address; refused")
    ctx = ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
                version = tls.version()
    except Exception as e:
        raise UpstreamError(
            f"tls_check: handshake failed: {type(e).__name__}: {e}") from e
    return {"ok": True, "source": "live_tls_handshake", "host": host,
            "tls_version": version,
            "not_after": cert.get("notAfter"),
            "not_before": cert.get("notBefore"),
            "issuer": dict(x[0] for x in cert.get("issuer", ())),
            "subject": dict(x[0] for x in cert.get("subject", ())),
            "san": [v for k, v in cert.get("subjectAltName", ()) if k == "DNS"],
            "checked_at": _now()}


async def tls_check(host: str) -> dict:
    h = (host or "").strip().lower()
    if not h or "." not in h or "://" in h or "/" in h or " " in h:
        raise UpstreamError("tls_check: host must be a bare hostname")
    return await asyncio.to_thread(_tls_sync, h)
