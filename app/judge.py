"""Turn signals into a structured, grounded verdict.

The LLM is asked for reasoning against the fit definition, not a summary. After it answers, code
checks the answer: evidence that points at a signal we don't have is thrown out, and confidence is
capped by how much real evidence exists, so thin evidence can never produce a confident call.
"""
from __future__ import annotations

import json
import logging
import time

import httpx

from app.config import Settings

log = logging.getLogger(__name__)

FITS = ["strong_fit", "possible_fit", "not_a_fit", "insufficient_evidence"]
CRITERIA = ["operating_business", "momentum", "automation_need", "within_reach"]
CRITERION_VALUES = ["met", "not_met", "unknown"]

SCHEMA = {
    "type": "object",
    "properties": {
        "fit": {"type": "string", "enum": FITS},
        "confidence": {"type": "number"},
        "criteria": {
            "type": "object",
            "properties": {c: {"type": "string", "enum": CRITERION_VALUES} for c in CRITERIA},
            "required": CRITERIA,
        },
        "reasoning": {"type": "string"},
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "signal": {"type": "string"},
                    "fact": {"type": "string"},
                    "bears_on": {"type": "string", "enum": CRITERIA},
                    "direction": {"type": "string", "enum": ["for", "against", "neutral"]},
                },
                "required": ["signal", "fact", "bears_on", "direction"],
            },
        },
        "follow_up_question": {"type": "string"},
        "column_values": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "column": {"type": "string"},
                    "value": {"type": "string"},
                    "basis": {"type": "string", "enum": ["signal", "general_knowledge", "unknown"]},
                    "signal": {"type": "string"},
                },
                "required": ["column", "value", "basis"],
            },
        },
    },
    "required": ["fit", "confidence", "criteria", "reasoning", "evidence", "follow_up_question", "column_values"],
}

SYSTEM = """You are an analyst in a founder's office. You decide whether a company is a fit, using ONLY the signals given.
Rules:
- Judge each of the four criteria as met, not_met or unknown. Unknown is honest; do not guess.
- Every evidence item must name the signal it came from (use the signal's exact source name) and state a fact that is actually in that signal.
- The reasoning must connect evidence to criteria and say what tipped the call. Do not just describe the company.
- If the evidence is thin, conflicting, or the website was guessed, lower your confidence and say why.
- Use insufficient_evidence when fewer than two criteria can be judged.
- The follow-up question is the single question a person should answer next to firm up the call.
- Confidence is a number from 0 to 1.
- columns_to_fill lists extra spreadsheet columns a person added. For each one, give a short cell value that fits the
  column's name (a number, a date, a name or a few words). Use basis "signal" and name the signal when the value comes
  from a signal; "general_knowledge" when it comes from what you know about the company (only if you are confident);
  otherwise value "Unknown" with basis "unknown". Never invent figures."""


def compact_signals(signals: list[dict]) -> list[dict]:
    out = []
    for s in signals:
        d = dict(s.get("data") or {})
        if "text_excerpt" in d:
            d["text_excerpt"] = d["text_excerpt"][:1200]
        out.append({"source": s["source"], "ok": s["ok"], "error": s.get("error"), "data": d})
    return out


def build_prompt(name: str, notes: str, context: dict, signals: list[dict], fit_definition: str,
                 fill_columns: list[str] | None = None) -> str:
    return json.dumps({
        "company": name,
        "columns_to_fill": fill_columns or [],
        "notes_from_sheet": notes or None,
        "website": context.get("website"),
        "website_came_from": context.get("website_source"),
        "fit_definition": fit_definition,
        "signals": compact_signals(signals),
    }, ensure_ascii=False, default=str)


def _post(url: str, headers: dict, body: dict, retries: int = 2) -> dict:
    last = None
    for attempt in range(retries + 1):
        r = httpx.post(url, headers=headers, json=body, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if attempt < retries:
                time.sleep(min(float(r.headers.get("retry-after", 5 * (attempt + 1)) or 5), 20))
                continue
            raise RuntimeError(last)
        r.raise_for_status()
        return r.json()
    raise RuntimeError(last or "request failed")


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
# Tried in order after GEMINI_MODEL. Google retires and restricts model names over time,
# so if all of these are gone the app asks the API which Flash models this key can use.
GEMINI_FALLBACKS = ["gemini-3.6-flash", "gemini-3.8-flash", "gemini-flash-latest",
                    "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"]
_working_model: str | None = None


class ModelMissing(RuntimeError):
    pass


def _discover_flash_models(key: str) -> list[str]:
    try:
        r = httpx.get(f"{GEMINI_BASE}/models", params={"pageSize": 200},
                      headers={"x-goog-api-key": key}, timeout=20)
        r.raise_for_status()
        names = [m["name"].split("/", 1)[-1] for m in r.json().get("models", [])
                 if "generateContent" in (m.get("supportedGenerationMethods") or [])]
    except Exception:
        return []
    flash = [n for n in names if "flash" in n and "image" not in n and "tts" not in n
             and "live" not in n and "audio" not in n]
    return sorted(flash, key=lambda n: ("preview" in n or "exp" in n, "lite" in n, n), reverse=False)


def gemini_generate(body: dict, s: Settings, retries: int = 2) -> dict:
    """POST generateContent, falling back across model names when one is not found."""
    global _working_model
    headers = {"x-goog-api-key": s.gemini_api_key, "Content-Type": "application/json"}
    tried: list[str] = []

    def attempt(model: str) -> dict:
        try:
            return _post(f"{GEMINI_BASE}/models/{model}:generateContent", headers, body, retries)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (400, 404) and (
                    exc.response.status_code == 404 or "not found" in exc.response.text.lower()
                    or "not supported" in exc.response.text.lower()):
                raise ModelMissing(model) from exc
            raise

    order = []
    for m in [_working_model, s.gemini_model, *GEMINI_FALLBACKS]:
        if m and m not in order:
            order.append(m)
    for pool in (order, None):
        if pool is None:
            pool = [m for m in _discover_flash_models(s.gemini_api_key) if m not in tried]
        for model in pool:
            tried.append(model)
            try:
                data = attempt(model)
                _working_model = model
                return data
            except ModelMissing:
                continue
    raise RuntimeError("no Gemini model available to this key (tried " + ", ".join(tried[:8]) + ")")


def friendly_error(err: str) -> str:
    """One short, plain reason for the page and the Sheet; the raw error goes to the log."""
    e = err.lower()
    if "no gemini model" in e or "404" in e or "not found" in e:
        return "the AI model could not be reached"
    if "429" in e or "quota" in e or "resource_exhausted" in e:
        return "the AI model's free quota was used up"
    if "401" in e or "403" in e or "api key" in e or "permission" in e:
        return "the AI key was not accepted"
    if "timeout" in e or "timed out" in e:
        return "the AI model did not answer in time"
    return "the AI model returned an error"


def ask_gemini(prompt: str, s: Settings) -> dict:
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json",
                             "responseSchema": SCHEMA},
    }
    data = gemini_generate(body, s)
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return json.loads(text)


def ask_groq(prompt: str, s: Settings) -> dict:
    body = {
        "model": s.groq_model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM + "\nReply with one JSON object matching this schema: "
             + json.dumps(SCHEMA)},
            {"role": "user", "content": prompt},
        ],
    }
    data = _post("https://api.groq.com/openai/v1/chat/completions",
                 {"Authorization": f"Bearer {s.groq_api_key}"}, body)
    return json.loads(data["choices"][0]["message"]["content"])


def rules_fallback(signals: list[dict], context: dict) -> dict:
    """Used only when no LLM answers (no key, or every free quota is used up).
    Deliberately low confidence: it can say a company exists, not whether it fits."""
    ok = {s["source"]: s for s in signals if s["ok"]}
    evidence = []
    if "website_browser" in ok:
        d = ok["website_browser"]["data"]
        evidence.append({"signal": "website_browser", "fact": f"Website loads: {d.get('title')}",
                         "bears_on": "operating_business", "direction": "for"})
        if d.get("careers", {}).get("job_like_links"):
            evidence.append({"signal": "website_browser",
                             "fact": f"{d['careers']['job_like_links']} role-like links on the careers page",
                             "bears_on": "momentum", "direction": "for"})
    if "wikipedia" in ok:
        evidence.append({"signal": "wikipedia", "fact": ok["wikipedia"]["data"].get("description") or "Has an article",
                         "bears_on": "operating_business", "direction": "for"})
    return {
        "fit": "insufficient_evidence",
        "confidence": 0.2,
        "criteria": {"operating_business": "met" if evidence else "unknown", "momentum": "unknown",
                     "automation_need": "unknown", "within_reach": "unknown"},
        "reasoning": "No language model was available for this run, so only basic checks were made. "
                     "The company " + ("appears to be operating" if evidence else "could not be confirmed")
                     + "; fit needs a model's judgement. It will be judged again on the next run.",
        "evidence": evidence,
        "follow_up_question": "Rerun once the model quota resets to get a full judgement.",
    }


def ground(verdict: dict, signals: list[dict], context: dict, fill_columns: list[str] | None = None) -> dict:
    """Make the verdict honest: drop ungrounded evidence and cap confidence by evidence strength."""
    ok_sources = {s["source"] for s in signals if s["ok"]}
    notes = []

    fit = verdict.get("fit") if verdict.get("fit") in FITS else "insufficient_evidence"
    try:
        conf = float(verdict.get("confidence", 0))
    except (TypeError, ValueError):
        conf = 0.0
    if conf > 1:
        conf = conf / 100 if conf <= 100 else 1.0
    conf = max(0.0, min(conf, 1.0))

    kept, dropped = [], 0
    for e in verdict.get("evidence") or []:
        if isinstance(e, dict) and e.get("signal") in ok_sources and e.get("fact"):
            kept.append({k: e.get(k) for k in ("signal", "fact", "bears_on", "direction")})
        else:
            dropped += 1
    if dropped:
        notes.append(f"{dropped} evidence item(s) dropped because they did not trace to a working signal")

    criteria = verdict.get("criteria") or {}
    criteria = {c: (criteria.get(c) if criteria.get(c) in CRITERION_VALUES else "unknown") for c in CRITERIA}
    # A criterion can only be met or not met if some grounded evidence speaks to it.
    backed = {e.get("bears_on") for e in kept}
    unbacked = [c for c in CRITERIA if criteria[c] != "unknown" and c not in backed]
    for c in unbacked:
        criteria[c] = "unknown"
    if unbacked:
        notes.append("set to unknown for lack of evidence: " + ", ".join(c.replace("_", " ") for c in unbacked))
    unknown = sum(1 for v in criteria.values() if v == "unknown")

    caps = {0: 0.15, 1: 0.45, 2: 0.7}
    cap = caps.get(len(ok_sources), 0.9)
    reason = f"{len(ok_sources)} of {len(signals)} signals worked"
    if len(kept) < 2:
        cap, reason = min(cap, 0.4), "fewer than two grounded evidence items"
    if unknown >= 2:
        cap, reason = min(cap, 0.5), f"{unknown} of 4 criteria unknown"
    if context.get("website_source") == "guessed":
        cap, reason = min(cap, 0.6), "website was guessed, not confirmed"
    if conf > cap:
        notes.append(f"confidence lowered from {conf:.2f} to {cap:.2f} ({reason})")
        conf = cap
    if len(ok_sources) == 0 or unknown >= 3:
        if fit != "insufficient_evidence":
            notes.append(f"call changed from {fit.replace('_', ' ')} to insufficient evidence (too little to go on)")
        fit = "insufficient_evidence"

    column_values = {}
    wanted = {c.lower(): c for c in (fill_columns or [])}
    for cv in verdict.get("column_values") or []:
        if not isinstance(cv, dict):
            continue
        col = wanted.get(str(cv.get("column", "")).strip().lower())
        if not col:
            continue
        basis = cv.get("basis") if cv.get("basis") in ("signal", "general_knowledge", "unknown") else "unknown"
        if basis == "signal" and cv.get("signal") not in ok_sources:
            basis = "general_knowledge"
        value = str(cv.get("value") or "").strip()[:200] or "Unknown"
        if basis == "unknown":
            value = "Unknown"
        column_values[col] = {"value": value, "basis": basis, "signal": cv.get("signal") if basis == "signal" else None}

    return {
        "column_values": column_values,
        "fit": fit,
        "confidence": round(conf, 2),
        "criteria": criteria,
        "reasoning": (verdict.get("reasoning") or "").strip(),
        "evidence": kept,
        "follow_up_question": (verdict.get("follow_up_question") or "").strip(),
        "grounding_notes": notes,
    }


def judge(name: str, notes: str, signals: list[dict], context: dict, s: Settings,
          fill_columns: list[str] | None = None) -> tuple[dict, str]:
    """Returns (verdict, judge_name). Tries Gemini, then Groq, then the rules fallback."""
    prompt = build_prompt(name, notes, context, signals, s.fit_definition, fill_columns)
    errors = []
    for label, enabled, fn in (
        ("gemini", bool(s.gemini_api_key), ask_gemini),
        (f"groq:{s.groq_model}", bool(s.groq_api_key), ask_groq),
    ):
        if not enabled:
            continue
        try:
            raw = fn(prompt, s)
            if label == "gemini":
                label = f"gemini:{_working_model or s.gemini_model}"
            return ground(raw, signals, context, fill_columns), label
        except Exception as exc:
            log.warning("judge %s failed for %s: %s", label, name, str(exc)[:500])
            errors.append(friendly_error(str(exc)))
    v = ground(rules_fallback(signals, context), signals, context)  # leaves extra columns empty for a retry
    if errors:
        v["grounding_notes"].append("Basic checks only, because " + " and ".join(dict.fromkeys(errors))
                                    + ". It will be judged again on the next run.")
    return v, "rules-fallback"


IMAGE_PROMPT = """Read this image (for example a list, a business card, a screenshot of a table or a photo of a sign)
and pull out every company in it. Return one row per company with these columns: {columns}.
Use only what the image shows. Leave a cell empty if the image does not show it. Do not guess websites."""


def extract_rows_from_image(image: bytes, mime: str, columns: list[str], s: Settings) -> list[dict]:
    """Gemini reads an uploaded image into spreadsheet rows (column name -> value)."""
    import base64
    if not s.gemini_api_key:
        raise RuntimeError("Reading images needs a Gemini key (GEMINI_API_KEY)")
    schema = {"type": "object", "properties": {"rows": {"type": "array", "items": {
        "type": "object", "properties": {c: {"type": "string"} for c in columns}, "required": columns[:1]}}},
        "required": ["rows"]}
    body = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": mime, "data": base64.b64encode(image).decode()}},
            {"text": IMAGE_PROMPT.format(columns=", ".join(columns))}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "responseSchema": schema},
    }
    data = gemini_generate(body, s)
    rows = json.loads(data["candidates"][0]["content"]["parts"][0]["text"]).get("rows", [])
    clean = []
    for r in rows[:50]:
        row = {c: str(r.get(c) or "").strip()[:300] for c in columns}
        if row.get(columns[0]):
            clean.append(row)
    return clean
