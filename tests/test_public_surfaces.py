"""Public surfaces: crawler files, paycheck, discovery ETag."""
from fastapi.testclient import TestClient

from app.main import app, settings

client = TestClient(app)
ORIGIN = {"Origin": "https://browser-agent.invalid"}


def test_crawler_and_paycheck():
    assert client.get("/robots.txt").status_code == 200
    assert "sitemap" in client.get("/robots.txt").text.lower()
    assert client.get("/sitemap.xml").status_code == 200
    sec = client.get("/.well-known/security.txt")
    assert sec.status_code == 200 and "Expires:" in sec.text
    pay = client.get("/.well-known/paycheck.json").json()
    assert pay["payTo"][0] == settings.pay_to
    assert all(isinstance(w, str) for w in pay["payTo"])
    if getattr(settings, "solana_pay_to", None):
        assert settings.solana_pay_to in pay["payTo"]


def test_discovery_etag_and_json_alias():
    r = client.get("/.well-known/x402", headers=ORIGIN)
    assert r.status_code == 200 and r.headers.get("etag")
    again = client.get("/.well-known/x402",
                       headers={"If-None-Match": r.headers["etag"]})
    assert again.status_code == 304
    alias = client.get("/.well-known/x402.json")
    assert alias.status_code == 200
    assert alias.json() == r.json()
