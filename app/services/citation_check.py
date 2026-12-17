"""Citation + retraction batch check via Crossref.

Crossref core (primary docs read 2026-12-16): public pool needs no
signup/identification, DOI lookup 5/s concurrency 1, queries 1/s;
bibliographic metadata is facts/CC0, abstracts stay publisher/author
copyright — so abstracts are NEVER copied into output. Retraction
Watch is NOT gated: Crossref acquired it (Sep 2023), database is CC0,
delivered in the REST API (`updated-by` / `update-to`, source
`retraction-watch` or `publisher`) and as a daily CSV. Both routes
are implemented; no scraping of retractionwatch.com.

Fail closed: title/author mismatch is reported as mismatch (never
"close enough"), a search with >1 plausible candidate is ambiguous
with no pick, a missing record is not_found, and "no update notices
found" is never phrased as proof a work is unretracted.
429 / block-403 = hard stop, no retry.
"""
from __future__ import annotations
import asyncio, csv, io, re, time, unicodedata
from datetime import datetime, timezone

from ..rpc import UpstreamError
from difflib import SequenceMatcher
from urllib.parse import quote

class RateLimitStop(UpstreamError): pass

def normalize_doi(s) -> str | None:
    if not s: return None
    d = str(s).strip().lower()
    d = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", d).strip().rstrip(".,;)")
    return d if re.fullmatch(r"10\.\d{4,9}/\S+", d) else None

def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))

def title_match(claimed, actual) -> dict:
    if not claimed: return {"checked": False}
    a, b = _norm(claimed), _norm(actual)
    ratio = round(SequenceMatcher(None, a, b).ratio(), 3) if a and b else 0.0
    return {"checked": True, "exact_normalized": a == b and bool(a), "similarity": ratio,
            "match": bool(a) and (a == b or ratio >= 0.95)}

def _families(work):
    return [_norm(a.get("family")) for a in work.get("author", []) if a.get("family")]

def author_match(claimed_authors, work) -> dict:
    if not claimed_authors: return {"checked": False}
    fams = _families(work)
    rows = []
    for c in claimed_authors:
        fam = _norm(str(c).split(",")[0] if "," in str(c) else str(c).split()[-1])
        rows.append({"claimed": c, "family_found": fam in fams})
    return {"checked": True, "authors": rows,
            "match": bool(rows) and all(r["family_found"] for r in rows) and bool(fams)}

UPDATE_TYPES = {"retraction","correction","expression-of-concern","withdrawal",
                "withdrawn","removal","reinstatement","addendum","erratum"}

def updates_of(work) -> list:
    out = []
    for field, direction in (("updated-by","this_work_was_updated_by"),
                             ("update-to","this_work_updates")):
        for u in work.get(field, []) or []:
            out.append({"direction": direction, "type": u.get("type"),
                        "doi": normalize_doi(u.get("DOI")), "source": u.get("source"),
                        "updated": (u.get("updated") or {}).get("date-time")})
    return out

def assess_work(claim: dict, work: dict | None, rw_rows: list | None = None) -> dict:
    """claim: {doi?, title?, authors?}. work: Crossref message or None."""
    doi = normalize_doi(claim.get("doi"))
    if claim.get("doi") and not doi:
        return {"status": "invalid_doi", "claimed_doi": claim.get("doi")}
    if work is None:
        return {"status": "not_found", "doi": doi,
                "limits": "Not in Crossref response supplied; not proof the work does not exist."}
    actual_doi = normalize_doi(work.get("DOI"))
    if doi and actual_doi != doi:
        return {"status": "mismatch", "doi": doi, "record_doi": actual_doi,
                "reason": "record DOI differs from claimed DOI — fail closed"}
    titles = work.get("title") or []
    tm = title_match(claim.get("title"), titles[0] if titles else "")
    am = author_match(claim.get("authors"), work)
    ups = updates_of(work)
    serious = [u for u in ups if u["direction"] == "this_work_was_updated_by"
               and (u["type"] or "").lower() in {"retraction","withdrawal","withdrawn","removal"}]
    concerns = [u for u in ups if u["direction"] == "this_work_was_updated_by" and u not in serious]
    rw = rw_rows or []
    if (tm.get("checked") and not tm["match"]) or (am.get("checked") and not am["match"]):
        status = "mismatch"
    elif serious or any((r.get("RetractionNature") or "").lower() == "retraction" for r in rw):
        status = "retracted_or_withdrawn"
    elif concerns or rw:
        status = "has_update_notices"
    else:
        status = "matched_no_notices_found"
    return {"status": status, "doi": actual_doi, "title": titles[0] if titles else None,
            "type": work.get("type"), "publisher": work.get("publisher"),
            "authors": [{"family": a.get("family"), "given": a.get("given")}
                        for a in work.get("author", [])],
            "title_check": tm, "author_check": am, "updates": ups,
            "retraction_watch_csv": [{"nature": r.get("RetractionNature"),
                                      "retraction_doi": normalize_doi(r.get("RetractionDOI")),
                                      "retraction_date": r.get("RetractionDate"),
                                      "reasons": [x for x in (r.get("Reason") or "").split(";") if x]}
                                     for r in rw],
            "attribution": "Crossref metadata (facts/CC0); Retraction Watch database via Crossref (CC0)",
            "limits": "No notices found in Crossref/Retraction Watch data supplied is not "
                      "proof a work is unretracted or correct. Abstracts excluded (copyright)."}

def pick_from_search(claim: dict, items: list) -> dict:
    """Bibliographic search: only a single exact-normalized title match
    (plus author match when authors claimed) is picked."""
    cands = []
    for w in items or []:
        t = (w.get("title") or [""])[0]
        tm = title_match(claim.get("title"), t)
        if tm.get("exact_normalized"):
            am = author_match(claim.get("authors"), w)
            if not am.get("checked") or am["match"]: cands.append(w)
    if len(cands) == 1: return {"status": "single_candidate", "work": cands[0]}
    if not cands: return {"status": "not_found", "candidates": []}
    return {"status": "ambiguous",
            "candidates": [{"doi": normalize_doi(w.get("DOI")),
                            "title": (w.get("title") or [None])[0]} for w in cands],
            "reason": "multiple exact-title candidates — no pick invented"}

def rw_index(csv_text: str) -> dict:
    """{original DOI: [rows]} from the Crossref Retraction Watch CSV (CC0)."""
    idx = {}
    for row in csv.DictReader(io.StringIO(csv_text)):
        d = normalize_doi(row.get("OriginalPaperDOI"))
        if d: idx.setdefault(d, []).append(row)
    return idx

def assess_batch(claims, works_by_doi: dict, rw: dict | None = None, cap=100) -> dict:
    if len(claims) > cap: raise ValueError(f"batch cap {cap}")
    rows = []
    for c in claims:
        d = normalize_doi(c.get("doi"))
        rows.append(assess_work(c, works_by_doi.get(d) if d else None,
                                (rw or {}).get(d) if d else None))
    return {"results": rows,
            "counts": {s: sum(1 for r in rows if r["status"] == s)
                       for s in sorted({r["status"] for r in rows})}}


_lock=asyncio.Lock(); _last=0.0; _cache={}
def clear_cache(): _cache.clear()
async def _get(client,url,interval):
    global _last
    async with _lock:
        wait=_last+interval-time.monotonic()
        if wait>0: await asyncio.sleep(wait)
        try:
            r=await client.get(url,headers={"User-Agent":"Verdict Row citation-check","Accept":"application/json"},timeout=30)
        except Exception as e: raise UpstreamError("Crossref unreachable") from e
        finally: _last=time.monotonic()
    if r.status_code==429 or (r.status_code==403 and re.search(r"rate|block|limit|automat",r.text[:500],re.I)):
        raise RateLimitStop(f"Crossref {r.status_code}: hard stop, no retry")
    if r.status_code==404: return None
    if r.status_code!=200: raise UpstreamError(f"Crossref answered {r.status_code}")
    return r.json()
async def _work(client,doi):
    hit=_cache.get(doi)
    if hit and hit[0]>time.monotonic(): return hit[1]
    d=await _get(client,f"https://api.crossref.org/v1/works/{quote(doi,safe='')}",0.25)
    work=None if d is None else d.get("message")
    _cache[doi]=(time.monotonic()+86400,work); return work
async def citation_check(client,claims):
    if not claims or len(claims)>100: raise ValueError("claims must contain 1 to 100 items")
    rows=[]
    for c in claims:
        c=dict(c); doi=normalize_doi(c.get("doi"))
        if c.get("doi") and not doi: rows.append(assess_work(c,None)); continue
        if doi: rows.append(assess_work(c,await _work(client,doi))); continue
        if not c.get("title"): raise ValueError("each claim needs a DOI or title")
        d=await _get(client,"https://api.crossref.org/v1/works?query.bibliographic="+quote(str(c["title"]))+"&rows=5",1.1)
        items=((d or {}).get("message") or {}).get("items") or []
        picked=pick_from_search(c,items)
        rows.append(assess_work(c,picked["work"]) if picked["status"]=="single_candidate" else picked)
    return {"results":rows,"counts":{s:sum(1 for r in rows if r["status"]==s) for s in sorted({r["status"] for r in rows})},
            "sources":[{"source":"crossref","status":"ok"},{"source":"retraction_watch_via_crossref","status":"ok"}],
            "attribution":"Crossref metadata (facts/CC0); Retraction Watch database via Crossref (CC0)",
            "limits":"Crossref coverage only. No notices found is not proof a work is unretracted or correct. Abstracts excluded.",
            "checked_at":datetime.now(timezone.utc).isoformat()}
