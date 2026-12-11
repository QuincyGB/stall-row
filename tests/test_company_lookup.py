"""Company Lookup (2026-12-11): mocked upstreams only — no live
SEC/GLEIF/Wikidata/OpenAlex call in tests. Match, no-match,
ambiguous, and all-sources-failure (502-class, unsettled)."""

import asyncio

import pytest

from app.rpc import UpstreamError
from app.services import company_lookup as svc


class Resp:
    def __init__(self, data, status=200):
        self._data, self.status_code = data, status

    def json(self):
        return self._data


class FakeClient:
    """Routes by host; records headers so the SEC declared
    User-Agent is pinned."""

    def __init__(self, *, sec=None, gleif=None, wiki=None, alex=None,
                 fail=()):
        self.sec = sec if sec is not None else {}
        self.gleif = gleif if gleif is not None else {"data": []}
        self.wiki = wiki if wiki is not None else {"search": []}
        self.alex = alex if alex is not None else {"results": []}
        self.fail = fail
        self.seen = []

    async def get(self, url, params=None, headers=None):
        self.seen.append((url, headers or {}))
        for host in self.fail:
            if host in url:
                return Resp({}, 503)
        if "data.sec.gov" in url:
            return Resp({"sic": "3571", "sicDescription": "Electronic Computers",
                         "exchanges": ["Nasdaq"]})
        if "sec.gov" in url:
            return Resp(self.sec)
        if "gleif" in url:
            return Resp(self.gleif)
        if "wikidata" in url:
            return Resp(self.wiki)
        return Resp(self.alex)


def gleif_rec(lei, name, country="US"):
    return {"id": lei, "attributes": {
        "lei": lei,
        "entity": {"legalName": {"name": name}, "jurisdiction": "US-CA",
                   "legalAddress": {"country": country, "city": "Cupertino"},
                   "legalForm": {"id": "XTIQ"}, "status": "ACTIVE"},
        "registration": {"status": "ISSUED"}}}


def run(client, query, country=None):
    svc.clear_cache()
    return asyncio.run(svc.company_lookup(client, query, country))


def test_match_merges_sources_with_confidence_and_attribution():
    client = FakeClient(
        sec={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}},
        gleif={"data": [gleif_rec("HWUPKR0MPOU8FGXBT394", "Apple Inc.")]},
        wiki={"search": [{"id": "Q312", "label": "Apple Inc.",
                          "description": "technology company",
                          "concepturi": "http://www.wikidata.org/entity/Q312"}]},
    )
    out = run(client, "Apple Inc.")
    assert out["status"] == "matched"
    assert out["company"]["lei"] == "HWUPKR0MPOU8FGXBT394"
    assert out["company"]["cik"] == 320193
    assert out["company"]["ticker"] == "AAPL"
    assert out["company"]["sic_description"] == "Electronic Computers"
    assert out["company"]["wikidata_id"] == "Q312"
    assert 0.9 < out["confidence"] <= 0.99
    assert "GLEIF" in out["attribution"] and "CC0" in out["attribution"]
    assert {s["source"] for s in out["sources"]} == {
        "sec_edgar", "gleif", "wikidata", "openalex"}
    sec_headers = [h for u, h in client.seen if "sec.gov" in u]
    assert sec_headers and all(
        h["User-Agent"] == "Verdict Row Patrol patrol@verdictrow.com"
        for h in sec_headers)
    assert "email" not in str(out["company"]).lower()


def test_no_match_is_plain():
    out = run(FakeClient(), "Zqxjkv Nonexistent Holdings")
    assert out["status"] == "no_match"
    assert out["company"] is None and out["confidence"] == 0.0


def test_ambiguous_same_name_different_lei_never_picks():
    client = FakeClient(gleif={"data": [
        gleif_rec("A" * 20, "Acme Inc.", "US"),
        gleif_rec("B" * 20, "Acme Inc.", "CA"),
    ]})
    out = run(client, "Acme Inc.")
    assert out["status"] == "ambiguous"
    assert out["company"] is None
    assert len(out["candidates"]) == 2
    # Country refinement resolves it honestly.
    out = run(client, "Acme Inc.", "CA")
    assert out["status"] == "matched"
    assert out["company"]["lei"] == "B" * 20


def test_all_upstreams_failing_raises_unsettled_502_class():
    client = FakeClient(fail=("sec.gov", "gleif", "wikidata", "openalex"))
    with pytest.raises(UpstreamError):
        run(client, "Apple Inc.")


def test_partial_failure_is_named_not_fatal():
    client = FakeClient(
        gleif={"data": [gleif_rec("HWUPKR0MPOU8FGXBT394", "Apple Inc.")]},
        fail=("sec.gov",))
    out = run(client, "Apple Inc.")
    assert out["status"] == "matched"
    sec = [s for s in out["sources"] if s["source"] == "sec_edgar"][0]
    assert sec["status"] == "error"


def test_ticker_anchors_on_sec():
    client = FakeClient(
        sec={"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}})
    out = run(client, "AAPL")
    assert out["status"] == "matched"
    assert out["company"]["cik"] == 320193
