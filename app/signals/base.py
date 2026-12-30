"""Shared helpers for every signal source.

Every source returns the same shape, so one failing source never breaks the others:
    {"source": str, "ok": bool, "data": dict, "error": str | None}
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlparse

import httpx

USER_AGENT = "company-intel-agent/1.0 (internship assignment; public pages only)"


def plain_error(error: str | None) -> str | None:
    """A short message a person can read, never a raw exception with URLs in it."""
    if not error:
        return error
    e = str(error)
    low = e.lower()
    if "rate limit" in low or " 429" in low or "'429" in low:
        return "Rate limit reached, so this source was skipped. It will be tried again later."
    if "403" in low:
        return "The site refused the request."
    if "404" in low:
        return "Nothing was found there."
    if "timed out" in low or "timeout" in low:
        return "The site took too long to answer."
    e = re.sub(r"https?://\S+", "", e)
    e = re.sub(r"\s*For more information check:?\s*", " ", e)
    e = re.sub(r"\s+", " ", e).strip(" .")
    return (e[:140] + "…") if len(e) > 140 else (e or "It didn't work this time.")


def result(source: str, ok: bool, data: dict | None = None, error: str | None = None) -> dict:
    return {"source": source, "ok": ok, "data": data or {}, "error": plain_error(error)}


def http_get_json(url: str, params: dict | None = None, headers: dict | None = None,
                  timeout: float = 15.0, retries: int = 2) -> dict | list:
    """GET with a short, polite retry on rate limits and server errors."""
    h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        h.update(headers)
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = httpx.get(url, params=params, headers=h, timeout=timeout, follow_redirects=True)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                wait = min(float(r.headers.get("retry-after", 2 ** attempt) or 1), 10)
                time.sleep(wait)
                continue
            r.raise_for_status()
            return r.json()
        except (httpx.TransportError, httpx.HTTPStatusError) as exc:
            last_exc = exc
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500 \
                    and exc.response.status_code != 429:
                break
            if attempt < retries:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"request failed: {last_exc}")


def domain_of(url: str | None) -> str:
    if not url:
        return ""
    if "://" not in url:
        url = "https://" + url
    host = urlparse(url).netloc.lower()
    return host[4:] if host.startswith("www.") else host


def normalise_url(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    if not url:
        return None
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url
