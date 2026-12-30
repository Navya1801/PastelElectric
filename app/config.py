"""All settings come from environment variables, so no secret ever lives in the code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # a local .env file is read when present; on Render the variables are set in the dashboard
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


DEFAULT_FIT = (
    "LH2 AI Labs looks for companies where AI automation would clearly pay off. "
    "A company is a FIT when: (1) it is a real, operating business with a working product or service; "
    "(2) it shows signs of momentum (hiring, recent launches, press or developer activity); "
    "(3) it runs work that is repetitive and people-heavy (operations, support, sales, content, data entry), "
    "so automation saves real time or money; and (4) it is within reach as a partner: a startup or "
    "mid-sized company, not a tech giant or frontier AI lab that would build everything in-house. "
    "A company is NOT A FIT when it fails (1) or (4), or when it already sells the same kind of AI automation."
)


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./data/agent.db"))
    sheet_id: str = field(default_factory=lambda: _env("GOOGLE_SHEET_ID"))
    sheet_tab: str = field(default_factory=lambda: _env("GOOGLE_SHEET_TAB", "Companies"))
    # The service-account JSON, pasted whole into one environment variable (or a path to the file).
    google_credentials: str = field(default_factory=lambda: _env("GOOGLE_SERVICE_ACCOUNT_JSON"))
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY"))
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.6-flash"))
    groq_api_key: str = field(default_factory=lambda: _env("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: _env("GROQ_MODEL", "llama-3.3-70b-versatile"))
    github_token: str = field(default_factory=lambda: _env("GITHUB_TOKEN"))
    run_token: str = field(default_factory=lambda: _env("RUN_TOKEN"))
    poll_minutes: int = field(default_factory=lambda: int(_env("POLL_MINUTES", "5") or 5))
    scheduler_enabled: bool = field(default_factory=lambda: _env("SCHEDULER_ENABLED", "true").lower() != "false")
    recheck_days: int = field(default_factory=lambda: int(_env("RECHECK_DAYS", "7") or 7))
    browser_path: str = field(default_factory=lambda: _env("BROWSER_EXECUTABLE"))
    signal_timeout: float = field(default_factory=lambda: float(_env("SIGNAL_TIMEOUT_SECONDS", "45") or 45))
    max_companies_per_run: int = field(default_factory=lambda: int(_env("MAX_COMPANIES_PER_RUN", "15") or 15))
    # The account that owns the Google Sheet notebook. Empty: no account owns it (it stays safe).
    owner_email: str = field(default_factory=lambda: _env("OWNER_EMAIL").lower())
    fit_definition: str = field(default_factory=lambda: _env("FIT_DEFINITION", DEFAULT_FIT) or DEFAULT_FIT)


def get_settings() -> Settings:
    return Settings()
