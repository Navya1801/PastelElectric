import copy

import httpx
import pytest

from app import judge as J
from tests.conftest import GOOD_SIGNALS, GOOD_VERDICT

CTX = {"website": "https://acme.example", "website_source": "sheet"}


def test_ungrounded_evidence_is_dropped():
    v = copy.deepcopy(GOOD_VERDICT)
    v["evidence"].append({"signal": "github", "fact": "500 repos", "bears_on": "momentum", "direction": "for"})
    v["evidence"].append({"signal": "linkedin", "fact": "made up", "bears_on": "momentum", "direction": "for"})
    out = J.ground(v, GOOD_SIGNALS, CTX)
    assert {e["signal"] for e in out["evidence"]} == {"website_browser", "wikipedia"}
    assert len(out["evidence"]) == 4
    assert any("dropped" in n for n in out["grounding_notes"])


def test_confidence_capped_by_signal_count():
    out = J.ground(copy.deepcopy(GOOD_VERDICT), GOOD_SIGNALS, CTX)  # 3 working signals
    assert out["confidence"] == 0.9
    two = [s if s["source"] != "hackernews" else {**s, "ok": False} for s in GOOD_SIGNALS]
    assert J.ground(copy.deepcopy(GOOD_VERDICT), two, CTX)["confidence"] == 0.7


def test_criterion_without_evidence_becomes_unknown():
    v = copy.deepcopy(GOOD_VERDICT)
    v["evidence"] = [e for e in v["evidence"] if e["bears_on"] != "within_reach"]
    out = J.ground(v, GOOD_SIGNALS, CTX)
    assert out["criteria"]["within_reach"] == "unknown"
    assert any("lack of evidence" in n for n in out["grounding_notes"])


def test_guessed_website_caps_confidence():
    out = J.ground(copy.deepcopy(GOOD_VERDICT), GOOD_SIGNALS, {"website_source": "guessed"})
    assert out["confidence"] <= 0.6


def test_unknown_criteria_cap_and_force_insufficient():
    v = copy.deepcopy(GOOD_VERDICT)
    v["criteria"] = {"operating_business": "met", "momentum": "unknown", "automation_need": "unknown",
                     "within_reach": "unknown"}
    out = J.ground(v, GOOD_SIGNALS, CTX)
    assert out["fit"] == "insufficient_evidence" and out["confidence"] <= 0.5


def test_no_signals_means_insufficient_evidence():
    dead = [{**s, "ok": False} for s in GOOD_SIGNALS]
    out = J.ground(copy.deepcopy(GOOD_VERDICT), dead, CTX)
    assert out["fit"] == "insufficient_evidence" and out["confidence"] <= 0.15 and out["evidence"] == []


def test_bad_values_are_cleaned():
    v = copy.deepcopy(GOOD_VERDICT)
    v.update(fit="amazing", confidence="87")
    out = J.ground(v, GOOD_SIGNALS, CTX)
    assert out["fit"] == "insufficient_evidence" or out["fit"] in J.FITS
    assert 0 <= out["confidence"] <= 1


def test_falls_back_from_gemini_to_groq_to_rules(settings, monkeypatch):
    settings.gemini_api_key = "x"
    settings.groq_api_key = "y"

    def boom(prompt, s):
        raise RuntimeError("HTTP 429: quota")

    monkeypatch.setattr(J, "ask_gemini", boom)
    monkeypatch.setattr(J, "ask_groq", lambda p, s: copy.deepcopy(GOOD_VERDICT))
    v, who = J.judge("Acme", "", GOOD_SIGNALS, CTX, settings)
    assert who.startswith("groq") and v["fit"] == "strong_fit"

    monkeypatch.setattr(J, "ask_groq", boom)
    v, who = J.judge("Acme", "", GOOD_SIGNALS, CTX, settings)
    assert who == "rules-fallback" and v["confidence"] <= 0.4
    assert any("free quota was used up" in n for n in v["grounding_notes"])


def test_post_retries_on_429(monkeypatch):
    calls = {"n": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["n"] += 1
        req = httpx.Request("POST", url)
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "0"}, request=req)
        return httpx.Response(200, json={"ok": 1}, request=req)

    monkeypatch.setattr(J.httpx, "post", fake_post)
    monkeypatch.setattr(J.time, "sleep", lambda s: None)
    assert J._post("https://x.example", {}, {}) == {"ok": 1}
    assert calls["n"] == 2


def test_gemini_request_shape(settings, monkeypatch):
    seen = {}

    def fake_post(url, headers, body, retries=2):
        seen.update(url=url, headers=headers, body=body)
        import json
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(GOOD_VERDICT)}]}}]}

    monkeypatch.setattr(J, "_post", fake_post)
    settings.gemini_api_key = "k"
    out = J.ask_gemini("{}", settings)
    assert out["fit"] == "strong_fit"
    assert "key=" not in seen["url"]  # key goes in a header, never the URL
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize("fit", J.FITS)
def test_schema_lists_every_fit(fit):
    assert fit in J.SCHEMA["properties"]["fit"]["enum"]


def test_custom_column_values_are_grounded():
    v = copy.deepcopy(GOOD_VERDICT)
    v["column_values"] = [
        {"column": "Founded", "value": "2019", "basis": "signal", "signal": "wikipedia"},
        {"column": "CEO", "value": "Some Person", "basis": "signal", "signal": "github"},   # github failed
        {"column": "Revenue", "value": "$5M", "basis": "unknown"},
        {"column": "Not asked", "value": "x", "basis": "signal", "signal": "wikipedia"},
    ]
    out = J.ground(v, GOOD_SIGNALS, CTX, ["Founded", "CEO", "Revenue"])
    cv = out["column_values"]
    assert set(cv) == {"Founded", "CEO", "Revenue"}
    assert cv["Founded"] == {"value": "2019", "basis": "signal", "signal": "wikipedia"}
    assert cv["CEO"]["basis"] == "general_knowledge"       # its signal did not work
    assert cv["Revenue"]["value"] == "Unknown"


def test_image_extraction_needs_a_key(settings):
    with pytest.raises(RuntimeError):
        J.extract_rows_from_image(b"x", "image/png", ["Company"], settings)
