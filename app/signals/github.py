"""Signal: public GitHub organisation activity (REST API, works without a key at 60 calls/hour;
a token raises that limit). Shows whether the company ships software in the open and how recently."""
from __future__ import annotations

import time
from datetime import datetime, timezone

from app.db import company_key
from app.signals.base import domain_of, http_get_json, result

_paused_until = 0.0          # GitHub said "rate limit": leave it alone for a while
_cache: dict[tuple, tuple[float, dict]] = {}
CACHE_SECONDS = 6 * 3600
PAUSE_SECONDS = 30 * 60


def fetch(name: str, website: str | None, token: str = "") -> dict:
    global _paused_until
    src = "github"
    now = time.time()
    ck = (company_key(name), domain_of(website))
    if ck in _cache and now - _cache[ck][0] < CACHE_SECONDS:
        return _cache[ck][1]
    if now < _paused_until:
        return result(src, False, {"searched": name}, "rate limit reached")
    out = _fetch(name, website, token)
    low = (out.get("error") or "").lower()
    if not out["ok"] and "rate limit" in low:
        _paused_until = now + PAUSE_SECONDS
    else:
        _cache[ck] = (now, out)
    return out


def _fetch(name: str, website: str | None, token: str = "") -> dict:
    src = "github"
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        found = http_get_json("https://api.github.com/search/users",
                              params={"q": f"{name} type:org", "per_page": 5}, headers=headers)
        key = company_key(name).replace("-", "")
        site = domain_of(website)
        chosen, how = None, ""
        for item in found.get("items", []):
            org = http_get_json(f"https://api.github.com/orgs/{item['login']}", headers=headers)
            blog = domain_of(org.get("blog"))
            if site and blog and (blog == site or blog.endswith("." + site) or site.endswith("." + blog)):
                chosen, how = org, "org website matches company website"
                break
            if item["login"].lower().replace("-", "") == key and chosen is None:
                chosen, how = org, "org name matches company name"
                if not site:
                    break
        if not chosen:
            return result(src, False, {"searched": name}, "no GitHub organisation clearly belongs to this company")
        repos = http_get_json(f"https://api.github.com/orgs/{chosen['login']}/repos",
                              params={"sort": "pushed", "per_page": 5}, headers=headers)
        last_push = repos[0]["pushed_at"] if repos else None
        days_since = None
        if last_push:
            dt = datetime.fromisoformat(last_push.replace("Z", "+00:00"))
            days_since = (datetime.now(timezone.utc) - dt).days
        return result(src, True, {
            "org": chosen["login"],
            "match": how,
            "public_repos": chosen.get("public_repos"),
            "followers": chosen.get("followers"),
            "last_push_days_ago": days_since,
            "recent_repos": [{"name": r["name"], "stars": r.get("stargazers_count"),
                              "language": r.get("language")} for r in repos[:5]],
        })
    except Exception as exc:
        return result(src, False, {"searched": name}, str(exc)[:300])
