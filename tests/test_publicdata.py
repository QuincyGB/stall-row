import asyncio, base64, io, pytest
from app.services import publicdata as pd
from app.services import checks2
from app.rpc import UpstreamError


class R:
    def __init__(s, c, d, text=None):
        s.status_code = c; s._d = d; s.text = text if text is not None else str(d)
    def json(s): return s._d


class C:
    """Fake httpx client keyed by URL substring."""
    def __init__(s, routes, code=200):
        s.routes = routes; s.code = code
    async def get(s, u, **k):
        for key, val in s.routes.items():
            if key in u:
                return val if isinstance(val, R) else R(s.code, val)
        return R(404, {})
    async def post(s, u, **k):
        for key, val in s.routes.items():
            if key in u:
                return val if isinstance(val, R) else R(s.code, val)
        return R(404, {})


def test_sec_delta_filters_by_date():
    subs = {"name": "Apple Inc.", "filings": {"recent": {
        "filingDate": ["2026-12-05", "2026-10-01"],
        "form": ["8-K", "10-Q"],
        "accessionNumber": ["0000320193-26-000001", "0000320193-26-000002"],
        "primaryDocument": ["a.htm", "b.htm"]}}}
    c = C({"company_tickers": {"0": {"ticker": "AAPL", "cik_str": 320193, "title": "Apple Inc."}},
           "data.sec.gov": subs})
    pd._TICKERS.update(at=0.0, map={})
    o = asyncio.run(pd.sec_filing_delta(c, ticker="AAPL", since="2026-12-01"))
    assert o["count"] == 1 and o["filings"][0]["form"] == "8-K"


def test_sec_unknown_ticker_found_false():
    c = C({"company_tickers": {"0": {"ticker": "AAPL", "cik_str": 320193, "title": "Apple Inc."}}})
    pd._TICKERS.update(at=0.0, map={})
    o = asyncio.run(pd.sec_filing_delta(c, ticker="ZZZZ", since="2026-12-01"))
    assert o["found"] is False


def test_weather_shape():
    c = C({"points": {"properties": {"forecast": "https://api.weather.gov/x/forecast"}},
           "forecast": {"properties": {"periods": [{"name": "Tonight", "temperature": 41, "shortForecast": "Clear", "startTime": "t"}]}},
           "alerts": {"features": []}})
    o = asyncio.run(pd.weather_forecast(c, lat=40.7, lon=-74.0))
    assert o["forecast"][0]["temp_f"] == 41 and o["alerts"] == []


def test_federal_awards_shape():
    c = C({"usaspending": {"results": [{"Award ID": "X1", "Recipient Name": "Co", "Award Amount": 5, "Awarding Agency": "NASA"}]}})
    o = asyncio.run(pd.federal_awards(c, keyword="Co"))
    assert o["awards"][0]["amount"] == 5


def test_regulation_diff_filters():
    c = C({"federalregister": {"results": [
        {"document_number": "1", "title": "New", "publication_date": "2026-12-10", "html_url": "u"},
        {"document_number": "2", "title": "Old", "publication_date": "2026-11-01", "html_url": "u"}]}})
    o = asyncio.run(pd.regulation_diff(c, term="ai", since="2026-12-01"))
    assert [d["number"] for d in o["new"]] == ["1"]


def test_trial_diff_changed():
    study = {"protocolSection": {"statusModule": {"overallStatus": "COMPLETED", "lastUpdatePostDate": "2026-12-01"},
                                 "designModule": {"phases": ["PHASE2"]}}}
    c = C({"clinicaltrials": study})
    o = asyncio.run(pd.trial_diff(c, nct_id="NCT01234567", prior_status="RECRUITING", prior_phase=["PHASE2"]))
    assert o["changed"] is True and o["current"]["status"] == "COMPLETED"


def test_trial_bad_id():
    with pytest.raises(UpstreamError):
        asyncio.run(pd.trial_diff(C({}), nct_id="bogus"))


def test_court_403_fail_closed():
    c = C({"courtlistener": R(403, {})})
    with pytest.raises(UpstreamError):
        asyncio.run(pd.court_search(c, query="x"))


def test_macro_latest_csv():
    csv_text = "observation_date,SP500\n2026-12-18,6800.1\n2026-12-19,6810.5\n"
    c = C({"fredgraph": R(200, {}, text=csv_text)})
    o = asyncio.run(pd.macro_latest(c, series_id="SP500"))
    assert o["value"] == "6810.5" and o["date"] == "2026-12-19"


def test_fda_shape():
    c = C({"api.fda.gov": {"results": [{"recalling_firm": "F", "product_description": "P", "reason_for_recall": "R", "report_date": "20261201"}]}})
    o = asyncio.run(pd.fda_recalls(c, search="F"))
    assert o["recalls"][0]["firm"] == "F"


def test_fda_no_match_404_is_an_empty_answer():
    # openFDA's no-match response is 404 NOT_FOUND; the route must
    # deliver an empty recall list, not fail the paid call (fix4,
    # 2026-12-25 — this 404 is what made the route unseedable).
    c = C({"api.fda.gov": R(404, {"error": {"code": "NOT_FOUND",
                                            "message": "No matches found!"}})})
    o = asyncio.run(pd.fda_recalls(c, search="No Such Firm"))
    assert o["ok"] is True and o["recalls"] == [] and "note" in o


def test_federal_awards_sends_required_award_type_codes():
    # USAspending 422s without filters.award_type_codes (fix4,
    # 2026-12-25); capture the payload the route actually sends.
    captured = {}

    class Cap(C):
        async def post(s, u, **k):
            captured.update(k.get("json") or {})
            return await super().post(u, **k)

    c = Cap({"usaspending": {"results": []}})
    asyncio.run(pd.federal_awards(c, keyword="Co"))
    codes = captured["filters"]["award_type_codes"]
    assert codes == ["A", "B", "C", "D"]


def test_upstream_429_hard_stop():
    c = C({"api.fda.gov": R(429, {})})
    with pytest.raises(UpstreamError):
        asyncio.run(pd.fda_recalls(c, search="F"))


def test_pdf_roundtrip():
    from pypdf import PdfWriter
    w = PdfWriter()
    page = w.add_blank_page(width=200, height=200)
    buf = io.BytesIO(); w.write(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    o = checks2.pdf_to_markdown(b64)
    assert o["pages"] == 1 and o["ocr_used"] is False and o["text_found"] is False


def test_pdf_rejects_non_pdf():
    with pytest.raises(UpstreamError):
        checks2.pdf_to_markdown(base64.b64encode(b"not a pdf").decode())


class DohC:
    def __init__(s, answers): s.answers = answers
    async def get(s, u, **k):
        name = k["params"]["name"]; t = k["params"]["type"]
        data = s.answers.get((name, t), [])
        return R(200, {"Answer": [{"data": d} for d in data]})


def test_deliverability():
    c = DohC({("example.com", "MX"): ["10 mail.example.com."],
              ("example.com", "TXT"): ['"v=spf1 -all"'],
              ("_dmarc.example.com", "TXT"): ['"v=DMARC1; p=reject"']})
    o = asyncio.run(checks2.deliverability_verdict(c, domain="example.com"))
    assert o["verdict"] == "pass" and o["checks"]["dmarc_present"] is True


def test_tls_refuses_bad_host():
    with pytest.raises(UpstreamError):
        asyncio.run(checks2.tls_check("not a host"))


def test_agent_lookup_normalizes():
    import hashlib
    # fake Rpc: emulate eth_call returning an ABI-encoded string
    uri = "https://example.com/agent.json"
    raw = uri.encode()
    enc = (32).to_bytes(32, "big") + len(raw).to_bytes(32, "big") + raw + b"\x00" * ((32 - len(raw) % 32) % 32)
    class FakeRpc:
        async def eth_call(s, to, data):
            return "0x" + enc.hex()
    o = asyncio.run(checks2.agent_lookup(FakeRpc(), agent_id=97809))
    assert o["agent_uri"] == uri and o["agent_id"] == 97809
