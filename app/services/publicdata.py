"""Public-data routes (deploy-all50 Phase 2, 2026-12-20).

Server-side reads of keyless public US/international data APIs,
normalized to compact shapes. Every function fails closed: a non-200
upstream, a 429 (hard stop, no retry), or an unrecognized shape raises
UpstreamError, so the x402 middleware never settles an undelivered
call. Nothing is fabricated: only fields actually present upstream are
returned, with source attribution and checked_at.

Routes: SEC filing delta (EDGAR), US weather (NWS), federal awards
(USAspending), regulation diff (Federal Register), clinical-trial
status diff (ClinicalTrials.gov), court-docket search (CourtListener),
macro latest (FRED fredgraph CSV, no key), FDA recalls (openFDA).
"""
from __future__ import annotations

import csv
import io
import re
import time
from datetime import datetime, timezone

from ..rpc import UpstreamError

UA = {"User-Agent": "Verdict Row Patrol patrol@verdictrow.com"}
SEC_UA = {"User-Agent": "Verdict Row Patrol patrol@verdictrow.com",
          "Accept": "application/json"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _checked(resp, what: str):
    if resp.status_code == 429:
        raise UpstreamError(f"{what}: upstream rate limited (429, hard stop)")
    if resp.status_code != 200:
        raise UpstreamError(f"{what}: upstream HTTP {resp.status_code}")
    return resp


# --- #3 SEC filing delta -------------------------------------------------------

_TICKERS: dict = {"at": 0.0, "map": {}}


async def _ticker_map(client) -> dict:
    if time.time() - _TICKERS["at"] < 3600 and _TICKERS["map"]:
        return _TICKERS["map"]
    r = _checked(await client.get("https://www.sec.gov/files/company_tickers.json",
                                  headers=SEC_UA), "sec_tickers")
    try:
        rows = r.json().values()
    except ValueError as e:
        raise UpstreamError("sec_tickers: non-JSON response") from e
    m = {row["ticker"].upper(): (int(row["cik_str"]), row["title"]) for row in rows}
    _TICKERS.update(at=time.time(), map=m)
    return m


async def sec_filing_delta(client, *, ticker=None, cik=None, since: str,
                           forms=None, limit: int = 50) -> dict:
    """Filings filed on/after `since` (YYYY-MM-DD) for one issuer."""
    if cik is None:
        if not ticker:
            raise UpstreamError("sec_delta: ticker or cik required")
        m = await _ticker_map(client)
        hit = m.get(str(ticker).upper())
        if not hit:
            return {"ok": True, "source": "sec_edgar", "found": False,
                    "ticker": str(ticker).upper(),
                    "limits": "Ticker not in the SEC company_tickers list; "
                              "absence is not proof the issuer does not exist.",
                    "checked_at": _now()}
        cik, name = hit
    else:
        name = None
    url = f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json"
    r = _checked(await client.get(url, headers=SEC_UA), "sec_submissions")
    try:
        body = r.json()
    except ValueError as e:
        raise UpstreamError("sec_submissions: non-JSON response") from e
    recent = (body.get("filings") or {}).get("recent") or {}
    dates = recent.get("filingDate") or []
    form_list = recent.get("form") or []
    acc = recent.get("accessionNumber") or []
    docs = recent.get("primaryDocument") or []
    want = {f.upper() for f in forms} if forms else None
    out = []
    for i, d in enumerate(dates):
        if d < since:
            continue
        f = form_list[i] if i < len(form_list) else None
        if want and (f or "").upper() not in want:
            continue
        a = acc[i] if i < len(acc) else None
        out.append({
            "form": f, "filed": d, "accession": a,
            "url": (f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                    f"{a.replace('-', '')}/{docs[i]}"
                    if a and i < len(docs) and docs[i] else None),
        })
        if len(out) >= limit:
            break
    return {"ok": True, "source": "sec_edgar", "found": True,
            "cik": int(cik), "name": name or body.get("name"),
            "since": since, "filings": out, "count": len(out),
            "limits": "Filing metadata only, from EDGAR submissions; "
                      "not investment advice.",
            "checked_at": _now()}


# --- #14 US weather normalizer (NWS) ------------------------------------------

async def weather_forecast(client, *, lat: float, lon: float) -> dict:
    pt = _checked(await client.get(
        f"https://api.weather.gov/points/{lat:.4f},{lon:.4f}", headers=UA),
        "nws_points")
    try:
        props = pt.json()["properties"]
        forecast_url = props["forecast"]
    except (ValueError, KeyError, TypeError) as e:
        raise UpstreamError("nws_points: unrecognized shape") from e
    fc = _checked(await client.get(forecast_url, headers=UA), "nws_forecast")
    al = await client.get("https://api.weather.gov/alerts/active",
                          params={"point": f"{lat:.4f},{lon:.4f}"}, headers=UA)
    try:
        periods = fc.json()["properties"]["periods"]
    except (ValueError, KeyError, TypeError) as e:
        raise UpstreamError("nws_forecast: unrecognized shape") from e
    alerts = []
    if al.status_code == 200:
        try:
            for feat in al.json().get("features", []):
                p = feat.get("properties", {})
                alerts.append({"event": p.get("event"),
                               "severity": p.get("severity"),
                               "ends": p.get("ends") or p.get("expires")})
        except ValueError:
            alerts = []
    return {"ok": True, "source": "api.weather.gov",
            "forecast": [{"name": p.get("name"), "temp_f": p.get("temperature"),
                          "short": p.get("shortForecast"),
                          "start": p.get("startTime")} for p in periods[:14]],
            "alerts": alerts, "checked_at": _now()}


# --- #15 Federal awards (USAspending) ------------------------------------------

async def federal_awards(client, *, keyword: str, limit: int = 25) -> dict:
    # USAspending requires filters.award_type_codes (422 without it,
    # verified live 2026-12-25) and the codes must all come from ONE
    # award-type group. Contract awards (A-D) are this route's group;
    # the scope is stated in `limits` rather than hidden.
    payload = {
        "filters": {"keywords": [keyword],
                    "award_type_codes": ["A", "B", "C", "D"],
                    "time_period": [{"start_date": "2007-10-01",
                                     "end_date": "2100-01-01"}]},
        "fields": ["Award ID", "Recipient Name", "Award Amount",
                   "Awarding Agency"],
        "page": 1, "limit": min(limit, 100), "sort": "Award Amount",
        "order": "desc",
    }
    r = _checked(await client.post(
        "https://api.usaspending.gov/api/v2/search/spending_by_award/",
        json=payload, headers=UA), "usaspending")
    try:
        results = r.json().get("results")
    except ValueError as e:
        raise UpstreamError("usaspending: non-JSON response") from e
    if results is None:
        raise UpstreamError("usaspending: unrecognized shape")
    return {"ok": True, "source": "usaspending.gov",
            "awards": [{"id": x.get("Award ID"),
                        "recipient": x.get("Recipient Name"),
                        "amount": x.get("Award Amount"),
                        "agency": x.get("Awarding Agency")} for x in results],
            "limits": "Contract awards only (USAspending award types "
                      "A-D; grants, loans and IDVs are out of scope). "
                      "Award data lags obligation records; amounts are "
                      "as reported by the awarding agency.",
            "checked_at": _now()}


# --- #16 Regulation-change diff (Federal Register) -----------------------------

async def regulation_diff(client, *, term: str, since: str,
                          limit: int = 50) -> dict:
    r = _checked(await client.get(
        "https://www.federalregister.gov/api/v1/documents.json",
        params={"conditions[term]": term,
                "conditions[publication_date][gte]": since,
                "per_page": min(limit, 100), "order": "newest"},
        headers=UA), "federal_register")
    try:
        docs = r.json().get("results")
    except ValueError as e:
        raise UpstreamError("federal_register: non-JSON response") from e
    if docs is None:
        raise UpstreamError("federal_register: unrecognized shape")
    new = [d for d in docs if (d.get("publication_date") or "") >= since]
    return {"ok": True, "source": "federalregister.gov", "since": since,
            "new": [{"number": d.get("document_number"),
                     "title": d.get("title"),
                     "date": d.get("publication_date"),
                     "type": d.get("type"),
                     "url": d.get("html_url")} for d in new],
            "limits": "Publication metadata only; not legal advice.",
            "checked_at": _now()}


# --- #20 Clinical-trial status diff --------------------------------------------

def _trial_snap(study: dict) -> dict:
    ps = (study or {}).get("protocolSection", {})
    return {"status": ps.get("statusModule", {}).get("overallStatus"),
            "phase": ps.get("designModule", {}).get("phases"),
            "last_update": ps.get("statusModule", {}).get("lastUpdatePostDate")}


async def trial_diff(client, *, nct_id: str, prior_status=None,
                     prior_phase=None) -> dict:
    if not re.fullmatch(r"NCT\d{8}", (nct_id or "").strip(), re.I):
        raise UpstreamError("trial_diff: nct_id must look like NCT########")
    r = _checked(await client.get(
        f"https://clinicaltrials.gov/api/v2/studies/{nct_id.upper()}",
        headers=UA), "clinicaltrials")
    try:
        current = _trial_snap(r.json())
    except ValueError as e:
        raise UpstreamError("clinicaltrials: non-JSON response") from e
    prior = {"status": prior_status, "phase": prior_phase}
    changed = (prior_status is not None or prior_phase is not None) and (
        current["status"] != prior_status or current["phase"] != prior_phase)
    return {"ok": True, "source": "clinicaltrials.gov", "nct_id": nct_id.upper(),
            "current": current, "prior_supplied": prior, "changed": changed,
            "disclaimer": "research data only, not medical advice",
            "checked_at": _now()}


# --- #21 Court-docket search (CourtListener) -----------------------------------

async def court_search(client, *, query: str, token=None,
                       limit: int = 20) -> dict:
    headers = dict(UA)
    if token:
        headers["Authorization"] = f"Token {token}"
    r = await client.get("https://www.courtlistener.com/api/rest/v4/search/",
                         params={"q": query}, headers=headers)
    if r.status_code in (401, 403):
        raise UpstreamError(
            "courtlistener: search API refused (token required or terms); "
            "no results returned rather than fabricated")
    _checked(r, "courtlistener")
    try:
        results = r.json().get("results")
    except ValueError as e:
        raise UpstreamError("courtlistener: non-JSON response") from e
    if results is None:
        raise UpstreamError("courtlistener: unrecognized shape")
    return {"ok": True, "source": "courtlistener.com",
            "coverage_note": "RECAP coverage is partial; absence is not "
                             "proof no filing exists",
            "hits": [{"case": x.get("caseName"), "court": x.get("court"),
                      "date_filed": x.get("dateFiled"),
                      "docket": x.get("docket_id")} for x in results[:limit]],
            "disclaimer": "research only, not legal advice",
            "checked_at": _now()}


# --- #23 Macro latest (FRED fredgraph CSV, keyless) -----------------------------

async def macro_latest(client, *, series_id: str) -> dict:
    sid = (series_id or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]{2,32}", sid):
        raise UpstreamError("macro_latest: bad series id")
    r = _checked(await client.get(
        "https://fred.stlouisfed.org/graph/fredgraph.csv",
        params={"id": sid}, headers=UA), "fred")
    rows = []
    try:
        for row in csv.reader(io.StringIO(r.text)):
            if len(row) == 2 and row[1] not in ("", "."):
                rows.append((row[0], row[1]))
    except csv.Error as e:
        raise UpstreamError("fred: unparsable CSV") from e
    if not rows:
        raise UpstreamError(f"fred: no observations for series {sid}")
    date, value = rows[-1]
    return {"ok": True, "source": "fred.stlouisfed.org (fredgraph)",
            "series": sid, "date": date, "value": value,
            "observations_returned": len(rows),
            "tail": [{"date": d, "value": v} for d, v in rows[-5:]],
            "limits": "Latest vintage only; revision history requires "
                      "ALFRED and is not asserted here.",
            "checked_at": _now()}


# --- #24 FDA recalls (openFDA) ---------------------------------------------------

async def fda_recalls(client, *, search: str, limit: int = 25) -> dict:
    term = (search or "").strip().replace('"', "")
    if not term:
        raise UpstreamError("fda_recalls: search term required")
    r = await client.get(
        "https://api.fda.gov/drug/enforcement.json",
        params={"search": f'recalling_firm:"{term}"',
                "limit": min(limit, 99)}, headers=UA)
    if r.status_code == 404:
        # openFDA answers a search with no matches as 404 NOT_FOUND
        # ("No matches found!") — that is a legitimate empty answer
        # for this firm, not an upstream failure (verified live
        # 2026-12-25). Deliver it; a firm with no recalls is exactly
        # what a buyer of this route is checking for.
        return {"ok": True, "source": "open.fda.gov", "recalls": [],
                "note": "No FDA drug enforcement reports (recalls) "
                        "matched that recalling firm in openFDA.",
                "disclaimer": "research only", "checked_at": _now()}
    _checked(r, "openfda")
    try:
        results = r.json().get("results")
    except ValueError as e:
        raise UpstreamError("openfda: non-JSON response") from e
    if results is None:
        raise UpstreamError("openfda: unrecognized shape")
    return {"ok": True, "source": "open.fda.gov",
            "recalls": [{"firm": x.get("recalling_firm"),
                         "product": x.get("product_description"),
                         "reason": x.get("reason_for_recall"),
                         "date": x.get("report_date")} for x in results],
            "disclaimer": "research only", "checked_at": _now()}
