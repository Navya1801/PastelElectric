import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

from app.sheets import parse_rows
from app.signals import base, github, hackernews, website, wikipedia

SITE = Path(__file__).parent / "fixtures" / "site"
BROWSER = os.getenv("BROWSER_EXECUTABLE", "")


def _browser_available() -> bool:
    if BROWSER and Path(BROWSER).exists():
        return True
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            return Path(p.chromium.executable_path).exists()
    except Exception:
        return False


@pytest.fixture(scope="module")
def local_site():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    handler.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.mark.skipif(not _browser_available(), reason="no Chromium available")
def test_browser_reads_javascript_rendered_site(local_site, monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    r = website.fetch("Acme", local_site + "/index.html", BROWSER, 30)
    assert r["ok"], r["error"]
    d = r["data"]
    assert "Same-day shipping for D2C brands" in d["headings"]
    assert d["has_pages"].get("careers") and d["has_pages"].get("pricing")
    assert d["copyright_year"] == 2026
    assert d["careers"]["job_like_links"] == 5


@pytest.mark.skipif(not _browser_available(), reason="no Chromium available")
def test_website_typed_without_scheme_falls_back_to_http(local_site):
    r = website.fetch("Acme", local_site.replace("http://", "") + "/index.html", BROWSER, 30)
    assert r["ok"], r["error"]
    assert r["data"]["url"].startswith("http://")


@pytest.mark.skipif(not _browser_available(), reason="no Chromium available")
def test_browser_stops_at_bot_check(local_site):
    r = website.fetch("Acme", local_site + "/blocked.html", BROWSER, 30)
    assert not r["ok"] and "not bypassed" in r["error"]


def test_no_website_is_a_clean_failure():
    r = website.fetch("Nobody", None)
    assert r["ok"] is False and r["error"]


def test_api_sources_fail_softly(monkeypatch):
    def down(*a, **k):
        raise RuntimeError("request failed: 429 rate limited")
    for mod in (wikipedia, github, hackernews):
        monkeypatch.setattr(mod, "http_get_json", down)
    for r in (wikipedia.fetch("Acme"), github.fetch("Acme", None), hackernews.fetch("Acme")):
        assert r["ok"] is False and "Rate limit" in r["error"] and "http" not in r["error"]


def test_github_needs_a_real_match(monkeypatch):
    def fake(url, params=None, headers=None, **k):
        if "search/users" in url:
            return {"items": [{"login": "acme-fan-club"}]}
        if url.endswith("/orgs/acme-fan-club"):
            return {"login": "acme-fan-club", "blog": "https://fans.example"}
        return []
    monkeypatch.setattr(github, "http_get_json", fake)
    r = github.fetch("Acme", "https://acme.example")
    assert r["ok"] is False


def test_hackernews_counts_title_mentions(monkeypatch):
    monkeypatch.setattr(hackernews, "http_get_json", lambda *a, **k: {
        "nbHits": 3, "hits": [{"title": "Acme raises Series A", "points": 50, "created_at": "2026-05-01"},
                              {"title": "Unrelated", "points": 1, "created_at": "2026-05-02"}]})
    r = hackernews.fetch("Acme")
    assert r["ok"] and r["data"]["title_mentions_in_top_8"] == 1


def test_helpers():
    assert base.domain_of("https://www.Acme.com/x") == "acme.com"
    assert base.normalise_url("acme.com") == "https://acme.com"
    assert website.guess_website("Acme Logistics") == "https://acmelogistics.com"


def test_parse_rows_skips_blank_and_reads_by_header():
    rows = parse_rows([["Company", "Website", "Notes", "Fit"], ["Acme", "acme.com", "", ""], ["", "", "", ""],
                       ["Beta", "", "met at expo", "Strong fit"]])
    assert [(r.row_number, r.company, r.fit) for r in rows] == [(2, "Acme", ""), (4, "Beta", "Strong fit")]
