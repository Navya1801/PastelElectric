"""Collect every signal for one company. Each source is isolated: a slow site, an API limit or a
crash in one source is recorded as a failed signal and the others carry on."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from app.config import Settings
from app.signals import github, hackernews, website, wikipedia
from app.signals.base import result


def _safe(fn, source: str, timeout: float, *args) -> dict:
    with ThreadPoolExecutor(max_workers=1) as ex:
        fut = ex.submit(fn, *args)
        try:
            return fut.result(timeout=timeout)
        except FutureTimeout:
            return result(source, False, {}, f"timed out after {int(timeout)}s")
        except Exception as exc:  # a bug in one source must never stop the run
            return result(source, False, {}, f"crashed: {str(exc)[:200]}")


def enrich(name: str, sheet_website: str | None, settings: Settings) -> tuple[list[dict], dict]:
    """Returns (signals, context). Context says where the website came from."""
    t = settings.signal_timeout
    wiki = _safe(wikipedia.fetch, "wikipedia", t, name)

    site, site_source = sheet_website, "sheet"
    if not site and wiki["ok"] and wiki["data"].get("official_website"):
        site, site_source = wiki["data"]["official_website"], "wikidata"
    if not site:
        site, site_source = website.guess_website(name), "guessed"

    with ThreadPoolExecutor(max_workers=2) as ex:
        gh_f = ex.submit(_safe, github.fetch, "github", t, name, site, settings.github_token)
        hn_f = ex.submit(_safe, hackernews.fetch, "hackernews", t, name)
        # The browser runs in this thread (Playwright's sync API wants its own thread).
        web = _safe(website.fetch, "website_browser", t + 30, name, site, settings.browser_path, t)
        signals = [wiki, web, gh_f.result(), hn_f.result()]

    return signals, {"website": site, "website_source": site_source}
