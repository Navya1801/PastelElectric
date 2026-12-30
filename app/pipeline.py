"""One run of the pipeline: read the Sheet, work on the rows that need it, write verdicts back.

Safe to run again and again:
- A company is stored once (keyed by its normalised name), however many runs or duplicate rows.
- A row is only re-judged when its input changed, when it failed before, or when its verdict is
  older than RECHECK_DAYS. A row whose verdict cell was cleared just gets the stored verdict back.
- One company failing (bad site, API limit, crash) is recorded on that row and the run moves on.
- A database lock stops two runs (schedule + GitHub + button) from overlapping.
"""
from __future__ import annotations

import hashlib
import logging
import traceback
from datetime import timedelta, timezone

from sqlalchemy import select

from app.config import Settings
from app.db import Company, Verdict, best_verdict, save_signals, session_factory, start_run, upsert_company, utcnow
from app.enrich import enrich
from app.judge import judge
from app.sheets import SheetRow, open_sheet

log = logging.getLogger("pipeline")

FIT_LABELS = {"strong_fit": "Strong fit", "possible_fit": "Possible fit",
              "not_a_fit": "Not a fit", "insufficient_evidence": "Insufficient evidence"}


def input_hash(row: SheetRow) -> str:
    raw = "|".join([row.company.strip().lower(), row.website.strip().lower(), row.notes.strip()])
    return hashlib.sha256(raw.encode()).hexdigest()


SOURCE_LABELS = {"website_browser": "Website", "wikipedia": "Wikipedia", "github": "GitHub",
                 "hackernews": "Hacker News"}


def format_evidence(evidence: list[dict]) -> str:
    lines = []
    for e in evidence:
        arrow = {"for": "+", "against": "−"}.get(e.get("direction"), "·")
        src = SOURCE_LABELS.get(e.get("signal"), e.get("signal"))
        lines.append(f"{arrow} {e.get('fact')} ({src}; {str(e.get('bears_on') or '').replace('_', ' ')})")
    return "\n".join(lines)


def sheet_values(v: Verdict) -> dict[str, str]:
    reasoning = v.reasoning or ""
    notes = (v.evidence or {}).get("grounding_notes") if isinstance(v.evidence, dict) else None
    if notes:
        reasoning += "\n\nChecks: " + "; ".join(notes)
    items = v.evidence.get("items", []) if isinstance(v.evidence, dict) else (v.evidence or [])
    checked = v.created_at.replace(tzinfo=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return {
        "Fit": FIT_LABELS.get(v.fit, v.fit),
        "Confidence": f"{v.confidence:.2f}",
        "Reasoning": reasoning[:4000],
        "Evidence": format_evidence(items)[:4000],
        "Follow-up question": v.follow_up or "",
        "Status": (f"Done ({v.judge})" if v.judge != "rules-fallback"
                   else "Basic checks only: AI model unavailable, will retry"),
        "Last checked": checked,
    }


QUOTA_WAIT_HOURS = 3


def needs_work(row: SheetRow, company: Company | None, h: str, recheck_days: int) -> str | None:
    """Once a row is filled it stays filled. Only new rows, rows no model has judged yet and empty new
    columns get work by themselves; anything else waits until someone presses Run agent or Fill this row again."""
    if company is None:
        return "new company"
    waited = company.checked_at and utcnow() - company.checked_at < timedelta(hours=QUOTA_WAIT_HOURS)
    best = best_verdict(company)
    if best is None or best.judge == "rules-fallback":
        if company.status in ("quota", "error") and waited:
            return None      # no model answered last time: wait a few hours instead of trying every run
        return "no verdict yet" if best is None else "waiting for a model"
    if any(not v for v in row.extra.values()):
        return "new column to fill"
    return None


def process_company(row: SheetRow, settings: Settings, Session, sheet, reason: str) -> dict:
    h = input_hash(row)
    with Session() as s:
        c = upsert_company(s, row.company, row.website or None)
        c.status = "processing"
        s.commit()
        cid = c.id
    sheet.write(row.row_number, {"Status": f"Working… ({reason})"})

    signals, context = enrich(row.company, row.website or None, settings)
    fill = [col for col, val in row.extra.items() if not val]
    verdict, judge_name = judge(row.company, row.notes, signals, context, settings, fill)

    with Session() as s:
        c = s.get(Company, cid)
        if context.get("website") and context.get("website_source") != "guessed":
            c.website = c.website or context["website"]
        save_signals(s, c, signals)
        earlier = best_verdict(c)
        if judge_name == "rules-fallback" and earlier is not None and earlier.judge != "rules-fallback":
            # No model answered. Never replace a good verdict with basic checks: keep it and try later.
            c.input_hash, c.status, c.checked_at = h, "quota", utcnow()
            c.last_error = "no model answered; kept the earlier verdict and will try again later"
            s.commit()
            sheet.write(row.row_number, sheet_values(earlier))
            return {"company": row.company, "fit": earlier.fit, "confidence": earlier.confidence,
                    "signals_ok": f"{sum(1 for x in signals if x['ok'])}/{len(signals)}", "judge": "kept-earlier"}
        v = Verdict(company_id=c.id, fit=verdict["fit"], confidence=verdict["confidence"],
                    reasoning=verdict["reasoning"], follow_up=verdict["follow_up_question"],
                    evidence={"items": verdict["evidence"], "criteria": verdict["criteria"],
                              "grounding_notes": verdict["grounding_notes"],
                              "website": context.get("website"),
                              "website_source": context.get("website_source"),
                              "column_values": verdict.get("column_values", {})},
                    judge=judge_name)
        s.add(v)
        c.input_hash = h
        c.status = "done" if judge_name != "rules-fallback" else "quota"
        c.last_error = None if judge_name != "rules-fallback" else "no model answered; will retry"
        c.checked_at = utcnow()
        s.commit()
        s.refresh(v)
        values = sheet_values(v)
        for col, cv in (verdict.get("column_values") or {}).items():
            values[col] = cv["value"]
        sheet.write(row.row_number, values)
    ok = sum(1 for x in signals if x["ok"])
    return {"company": row.company, "fit": verdict["fit"], "confidence": verdict["confidence"],
            "signals_ok": f"{ok}/{len(signals)}", "judge": judge_name}


def run_once(settings: Settings, trigger: str = "cli", force: list[str] | None = None, sheet=None,
             owner: str = "main") -> dict:
    Session = session_factory(settings.database_url)
    with Session() as s:
        run = start_run(s, trigger, owner=owner)
        if run is None:
            return {"status": "skipped", "reason": "another run is in progress"}
        run_id = run.id

    summary: dict = {"run_id": run_id, "trigger": trigger, "processed": [], "skipped": 0,
                     "restored": 0, "errors": []}
    force_keys = {f.strip().lower() for f in (force or [])}
    force_all = "*" in force_keys
    try:
        sheet = sheet or open_sheet(settings)
        rows = sheet.read_rows()
        summary["rows_in_sheet"] = len(rows)
        seen_this_run: dict[str, dict] = {}
        for row in rows:
            h = input_hash(row)
            from app.db import company_key
            key = company_key(row.company)
            if key in seen_this_run:
                # Same company twice in the Sheet: copy the verdict, don't do the work twice.
                with Session() as s:
                    c = s.scalar(select(Company).where(Company.key == key))
                    if c and c.verdicts:
                        sheet.write(row.row_number, sheet_values(best_verdict(c)))
                        summary["restored"] += 1
                continue
            with Session() as s:
                c = s.scalar(select(Company).where(Company.key == key))
                reason = needs_work(row, c, h, settings.recheck_days)
                if force_all or row.company.strip().lower() in force_keys:
                    reason = "run on demand"
                if reason is None:
                    best = best_verdict(c)
                    want = sheet_values(best) if best is not None else None
                    if want and (row.fit != want["Fit"] or row.status != want["Status"]):
                        sheet.write(row.row_number, sheet_values(best))     # the Sheet drifted: put the verdict back
                        summary["restored"] += 1
                    else:
                        summary["skipped"] += 1
                    seen_this_run[key] = {}
                    continue
            if len(summary["processed"]) >= settings.max_companies_per_run:
                summary.setdefault("left_for_next_run", 0)
                summary["left_for_next_run"] += 1
                continue
            try:
                result = process_company(row, settings, Session, sheet, reason)
                summary["processed"].append(result)
            except Exception as exc:
                log.exception("company failed: %s", row.company)
                summary["errors"].append({"company": row.company, "error": str(exc)[:300]})
                with Session() as s:
                    c = s.scalar(select(Company).where(Company.key == key))
                    if c:
                        c.status, c.last_error = "error", str(exc)[:1000]
                        s.commit()
                try:
                    sheet.write(row.row_number, {"Status": f"Error: {str(exc)[:200]} (will retry)"})
                except Exception:
                    pass
            seen_this_run[key] = {}
        status = "done"
    except Exception as exc:
        log.error("run failed: %s", traceback.format_exc())
        summary["errors"].append({"run": str(exc)[:500]})
        status = "failed"
    with Session() as s:
        from app.db import Run
        r = s.get(Run, run_id)
        r.status, r.finished_at, r.summary = status, utcnow(), summary
        s.commit()
    summary["status"] = status
    return summary
