"""Web app: a small dashboard, a JSON API, and the scheduler that keeps the pipeline running."""
from __future__ import annotations

import hmac
import logging
import threading
import time
from contextlib import asynccontextmanager
from html import escape as html_escape
from pathlib import Path
from urllib.parse import quote

from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import desc, select

import app.judge as judge_mod
from app import auth
from app import files as files_mod
from app.ask import answer as scout_answer
from app.config import get_settings
from app.db import Company, Run, Workbook, best_verdict, clear_interrupted, company_key, session_factory
from app.pipeline import FIT_LABELS, run_once
from app.sheets import (
    HEADERS,
    INPUT_COLS,
    OUTPUT_COLS,
    NotebookSheet,
    custom_columns,
    open_sheet,
    shift_formula_rows,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")
settings = get_settings()
Session = session_factory(settings.database_url)
_last_public_trigger: dict[str, float] = {}
COOLDOWN_SECONDS = 60


_debounce: dict = {}


def sheet_for(nb_id: str):
    """The owner's notebook is the Google Sheet; every other notebook keeps its table in the database."""
    return open_sheet(settings) if nb_id == files_mod.MAIN_ID else NotebookSheet(Session, nb_id)


MAIN_NB = "main"


def _run_soon(trigger: str, nb_id: str = "main", delay: float = 6.0) -> None:
    """Typing fires many saves; wait until the person pauses (so the website typed after the name is used)."""
    if _debounce.get(nb_id):
        _debounce[nb_id].cancel()
    t = threading.Timer(delay, lambda: _run_in_background(trigger, nb_id=nb_id))
    t.daemon = True
    _debounce[nb_id] = t
    t.start()


def _run_in_background(trigger: str, force: list[str] | None = None, nb_id: str = "main") -> None:
    if nb_id != MAIN_NB:
        return   # only the owner's Company research notebook runs the agent
    def go():
        # If another run is going, wait for it and then run, so a row added mid-run is not left for later.
        for _ in range(120):
            try:
                out = run_once(settings, trigger=trigger, force=force, sheet=sheet_for(nb_id), owner=nb_id)
            except Exception:
                log.exception("run crashed")
                return
            if out.get("status") != "skipped":
                log.info("run finished: %s", out)
                _invalidate(nb_id)
                return
            time.sleep(5)
    threading.Thread(target=go, daemon=True).start()


SAMPLE = [("Razorpay", "razorpay.com", "Payments company in Bengaluru"),
          ("Delhivery", "delhivery.com", "Logistics, lots of warehouse work"),
          ("Freshworks", "freshworks.com", "SaaS for support teams")]


def new_notebook(me) -> None:
    """Every account gets its own Company research notebook. Accounts other than the owner start
    with a few sample companies, so they can watch the agent fill the rows right away."""
    if not me.is_owner:
        return            # only the owner has a Company research notebook; new accounts start blank
    nb_id = files_mod.own_notebook_id(me)
    with Session() as s:
        if s.get(Workbook, nb_id) is not None:
            return
        table = None if me.is_owner else [list(HEADERS)] + [[c, w, n] + [""] * (len(HEADERS) - 3) for c, w, n in SAMPLE]
        s.add(Workbook(id=nb_id, kind="main", name=files_mod.MAIN_NAME, sheets=[], owner=me.id,
                       link_access="restricted", agent_table=table))
        s.commit()


def _on_new_user(uid: int, is_owner: bool) -> None:
    with Session() as s:
        from app.db import User
        u = s.get(User, uid)
        new_notebook(auth.Me(u, is_owner))


class NB:
    def __init__(self, nb_id: str, role: str):
        self.id, self.role = nb_id, role

    @property
    def sheet(self):
        return sheet_for(self.id)


def notebook(request: Request, need: str = "view") -> NB:
    """The notebook a request is about (?nb=, or the signed-in account's own) and what it may do there."""
    with Session() as s:
        wb, role = files_mod.open_file(s, request, "main", need)
        if wb.kind != "main":
            raise HTTPException(404, "That isn't a Company research notebook")
        return NB(wb.id, role)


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


app = FastAPI(title="PastelElectric: company intelligence agent", lifespan=lifespan)
app.include_router(auth.setup(Session, settings, _on_new_user))
app.include_router(files_mod.setup(Session, lambda nb_id: table_for(nb_id), new_notebook))

@app.exception_handler(HTTPException)
async def page_errors(request: Request, exc: HTTPException):
    """APIs get JSON. A page that needs sign-in goes to the sign-in page; any other page error gets a plain page."""
    path = request.url.path
    if path.startswith("/api/") or request.method != "GET":
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))
    if exc.status_code == 401:
        nxt = path + ("?" + request.url.query if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(nxt, safe=""), status_code=303)
    from app.workbook import CSS
    msg = html_escape(str(exc.detail))
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PastelElectric</title><style>{CSS} body{{overflow:auto}} .msg{{max-width:520px;margin:12vh auto;padding:0 20px}}
.msg h1{{font:700 26px Bricolage,Instrument,sans-serif}} .msg a{{color:var(--brandpurple);font-weight:600}}</style>
<script>(function(){{var t=localStorage.getItem('pe-theme');if(t)document.documentElement.dataset.theme=t;}})();</script></head>
<body><div class="msg"><img src="/static/scout/dark-read.png" alt="" style="height:120px"><h1>Scout couldn't open this</h1><p>{msg}</p>
<p><a href="/">Go to your home page</a></p></div></body></html>""", status_code=exc.status_code)


# Pages and APIs need a signed-in account. A shared link (?nb= or /file/<id>) may be opened without one
# when its owner chose "anyone with the link"; those routes check the file's access themselves.
_OPEN_PATHS = ("/login", "/logout", "/api/auth/", "/static/", "/health", "/favicon")
# The scheduled GitHub workflow has no account: it starts a run and reads the run list with the RUN_TOKEN.
_TOKEN_PATHS = ("/api/run", "/api/runs")


def _token_check(authorization: str | None) -> bool:
    """True when the request carries the right RUN_TOKEN, False when it carries none.
    A wrong token is refused outright, so it never falls through to the signed-in checks."""
    if not authorization:
        return False
    if settings.run_token and hmac.compare_digest(authorization, f"Bearer {settings.run_token}"):
        return True
    raise HTTPException(401, "wrong run token")


@app.middleware("http")
async def need_sign_in(request: Request, call_next):
    path = request.url.path
    if path.startswith(_OPEN_PATHS):
        return await call_next(request)
    if path in _TOKEN_PATHS and request.headers.get("authorization"):
        return await call_next(request)            # the scheduled GitHub workflow, checked by its token
    me = auth.current_user(request)
    link = "nb" in request.query_params or path.startswith(("/file/", "/api/files/"))
    if me is None and not link:
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Sign in first"}, status_code=401)
        nxt = path + ("?" + request.url.query if request.url.query else "")
        return RedirectResponse("/login?next=" + quote(nxt, safe=""), status_code=303)
    return await call_next(request)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")


def _verdict_dict(c: Company) -> dict:
    v = best_verdict(c)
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


def _keys(nb_id: str) -> set[str]:
    return {r["key"] for r in table_for(nb_id)["rows"] if r.get("key")}


@app.get("/api/companies")
def list_companies(request: Request, fit: str | None = None):
    nb = notebook(request)
    keys = _keys(nb.id)
    with Session() as s:
        cs = s.scalars(select(Company).where(Company.key.in_(keys)).order_by(desc(Company.updated_at))).all() if keys else []
        rows = [_verdict_dict(c) for c in cs]
    if fit:
        rows = [r for r in rows if r.get("verdict", {}).get("fit") == fit]
    return rows


def _company_detail(key: str) -> dict | None:
    with Session() as s:
        c = s.scalar(select(Company).where(Company.key == key))
        if not c:
            return None
        out = _verdict_dict(c)
        out["signals"] = [{"source": x.source, "ok": bool(x.ok), "error": x.error, "data": x.data,
                           "fetched_at": x.fetched_at.isoformat() + "Z"} for x in c.signals]
        out["history"] = [{"fit": v.fit, "confidence": v.confidence, "judge": v.judge,
                           "made_at": v.created_at.isoformat() + "Z"} for v in c.verdicts]
    return out


@app.get("/api/companies/{name}")
def get_company(name: str, request: Request):
    nb = notebook(request)
    key = company_key(name)
    out = _company_detail(key) if key in _keys(nb.id) else None
    if not out:
        raise HTTPException(404, "not found; add it to the notebook first")
    return out


@app.get("/api/runs")
def list_runs(request: Request, limit: int = 10, authorization: str | None = Header(default=None)):
    nb_id = files_mod.MAIN_ID if _token_check(authorization) else notebook(request).id
    with Session() as s:
        q = select(Run).order_by(desc(Run.id)).limit(min(limit, 50))
        q = q.where((Run.owner == nb_id) | Run.owner.is_(None)) if nb_id == files_mod.MAIN_ID else q.where(Run.owner == nb_id)
        runs = s.scalars(q).all()
        return [{"id": r.id, "trigger": r.trigger, "status": r.status,
                 "started_at": r.started_at.isoformat() + "Z",
                 "finished_at": r.finished_at.isoformat() + "Z" if r.finished_at else None,
                 "summary": r.summary} for r in runs]


class RunRequest(BaseModel):
    companies: list[str] | None = None
    trigger: str | None = None


@app.post("/api/run")
def trigger_run(request: Request, body: RunRequest | None = None, authorization: str | None = Header(default=None)):
    """Start a run now. With the RUN_TOKEN (the scheduled GitHub workflow) it runs the Google Sheet notebook;
    otherwise it runs the notebook the person can edit, at most once a minute per notebook."""
    authed = _token_check(authorization)
    nb_id = files_mod.MAIN_ID if authed else notebook(request, "edit").id
    now = time.time()
    if not authed:
        if now - _last_public_trigger.get(nb_id, 0.0) < COOLDOWN_SECONDS:
            raise HTTPException(429, "a run was started less than a minute ago; try again shortly")
        _last_public_trigger[nb_id] = now
    trig = (body.trigger if body and body.trigger and authed else None) or ("api-token" if authed else "api")
    companies = body.companies if body else None
    if not authed and not companies:
        companies = ["*"]      # the Run agent button checks every row again; scheduled runs only fill empty ones
    _run_in_background(trig, companies, nb_id=nb_id)
    return {"started": True, "trigger": trig, "check": "/api/runs"}


class AddRequest(BaseModel):
    company: str
    website: str | None = ""


@app.post("/api/add")
def add_company(body: AddRequest, request: Request):
    nb = notebook(request, "edit")
    name = body.company.strip()
    if not name or len(name) > 120:
        raise HTTPException(400, "give a company name")
    try:
        nb.sheet.add_company(name, (body.website or "").strip()[:300])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _invalidate(nb.id)
    _run_in_background("added-row", nb_id=nb.id)
    return {"added": name, "key": company_key(name), "note": "added to the notebook; a run has started"}


_table_cache: dict = {}


def _invalidate(nb_id: str = "main"):
    _table_cache.pop(nb_id, None)


class AskRequest(BaseModel):
    question: str
    file_id: str | None = None   # ask about one sheet of a saved file instead of the Companies sheet
    sheet: int = 0


_ask_times: list[float] = []


@app.post("/api/ask")
def ask_scout(body: AskRequest, request: Request):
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
        _, sheets = files_mod._all_sheets(request, body.file_id)
        cells = sheets[body.sheet]["cells"] if 0 <= body.sheet < len(sheets) else []
        headers = cells[0] if cells else []
        table = {"headers": headers, "rows": [{"cells": r} for r in cells[1:]]}
    else:
        table = table_for(notebook(request).id)
    text, source = scout_answer(q, table["headers"], table["rows"], settings)
    return {"answer": text, "source": source}


@app.get("/api/table")
def get_table(request: Request):
    """A notebook's Companies sheet as the page's grid shows it, with what the viewer may do."""
    nb = notebook(request)
    data = dict(table_for(nb.id))
    data["access"], data["notebook"] = nb.role, nb.id
    data["google_sheet"] = nb.id == files_mod.MAIN_ID
    return data


def table_for(nb_id: str) -> dict:
    """The sheet's headers, every row (row numbers kept), and the agent's status."""
    now = time.time()
    hit = _table_cache.get(nb_id)
    if hit and now - hit[0] < 2.5:
        return hit[1]
    values = sheet_for(nb_id).read_table(formulas=True)
    head = values[0] if values else list(HEADERS)
    try:
        ci = [h.strip().lower() for h in head].index("company")
    except ValueError:
        ci = 0
    names = [company_key(str(r[ci]).strip()) for r in values[1:] if ci < len(r) and str(r[ci]).strip()]
    with Session() as s:
        status = {c.key: c.status for c in s.scalars(select(Company).where(Company.key.in_(names))).all()} if names else {}
    rows = []
    for raw in values[1:]:
        cells = [shift_formula_rows(str(x), -1) if str(x).startswith("=") else str(x) for x in raw]
        cells += [""] * (len(head) - len(cells))
        name = cells[ci].strip() if ci < len(cells) else ""
        rows.append({"cells": cells[:len(head)], "status": status.get(company_key(name)) if name else None,
                     "key": company_key(name) if name else None})
    while rows and not any(c.strip() for c in rows[-1]["cells"]):
        rows.pop()
    with Session() as s:
        last = s.scalar(select(Run).where(Run.owner == nb_id).order_by(desc(Run.id)).limit(1))
        running = bool(last and last.status == "running")
    data = {"headers": head, "rows": rows, "input_columns": INPUT_COLS, "agent_columns": OUTPUT_COLS,
            "custom_columns": custom_columns(head), "running": running}
    _table_cache[nb_id] = (now, data)
    return data


class CellRequest(BaseModel):
    row: int            # grid row, 0-based (Sheet row = row + 2)
    column: str
    value: str = ""


@app.post("/api/cell")
def set_cell(body: CellRequest, request: Request):
    """A person typed in a cell on the page. Their columns go to the sheet; the agent's columns are read-only."""
    nb = notebook(request, "edit")
    col = body.column.strip()
    if col.lower() in {c.lower() for c in OUTPUT_COLS}:
        raise HTTPException(400, "this column is filled by the agent")
    if body.row < 0 or body.row > 5000:
        raise HTTPException(400, "row out of range")
    value = body.value[:2000]
    if value.startswith("="):
        value = shift_formula_rows(value, 1)
    try:
        nb.sheet.write(body.row + 2, {col: value})
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    _invalidate(nb.id)
    started = False
    if col.lower() in {c.lower() for c in INPUT_COLS} and value.strip():
        _run_soon("typed-row", nb.id)
        started = True
    return {"saved": True, "sheet_row": body.row + 2, "run_started": started}


class ColumnRequest(BaseModel):
    name: str


@app.post("/api/columns")
def add_column(body: ColumnRequest, request: Request):
    """Add a column; the agent fills it for every company from the column's name."""
    nb = notebook(request, "edit")
    name = " ".join(body.name.split())[:60]
    if not name:
        raise HTTPException(400, "give the column a name")
    nb.sheet.add_column(name)
    _invalidate(nb.id)
    _run_in_background("new-column", nb_id=nb.id)
    return {"added": name, "run_started": True}


@app.post("/api/upload")
async def upload_image(request: Request, file: UploadFile = File(...)):
    """Upload a photo or screenshot; Gemini reads the companies in it into new rows, then the agent fills the rest."""
    from app.judge import extract_rows_from_image
    nb = notebook(request, "edit")
    if file.content_type not in ("image/png", "image/jpeg", "image/webp", "image/heic"):
        raise HTTPException(400, "upload a PNG, JPG or WebP image")
    data = await file.read()
    if len(data) > 6 * 1024 * 1024:
        raise HTTPException(400, "image is over 6 MB")
    sheet = nb.sheet
    head = sheet.read_table()[0]
    columns = INPUT_COLS + custom_columns(head)
    try:
        rows = extract_rows_from_image(data, file.content_type, columns, settings)
    except Exception as exc:
        raise HTTPException(502, f"could not read the image: {str(exc)[:200]}") from exc
    added = []
    for r in rows:
        try:
            sheet.add_company(r.get("Company", ""), r.get("Website", ""), r.get("Notes", ""),
                              {k: v for k, v in r.items() if k not in INPUT_COLS and v})
            added.append(r.get("Company"))
        except ValueError:
            break
    _invalidate(nb.id)
    if added:
        _run_in_background("image-upload", nb_id=nb.id)
    return {"added": len(added), "companies": added}


@app.get("/api/panel/{key}", response_class=HTMLResponse)
def panel(key: str, request: Request):
    from app.dashboard import _detail
    nb = notebook(request)
    if key not in _keys(nb.id):
        return HTMLResponse('<p class="why">This company isn\'t in this notebook.</p>')
    with Session() as s:
        c = s.scalar(select(Company).where(Company.key == key))
        if not c:
            return HTMLResponse('<p class="why">This company hasn\'t been looked at yet.</p>')
        row = _verdict_dict(c)
    return HTMLResponse(_detail(row, _company_detail(key)))


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    if request.query_params:                      # old links like /?c=Razorpay open the Companies sheet
        return RedirectResponse("/companies?" + str(request.query_params), status_code=307)
    from app.home import render_home
    return HTMLResponse(render_home(auth.current_user(request)))


@app.get("/companies", response_class=HTMLResponse)
def companies_page(request: Request):
    from app.workbook import render_workbook
    nb = notebook(request)
    sheet_url = (f"https://docs.google.com/spreadsheets/d/{settings.sheet_id}/edit"
                 if settings.sheet_id and nb.id == files_mod.MAIN_ID and nb.role == "owner" else None)
    return render_workbook(sheet_url, settings)


@app.get("/file/{fid}", response_class=HTMLResponse)
def file_page(fid: str, request: Request):
    from app.book import render_book
    with Session() as s:
        files_mod.open_file(s, request, fid)       # 404 or sign-in for a file this person can't open
    return HTMLResponse(render_book(fid))


@app.get("/runs", response_class=HTMLResponse)
def runs_page(request: Request):
    from app.book import render_runs
    notebook(request)
    return HTMLResponse(render_runs())
