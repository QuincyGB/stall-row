"""Company Lookup — one company identity read from free public data.

Sources (all public, no keys, no personal-contact data):
- SEC EDGAR (company_tickers.json + submissions JSON). SEC fair
  access: a declared User-Agent naming the service and a contact,
  and at most 10 requests/second. We stay far under that: the ticker
  file is cached for 24 hours, submissions for an hour, and SEC
  requests are serialised at least 0.15s apart.
- GLEIF LEI records API (legal name, LEI, jurisdiction, status).
- Wikidata entity search (CC0; label + description only).
- OpenAlex institutions (CC0; polite pool via mailto).

Honesty rules: a company is only "matched" from records a source
actually returned, scored by a stated name rule. Two equally good
identity records in one source are "ambiguous" (candidates listed,
no pick invented); nothing above the floor is "no_match". A source
that fails is named in ``sources``; if every source fails the call
raises UpstreamError, so the handler answers 502 and the payment is
never settled. No emails, people, or lead data are read or returned.
"""

from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from difflib import SequenceMatcher

from ..rpc import UpstreamError

USER_AGENT = "Verdict Row Patrol patrol@verdictrow.com"
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
GLEIF_URL = "https://api.gleif.org/api/v1/lei-records"
WIKIDATA_URL = "https://www.wikidata.org/w/api.php"
OPENALEX_URL = "https://api.openalex.org/institutions"

ATTRIBUTION = (
    "SEC EDGAR (public filings data), GLEIF LEI data, "
    "Wikidata (CC0), OpenAlex (CC0)"
)
LIMITS = (
    "Public-registry identity only: SEC covers US filers, GLEIF "
    "entities with an LEI, Wikidata/OpenAlex what they index. "
    "Absence is not proof a company does not exist. Confidence is a "
    "name-match score plus corroboration, not a legal determination."
)

_SUFFIXES = {
    "inc", "incorporated", "corp", "corporation", "co", "company",
    "ltd", "limited", "llc", "plc", "gmbh", "sa", "ag", "nv", "bv",
    "srl", "pty", "holdings", "group", "the",
}
_SCORE_FLOOR = 0.65
_MATCH_SCORE = 0.9

_cache: dict[str, tuple[float, object]] = {}
_sec_lock = asyncio.Lock()
_sec_last = 0.0


def clear_cache() -> None:
    _cache.clear()


def _norm(name: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (name or "").lower()))


def _core(name: str) -> str:
    words = [w for w in _norm(name).split() if w not in _SUFFIXES]
    return " ".join(words) or _norm(name)


def name_score(query: str, candidate: str) -> float:
    """Stated rule: exact 1.0, suffix-stripped exact 0.95, one core
    containing the other 0.8, else the SequenceMatcher ratio."""
    if not query or not candidate:
        return 0.0
    if _norm(query) == _norm(candidate):
        return 1.0
    q, c = _core(query), _core(candidate)
    if q == c:
        return 0.95
    if q and c and (q in c or c in q):
        return 0.8
    return round(SequenceMatcher(None, q, c).ratio(), 3)


async def _get_json(client, url: str, *, params=None, headers=None,
                    cache_key: str | None = None, ttl: float = 3600):
    if cache_key:
        hit = _cache.get(cache_key)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    resp = await client.get(url, params=params, headers=headers or {})
    if resp.status_code != 200:
        raise UpstreamError(f"{url.split('/')[2]} answered {resp.status_code}")
    data = resp.json()
    if cache_key:
        _cache[cache_key] = (time.monotonic() + ttl, data)
    return data


async def _sec_json(client, url: str, cache_key: str, ttl: float):
    """One SEC request, declared and rate-limited well under the
    SEC's 10/second fair-access cap (serial, >=0.15s apart)."""
    global _sec_last
    hit = _cache.get(cache_key)
    if hit and hit[0] > time.monotonic():
        return hit[1]
    async with _sec_lock:
        wait = _sec_last + 0.15 - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        try:
            return await _get_json(
                client, url,
                headers={"User-Agent": USER_AGENT,
                         "Accept-Encoding": "gzip, deflate"},
                cache_key=cache_key, ttl=ttl,
            )
        finally:
            _sec_last = time.monotonic()


async def _sec(client, query: str) -> list[dict]:
    data = await _sec_json(client, SEC_TICKERS_URL, "sec:tickers", 86400)
    rows = data.values() if isinstance(data, dict) else []
    out = []
    q = query.strip().upper()
    for row in rows:
        if not isinstance(row, dict):
            continue
        ticker = str(row.get("ticker") or "")
        title = str(row.get("title") or "")
        exact_id = q == ticker.upper() or (
            query.strip().isdigit() and int(query.strip()) == row.get("cik_str")
        )
        score = 1.0 if exact_id else name_score(query, title)
        if score >= _SCORE_FLOOR:
            out.append({
                "source": "sec_edgar", "name": title, "score": score,
                "cik": row.get("cik_str"), "ticker": ticker or None,
                "country": "US",
            })
    return sorted(out, key=lambda c: -c["score"])[:5]


async def _sec_detail(client, cik: int) -> dict:
    data = await _sec_json(
        client, SEC_SUBMISSIONS_URL.format(cik=int(cik)),
        f"sec:submissions:{int(cik)}", 3600,
    )
    return data if isinstance(data, dict) else {}


async def _gleif(client, query: str, country: str | None) -> list[dict]:
    lei = query.strip().upper()
    if re.fullmatch(r"[A-Z0-9]{20}", lei):
        data = await _get_json(
            client, f"{GLEIF_URL}/{lei}",
            headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.api+json"},
            cache_key=f"gleif:{lei}",
        )
        records = [data.get("data")] if isinstance(data.get("data"), dict) else []
        exact = True
    else:
        params = {"filter[entity.legalName]": query, "page[size]": 10}
        if country:
            params["filter[entity.legalAddress.country]"] = country
        data = await _get_json(
            client, GLEIF_URL, params=params,
            headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.api+json"},
            cache_key=f"gleif:{_norm(query)}:{country or ''}",
        )
        records = data.get("data") or []
        exact = False
    out = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        attrs = rec.get("attributes") or {}
        entity = attrs.get("entity") or {}
        name = (entity.get("legalName") or {}).get("name") or ""
        score = 1.0 if exact else name_score(query, name)
        if score < _SCORE_FLOOR:
            continue
        legal = entity.get("legalAddress") or {}
        out.append({
            "source": "gleif", "name": name, "score": score,
            "lei": rec.get("id") or attrs.get("lei"),
            "jurisdiction": entity.get("jurisdiction"),
            "country": legal.get("country"),
            "city": legal.get("city"),
            "legal_form": (entity.get("legalForm") or {}).get("id"),
            "entity_status": entity.get("status"),
            "registration_status": (attrs.get("registration") or {}).get("status"),
        })
    return sorted(out, key=lambda c: -c["score"])[:5]


async def _wikidata(client, query: str) -> list[dict]:
    data = await _get_json(
        client, WIKIDATA_URL,
        params={"action": "wbsearchentities", "search": query,
                "language": "en", "format": "json", "limit": 5,
                "type": "item"},
        headers={"User-Agent": USER_AGENT},
        cache_key=f"wikidata:{_norm(query)}",
    )
    out = []
    for row in data.get("search") or []:
        label = row.get("label") or ""
        score = name_score(query, label)
        if score >= _SCORE_FLOOR:
            out.append({
                "source": "wikidata", "name": label, "score": score,
                "wikidata_id": row.get("id"),
                "description": row.get("description"),
                "url": row.get("concepturi"),
            })
    return sorted(out, key=lambda c: -c["score"])[:5]


async def _openalex(client, query: str) -> list[dict]:
    data = await _get_json(
        client, OPENALEX_URL,
        params={"search": query, "per-page": 5,
                "mailto": "patrol@verdictrow.com"},
        headers={"User-Agent": USER_AGENT},
        cache_key=f"openalex:{_norm(query)}",
    )
    out = []
    for row in data.get("results") or []:
        label = row.get("display_name") or ""
        score = name_score(query, label)
        if score >= _SCORE_FLOOR:
            out.append({
                "source": "openalex", "name": label, "score": score,
                "openalex_id": row.get("id"),
                "country": row.get("country_code"),
                "type": row.get("type"),
                "website": row.get("homepage_url"),
                "works_count": row.get("works_count"),
            })
    return sorted(out, key=lambda c: -c["score"])[:5]


async def company_lookup(client, query: str, country: str | None = None) -> dict:
    query = (query or "").strip()
    if not query or len(query) > 200:
        raise ValueError("query must be 1-200 characters")
    country = (country or "").strip().upper() or None
    if country and not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError("country must be a 2-letter code")

    jobs = {
        "sec_edgar": _sec(client, query),
        "gleif": _gleif(client, query, country),
        "wikidata": _wikidata(client, query),
        "openalex": _openalex(client, query),
    }
    results = await asyncio.gather(*jobs.values(), return_exceptions=True)
    by_source: dict[str, list[dict]] = {}
    sources = []
    for name, result in zip(jobs, results):
        if isinstance(result, BaseException):
            sources.append({"source": name, "status": "error",
                            "candidates": 0, "detail": str(result)[:160]})
            by_source[name] = []
        else:
            rows = result
            if country and name in ("sec_edgar", "gleif", "openalex"):
                rows = [r for r in rows if not r.get("country")
                        or r["country"] == country]
            by_source[name] = rows
            sources.append({"source": name, "status": "ok",
                            "candidates": len(rows), "detail": None})
    if all(s["status"] == "error" for s in sources):
        raise UpstreamError("all company data sources failed")

    candidates = [c for rows in by_source.values() for c in rows]
    candidates.sort(key=lambda c: -c["score"])
    base = {
        "query": query, "country": country, "sources": sources,
        "attribution": ATTRIBUTION, "limits": LIMITS,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    if not candidates:
        return {**base, "status": "no_match", "confidence": 0.0,
                "confidence_basis": "no source returned a candidate "
                f"scoring at least {_SCORE_FLOOR}",
                "company": None, "candidates": []}

    # Ambiguity: one identity source holding two equally good records
    # (same name, different LEI/CIK) — never pick one silently.
    for name in ("gleif", "sec_edgar"):
        rows = by_source[name]
        if (len(rows) >= 2 and rows[0]["score"] >= _MATCH_SCORE
                and rows[0]["score"] - rows[1]["score"] <= 0.05):
            return {**base, "status": "ambiguous",
                    "confidence": round(rows[0]["score"] * 0.5, 3),
                    "confidence_basis": f"{name} returned multiple "
                    "equally scoring identity records; refine with "
                    "country, ticker, CIK, or LEI",
                    "company": None, "candidates": candidates[:10]}

    identity = [c for n in ("gleif", "sec_edgar") for c in by_source[n][:1]
                if c["score"] >= _MATCH_SCORE]
    top = candidates[0]
    if not identity and top["score"] < _MATCH_SCORE:
        return {**base, "status": "ambiguous",
                "confidence": round(top["score"] * 0.5, 3),
                "confidence_basis": "only weak name matches; no record "
                f"scored at least {_MATCH_SCORE}",
                "company": None, "candidates": candidates[:10]}

    gleif = by_source["gleif"][0] if by_source["gleif"] and by_source["gleif"][0]["score"] >= _MATCH_SCORE else None
    sec = by_source["sec_edgar"][0] if by_source["sec_edgar"] and by_source["sec_edgar"][0]["score"] >= _MATCH_SCORE else None
    wiki = by_source["wikidata"][0] if by_source["wikidata"] and by_source["wikidata"][0]["score"] >= _MATCH_SCORE else None
    alex = by_source["openalex"][0] if by_source["openalex"] and by_source["openalex"][0]["score"] >= _MATCH_SCORE else None
    # An identifier query anchors on its own registry; records from
    # other sources merge only when their names agree with the anchor
    # (a ticker must never inherit an unrelated same-string LEI).
    if re.fullmatch(r"[A-Z0-9]{20}", query.upper()):
        anchor = gleif or top
    elif sec and (query.isdigit() or query.upper() == (sec.get("ticker") or "").upper()):
        anchor = sec
    else:
        anchor = gleif or sec or top
    def _agrees(row):
        return row if row and (row is anchor or name_score(anchor["name"], row["name"]) >= 0.8) else None
    gleif, sec, wiki, alex = _agrees(gleif), _agrees(sec), _agrees(wiki), _agrees(alex)
    company = {
        "name": anchor.get("name"),
        "lei": (gleif or {}).get("lei"),
        "cik": (sec or {}).get("cik"),
        "ticker": (sec or {}).get("ticker"),
        "jurisdiction": (gleif or {}).get("jurisdiction"),
        "country": (gleif or sec or alex or {}).get("country"),
        "city": (gleif or {}).get("city"),
        "legal_form": (gleif or {}).get("legal_form"),
        "entity_status": (gleif or {}).get("entity_status"),
        "registration_status": (gleif or {}).get("registration_status"),
        "sic": None, "sic_description": None, "exchanges": [],
        "wikidata_id": (wiki or {}).get("wikidata_id"),
        "description": (wiki or {}).get("description"),
        "openalex_id": (alex or {}).get("openalex_id"),
        "website": (alex or {}).get("website"),
        "works_count": (alex or {}).get("works_count"),
    }
    if sec and sec.get("cik") is not None:
        try:
            detail = await _sec_detail(client, sec["cik"])
            company["sic"] = detail.get("sic") or None
            company["sic_description"] = detail.get("sicDescription")
            company["exchanges"] = [e for e in detail.get("exchanges") or [] if e]
        except Exception:  # noqa: BLE001 — detail is additive; ticker hit stands
            pass
    corroborating = [c for c in (gleif, sec, wiki, alex) if c]
    confidence = min(0.99, anchor["score"] * 0.9 + 0.03 * (len(corroborating) - 1))
    return {
        **base, "status": "matched", "confidence": round(confidence, 3),
        "confidence_basis": f"best name score {anchor['score']} from "
        f"{anchor['source']}, {len(corroborating)} source(s) at or "
        f"above {_MATCH_SCORE}",
        "company": company, "candidates": candidates[:10],
    }
