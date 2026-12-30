import httpx

from app import judge
from app.config import Settings


class FakeResp:
    def __init__(self, status, payload=None, text=""):
        self.status_code, self._p, self.text, self.headers = status, payload or {}, text, {}

    def json(self):
        return self._p

    def raise_for_status(self):
        if self.status_code >= 400:
            req = httpx.Request("POST", "https://example.invalid")
            raise httpx.HTTPStatusError("err", request=req, response=httpx.Response(self.status_code, text=self.text))


OK = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}


def test_falls_back_when_model_is_missing(monkeypatch):
    judge._working_model = None
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return FakeResp(404, text="not found") if "retired-model" in url else FakeResp(200, OK)

    monkeypatch.setattr(judge.httpx, "post", fake_post)
    s = Settings(gemini_api_key="k", gemini_model="retired-model")
    assert judge.gemini_generate({}, s) == OK
    assert "retired-model" in calls[0] and judge._working_model == judge.GEMINI_FALLBACKS[0]


def test_discovers_models_when_all_names_are_gone(monkeypatch):
    judge._working_model = None

    def fake_post(url, headers=None, json=None, timeout=None):
        return FakeResp(200, OK) if "gemini-9-flash" in url else FakeResp(404, text="not found")

    def fake_get(url, params=None, headers=None, timeout=None):
        return FakeResp(200, {"models": [
            {"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/embedding-1", "supportedGenerationMethods": ["embedContent"]}]})

    monkeypatch.setattr(judge.httpx, "post", fake_post)
    monkeypatch.setattr(judge.httpx, "get", fake_get)
    s = Settings(gemini_api_key="k", gemini_model="old")
    assert judge.gemini_generate({}, s) == OK and judge._working_model == "gemini-9-flash"


def test_friendly_errors():
    assert judge.friendly_error("Client error '404 Not Found' for url https://x") == "the AI model could not be reached"
    assert "quota" in judge.friendly_error("HTTP 429: RESOURCE_EXHAUSTED")


def test_restart_clears_interrupted_run(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db import Base, Company, Run, clear_interrupted, start_run
    eng = create_engine(f"sqlite:///{tmp_path}/t.db")
    Base.metadata.create_all(eng)
    S = sessionmaker(eng)
    with S() as s:
        s.add(Run(trigger="api", status="running"))
        s.add(Company(name="Acme", key="acme", status="processing"))
        s.commit()
        assert start_run(s, "api") is None
        assert clear_interrupted(s) == 1
        assert s.query(Company).one().status == "error"
        assert start_run(s, "api") is not None
