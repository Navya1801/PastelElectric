"""Web app: a small dashboard, a JSON API, and the scheduler that keeps the pipeline running."""
from __future__ import annotations

import html
import logging
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import desc, select

import app.judge as judge_mod
from app import files as files_mod
from app.ask import answer as scout_answer
from app.config import get_settings
from app.db import Company, Run, clear_interrupted, company_key, session_factory
from app.pipeline import FIT_LABELS, run_once
from app.sheets import HEADERS, INPUT_COLS, OUTPUT_COLS, custom_columns, open_sheet, shift_formula_rows

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
settings = get_settings()
Session = session_factory(settings.database_url)
_last_public_trigger = {"t": 0.0}
COOLDOWN_SECONDS = 60


_debounce: dict = {"timer": None}


def _run_soon(trigger: str, delay: float = 6.0) -> None:
    """Typing fires many saves; wait until the person pauses (so the website typed after the name is used)."""
    if _debounce["timer"]:
        _debounce["timer"].cancel()
    t = threading.Timer(delay, lambda: _run_in_background(trigger))
    t.daemon = True
    _debounce["timer"] = t
    t.start()


def _run_in_background(trigger: str, force: list[str] | None = None) -> None:
    def go():
        # If another run is going, wait for it and then run, so a row added mid-run is not left for later.
        for _ in range(60):
            try:
                out = run_once(settings, trigger=trigger, force=force)
            except Exception:
                log.exception("run crashed")
                return
            if out.get("status") != "skipped":
                log.info("run finished: %s", out)
                return
            time.sleep(5)
    threading.Thread(target=go, daemon=True).start()


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = None
    try:
        with Session() as s:
            if clear_interrupted(s):
                log.info("cleared a run interrupted by a restart")
    except Exception as exc:  # never block startup on this
        log.warning("could not clear interrupted runs: %s", exc)
    if settings.scheduler_enabled:
        scheduler = BackgroundScheduler(timezone="UTC")
        scheduler.add_job(lambda: run_once(settings, trigger="schedule"), "interval",
                          minutes=settings.poll_minutes, id="poll", max_instances=1, coalesce=True)
        scheduler.start()
        _run_in_background("startup")
        log.info("scheduler on: every %s minutes", settings.poll_minutes)
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


app = FastAPI(title="Scout: company intelligence agent", lifespan=lifespan)
app.include_router(files_mod.setup(Session, lambda: get_table()))
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


def _verdict_dict(c: Company) -> dict:
    v = c.verdicts[-1] if c.verdicts else None
    out = {"company": c.name, "key": c.key, "website": c.website, "status": c.status,
           "last_error": c.last_error,
           "checked_at": c.checked_at.isoformat() + "Z" if c.checked_at else None,
           "signals_status": {x.source: bool(x.ok) for x in c.signals}}
    if v:
        ev = v.evidence or {}
        out["verdict"] = {"fit": v.fit, "label": FIT_LABELS.get(v.fit, v.fit), "confidence": v.confidence,
                          "reasoning": v.reasoning, "evidence": ev.get("items", []),
                          "criteria": ev.get("criteria", {}), "grounding_notes": ev.get("grounding_notes", []),
                          "follow_up_question": v.follow_up, "judge": v.judge,
                          "made_at": v.created_at.isoformat() + "Z"}
    return out


@app.get("/health")
def health():
    with Session() as s:
        last = s.scalar(select(Run).order_by(desc(Run.id)).limit(1))
    return {"ok": True, "scheduler": settings.scheduler_enabled, "poll_minutes": settings.poll_minutes,
            "llm": "gemini" if settings.gemini_api_key else ("groq" if settings.groq_api_key else "none"),
            "gemini_model": judge_mod._working_model or settings.gemini_model,
            "sheet": "google" if settings.sheet_id else "local-csv",
            "last_run": {"id": last.id, "status": last.status, "trigger": last.trigger,
                         "started_at": last.started_at.isoformat() + "Z"} if last else None}


@app.get("/api/companies")
def list_companies(fit: str | None = None):
    with Session() as s:
        cs = s.scalars(select(Company).order_by(desc(Company.updated_at))).all()
        rows = [_verdict_dict(c) for c in cs]
    if fit:
        rows = [r for r in rows if r.get("verdict", {}).get("fit") == fit]
    return rows


@app.get("/api/companies/{name}")
def get_company(name: str):
    with Session() as s:
        c = s.scalar(select(Company).where(Company.key == company_key(name)))
        if not c:
            raise HTTPException(404, "not found; add it to the Sheet first")
        out = _verdict_dict(c)
        out["signals"] = [{"source": x.source, "ok": bool(x.ok), "error": x.error, "data": x.data,
                           "fetched_at": x.fetched_at.isoformat() + "Z"} for x in c.signals]
        out["history"] = [{"fit": v.fit, "confidence": v.confidence, "judge": v.judge,
                           "made_at": v.created_at.isoformat() + "Z"} for v in c.verdicts]
    return out


@app.get("/api/runs")
def list_runs(limit: int = 10):
    with Session() as s:
        runs = s.scalars(select(Run).order_by(desc(Run.id)).limit(min(limit, 50))).all()
        return [{"id": r.id, "trigger": r.trigger, "status": r.status,
                 "started_at": r.started_at.isoformat() + "Z",
                 "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
                 "summary": r.summary} for r in runs]


class RunRequest(BaseModel):
    companies: list[str] | None = None
    trigger: str | None = None


@app.post("/api/run")
def trigger_run(body: RunRequest | None = None, authorization: str | None = Header(default=None)):
    """Start a run now. With the RUN_TOKEN it always starts; without it, at most once a minute,
    so anyone trying the demo can press the button without being able to hammer the free tiers."""
    authed = bool(settings.run_token) and authorization == f"Bearer {settings.run_token}"
    now = time.time()
    if not authed:
        if now - _last_public_trigger["t"] < COOLDOWN_SECONDS:
            raise HTTPException(429, "a run was started less than a minute ago; try again shortly")
        _last_public_trigger["t"] = now
    trig = (body.trigger if body and body.trigger and authed else None) or ("api-token" if authed else "api")
    _run_in_background(trig, body.companies if body else None)
    return {"started": True, "trigger": trig, "check": "/api/runs"}


class AddRequest(BaseModel):
    company: str
    website: str | None = ""


@app.post("/api/add")
def add_company(body: AddRequest):
    name = body.company.strip()
    if not name or len(name) > 120:
        raise HTTPException(400, "give a company name")
    open_sheet(settings).add_company(name, (body.website or "").strip()[:300])
    _run_in_background("added-row")
    return {"added": name, "key": company_key(name), "note": "added to the Sheet; a run has started"}


@app.post("/add")
async def add_form(request: Request):
    form = await request.form()
    name = str(form.get("company", "")).strip()
    if name and len(name) <= 120:
        open_sheet(settings).add_company(name, str(form.get("website", "")).strip()[:300])
        _run_in_background("added-row")
    return RedirectResponse("/?added=" + html.escape(name), status_code=303)


_table_cache: dict = {"t": 0.0, "data": None}


def _invalidate():
    _table_cache["t"] = 0.0


class AskRequest(BaseModel):
    question: str
    file_id: str | None = None   # ask about one sheet of a saved file instead of the Companies sheet
    sheet: int = 0


_ask_times: list[float] = []


@app.post("/api/ask")
def ask_scout(body: AskRequest):
    """Scout, the pet in the corner, answers questions about the sheet from the sheet."""
    q = (body.question or "").strip()
    if not q:
        raise HTTPException(400, "ask a question")
    now = time.time()
    _ask_times[:] = [t for t in _ask_times if now - t < 60]
    if len(_ask_times) >= 12:
        raise HTTPException(429, "Scout needs a short break; try again in a minute")
    _ask_times.append(now)
    if body.file_id:
        _, sheets = files_mod._all_sheets(body.file_id)
        cells = sheets[body.sheet]["cells"] if 0 <= body.sheet < len(sheets) else []
        headers = cells[0] if cells else []
        table = {"headers": headers, "rows": [{"cells": r} for r in cells[1:]]}
    else:
        table = get_table()
    text, source = scout_answer(q, table["headers"], table["rows"], settings)
    return {"answer": text, "source": source}


@app.get("/api/table")
def get_table():
    """The Sheet as the page's grid shows it: headers, every row (row numbers kept), and the agent's status."""
    now = time.time()
    if _table_cache["data"] is not None and now - _table_cache["t"] < 2.5:
        return _table_cache["data"]
    values = open_sheet(settings).read_table(formulas=True)
    head = values[0] if values else list(HEADERS)
    with Session() as s:
        status = {c.key: c.status for c in s.scalars(select(Company)).all()}
    try:
        ci = [h.strip().lower() for h in head].index("company")
    except ValueError:
        ci = 0
    rows = []
    for raw in values[1:]:
        cells = [shift_formula_rows(str(x), -1) if str(x).startswith("=") else str(x) for x in raw]
        cells += [""] * (len(head) - len(cells))
        name = cells[ci].strip() if ci < len(cells) else ""
        rows.append({"cells": cells[:len(head)], "status": status.get(company_key(name)) if name else None,
                     "key": company_key(name) if name else None})
    while rows and not any(c.strip() for c in rows[-1]["cells"]):
        rows.pop()
    running = False
    with Session() as s:
        last = s.scalar(select(Run).order_by(desc(Run.id)).limit(1))
        running = bool(last and last.status == "running")
    data = {"headers": head, "rows": rows, "input_columns": INPUT_COLS, "agent_columns": OUTPUT_COLS,
            "custom_columns": custom_columns(head), "running": running}
    _table_cache.update(t=now, data=data)
    return data


class CellRequest(BaseModel):
    row: int            # grid row, 0-based (Sheet row = row + 2)
    column: str
    value: str = ""


@app.post("/api/cell")
def set_cell(body: CellRequest):
    """A person typed in a cell on the page. Their columns go to the Sheet; the agent's columns are read-only."""
    col = body.column.strip()
    if col.lower() in {c.lower() for c in OUTPUT_COLS}:
        raise HTTPException(400, "this column is filled by the agent")
    if body.row < 0 or body.row > 5000:
        raise HTTPException(400, "row out of range")
    value = body.value[:2000]
    if value.startswith("="):
        value = shift_formula_rows(value, 1)
    open_sheet(settings).write(body.row + 2, {col: value})
    _invalidate()
    started = False
    if col.lower() in {c.lower() for c in INPUT_COLS} and value.strip():
        _run_soon("typed-row")
        started = True
    return {"saved": True, "sheet_row": body.row + 2, "run_started": started}


class ColumnRequest(BaseModel):
    name: str


@app.post("/api/columns")
def add_column(body: ColumnRequest):
    """Add a column; the agent fills it for every company from the column's name."""
    name = " ".join(body.name.split())[:60]
    if not name:
        raise HTTPException(400, "give the column a name")
    open_sheet(settings).add_column(name)
    _invalidate()
    _run_in_background("new-column")
    return {"added": name, "run_started": True}


@app.post("/api/upload")
async def upload_image(file: UploadFile = File(...)):
    """Upload a photo or screenshot; Gemini reads the companies in it into new rows, then the agent fills the rest."""
    from app.judge import extract_rows_from_image
    if file.content_type not in ("image/png", "image/jpeg", "image/webp", "image/heic"):
        raise HTTPException(400, "upload a PNG, JPG or WebP image")
    data = await file.read()
    if len(data) > 6 * 1024 * 1024:
        raise HTTPException(400, "image is over 6 MB")
    sheet = open_sheet(settings)
    head = sheet.read_table()[0]
    columns = INPUT_COLS + custom_columns(head)
    try:
        rows = extract_rows_from_image(data, file.content_type, columns, settings)
    except Exception as exc:
        raise HTTPException(502, f"could not read the image: {str(exc)[:200]}") from exc
    for r in rows:
        sheet.add_company(r.get("Company", ""), r.get("Website", ""), r.get("Notes", ""),
                          {k: v for k, v in r.items() if k not in INPUT_COLS and v})
    _invalidate()
    if rows:
        _run_in_background("image-upload")
    return {"added": len(rows), "companies": [r.get("Company") for r in rows]}


@app.get("/api/panel/{key}", response_class=HTMLResponse)
def panel(key: str):
    from app.dashboard import _detail
    with Session() as s:
        c = s.scalar(select(Company).where(Company.key == key))
        if not c:
            return HTMLResponse('<p class="why">This company hasn\'t been looked at yet.</p>')
        row = _verdict_dict(c)
    return HTMLResponse(_detail(row, get_company(key)))


@app.get("/", response_class=HTMLResponse)
def home():
    from app.workbook import render_workbook
    sheet_url = (f"https://docs.google.com/spreadsheets/d/{settings.sheet_id}/edit"
                 if settings.sheet_id else None)
    return render_workbook(sheet_url, settings)


@app.get("/file/{fid}", response_class=HTMLResponse)
def file_page(fid: str):
    from app.book import render_book
    with Session() as s:
        files_mod._get(s, fid)       # 404 for a file that doesn't exist
    return HTMLResponse(render_book(fid))


@app.get("/runs", response_class=HTMLResponse)
def runs_page():
    from app.dashboard import render
    return render(list_companies(), list_runs(20), None, settings, None, tab="runs")
