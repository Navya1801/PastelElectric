"""Signal: Wikipedia + Wikidata (free, no key). Gives a neutral description, founding year,
headcount and the official website, which the browser step then visits."""
from __future__ import annotations

from app.db import company_key
from app.signals.base import http_get_json, result

COMPANY_WORDS = ("company", "corporation", "business", "startup", "firm", "manufacturer", "provider",
                 "platform", "brand", "retailer", "developer", "conglomerate", "bank", "airline",
                 "organization", "organisation", "service", "software", "multinational", "subsidiary")


def _claim_value(entity: dict, prop: str):
    try:
        snak = entity["claims"][prop][0]["mainsnak"]["datavalue"]["value"]
    except (KeyError, IndexError, TypeError):
        return None
    if isinstance(snak, dict):
        if "amount" in snak:
            try:
                return int(float(snak["amount"]))
            except ValueError:
                return None
        if "time" in snak:
            return snak["time"][1:5]
    return snak


def fetch(name: str) -> dict:
    src = "wikipedia"
    try:
        search = http_get_json("https://en.wikipedia.org/w/api.php", params={
            "action": "query", "list": "search", "srsearch": f"{name} company",
            "format": "json", "srlimit": 5,
        })
        hits = search.get("query", {}).get("search", [])
        key = company_key(name)
        chosen = None
        for h in hits:
            if key and key.split("-")[0] in company_key(h["title"]):
                chosen = h["title"]
                break
        if not chosen:
            return result(src, False, {"searched": name}, "no Wikipedia article matched this name")
        summary = http_get_json(
            "https://en.wikipedia.org/api/rest_v1/page/summary/" + chosen.replace(" ", "_"))
        desc = (summary.get("description") or "")
        extract = (summary.get("extract") or "")[:1200]
        looks_like_company = any(w in (desc + " " + extract[:300]).lower() for w in COMPANY_WORDS)
        data = {
            "title": summary.get("title"),
            "description": desc,
            "extract": extract,
            "url": summary.get("content_urls", {}).get("desktop", {}).get("page"),
            "looks_like_company": looks_like_company,
        }
        qid = summary.get("wikibase_item")
        if qid:
            try:
                ent = http_get_json(f"https://www.wikidata.org/wiki/Special:EntityData/{qid}.json")
                e = ent["entities"][qid]
                data.update({
                    "official_website": _claim_value(e, "P856"),
                    "founded": _claim_value(e, "P571"),
                    "employees": _claim_value(e, "P1128"),
                })
            except Exception as exc:  # Wikidata is a bonus; the summary is still useful
                data["wikidata_error"] = str(exc)[:200]
        if not looks_like_company:
            return result(src, False, data, "matched article does not look like a company")
        return result(src, True, data)
    except Exception as exc:
        return result(src, False, {"searched": name}, str(exc)[:300])
