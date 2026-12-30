import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("SCHEDULER_ENABLED", "false")

from app.config import Settings  # noqa: E402
from app.sheets import CsvSheet  # noqa: E402


@pytest.fixture
def settings(tmp_path):
    s = Settings()
    s.database_url = f"sqlite:///{tmp_path}/test.db"
    s.sheet_id = ""
    s.gemini_api_key = ""
    s.groq_api_key = ""
    return s


@pytest.fixture
def sheet(tmp_path):
    return CsvSheet(str(tmp_path / "sheet.csv"))


GOOD_SIGNALS = [
    {"source": "wikipedia", "ok": True, "data": {"description": "Indian logistics company"}, "error": None},
    {"source": "website_browser", "ok": True, "data": {"title": "Acme", "careers": {"job_like_links": 12}},
     "error": None},
    {"source": "github", "ok": False, "data": {}, "error": "no org"},
    {"source": "hackernews", "ok": True, "data": {"stories_last_12_months": 4}, "error": None},
]

GOOD_VERDICT = {
    "fit": "strong_fit", "confidence": 0.95,
    "criteria": {"operating_business": "met", "momentum": "met", "automation_need": "met",
                 "within_reach": "met"},
    "reasoning": "Hiring 12 roles and runs a people-heavy logistics operation.",
    "evidence": [
        {"signal": "website_browser", "fact": "12 role-like links on careers page", "bears_on": "momentum",
         "direction": "for"},
        {"signal": "wikipedia", "fact": "Indian logistics company", "bears_on": "automation_need",
         "direction": "for"},
        {"signal": "website_browser", "fact": "Website sells shipping plans", "bears_on": "operating_business",
         "direction": "for"},
        {"signal": "wikipedia", "fact": "Founded 2019, mid-sized", "bears_on": "within_reach", "direction": "for"},
    ],
    "follow_up_question": "Which ops team handles shipment exceptions today?",
}
