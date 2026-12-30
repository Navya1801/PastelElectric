"""Signal: Hacker News mentions in the last 12 months (Algolia API, free, no key).
A rough read on attention and launches."""
from __future__ import annotations

import time

from app.signals.base import http_get_json, result


def fetch(name: str) -> dict:
    src = "hackernews"
    since = int(time.time()) - 365 * 24 * 3600
    try:
        data = http_get_json("https://hn.algolia.com/api/v1/search", params={
            "query": f'"{name}"', "tags": "story",
            "numericFilters": f"created_at_i>{since}", "hitsPerPage": 8,
        })
        hits = data.get("hits", [])
        n = name.lower()
        relevant = [h for h in hits if n in (h.get("title") or "").lower()]
        return result(src, True, {
            "stories_last_12_months": data.get("nbHits", 0),
            "title_mentions_in_top_8": len(relevant),
            "top_stories": [{"title": h.get("title"), "points": h.get("points"),
                             "date": (h.get("created_at") or "")[:10]} for h in relevant[:5]],
        })
    except Exception as exc:
        return result(src, False, {"searched": name}, str(exc)[:300])
