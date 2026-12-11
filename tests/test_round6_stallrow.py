"""Round 6 StallRow: tube funnel next_calls, discovery cache,
handler-errors phrase, OpenAPI schemas, source-tag attribution."""
from fastapi.testclient import TestClient

import app.main as main
from app.config import PRICE_UNITS
from app.discovery import ROUTES, route_extension
from app.services import deliveryledger as dl
from app.services.response_upgrades import attach_upgrades, next_calls


def test_phrase_all_57_under_cap():
    assert len(ROUTES) == 57
    for r in ROUTES.values():
        assert r["description"].endswith("Handler errors unsettled.")
        assert len(r["description"]) < 500


def test_tube_tags_five_specific_first():
    for p in ("/v1/tube-search", "/v1/video-details",
              "/v1/video-transcript", "/v1/tube-search/batch"):
        assert len(ROUTES[p]["tags"]) == 5
    assert ROUTES["/v1/tube-search"]["tags"][0] == "youtube-search"


def test_tube_funnel_every_delivery():
    r = {"results": [{"video_id": "a"}, {"video_id": "b"}]}
    calls = next_calls(r, "/v1/tube-search")
    assert [c["path"] for c in calls] == [
        "/v1/video-details", "/v1/video-transcript",
        "/v1/tube-search/batch", "/v1/toolkit/pack"]
    assert calls[0]["shortlist_video_ids"] == ["a", "b"]
    assert calls[0]["body_example"] == {"video": "a"}
    assert calls[0]["price_usd"] == 0.005
    assert next_calls({"results": []}, "/v1/tube-search") == []
    assert next_calls({"video_id": "a", "captions_available": True},
                      "/v1/video-details")[0]["path"] == "/v1/video-transcript"
    assert next_calls({"video_id": "a", "captions_available": False},
                      "/v1/video-details") == []
    out = attach_upgrades(dict(r), "/v1/tube-search", {"query": "x"})
    assert out["next_calls"]


def test_recheck_next_calls():
    calls = next_calls({}, "/v1/recheck")
    assert [c["path"] for c in calls] == ["/v1/recheck/pack",
                                          "/v1/recheck/webhooks"]
    assert "CHANGED-only" in calls[1]["why"]


def test_source_tag_allowlist():
    assert dl.source_tag("agentcash") == "agentcash"
    assert dl.source_tag("a@b.com") == "direct"
    assert dl.source_tag(None) == "direct"
    assert dl.source_tag("0xabc") == "direct"


def test_discovery_cache_etag_304_and_openapi_schemas():
    with TestClient(main.app) as c:
        for url in ("/.well-known/x402", "/openapi.json"):
            r = c.get(url)
            assert r.status_code == 200, url
            assert r.headers["cache-control"] == "public, max-age=300"
            assert r.headers["server-timing"]
            etag = r.headers["etag"]
            r2 = c.get(url, headers={"If-None-Match": etag})
            assert r2.status_code == 304 and not r2.content
            assert c.get(url).content == r.content
        doc = c.get("/openapi.json").json()
        disc = c.get("/.well-known/x402").json()
    assert sum("Handler errors unsettled." in x.get("description", "")
               for x in disc["resources"]) == 57
    for path in PRICE_UNITS:
        op = doc["paths"][path]["post"]
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema and schema == ROUTES[path]["output_schema"], path
        assert schema == route_extension(path)["info"]["output"]["schema"]
        assert "requestBody" in op, path
        assert op["requestBody"]["content"]["application/json"]["schema"], path
    for path in ("/v1/toolkit/pack", "/v1/fleet-pass", "/v1/entitlement-pass",
                 "/v1/entitlement-pack", "/v1/fleet-pass-20"):
        rb = doc["paths"][path]["post"]["requestBody"]
        assert rb["required"] is False
        assert rb["content"]["application/json"]["schema"]["type"] == "object"
