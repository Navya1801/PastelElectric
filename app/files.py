"""Files and sheets, like Google Sheets: make a new file, name it, add sheet tabs, open saved files,
make a copy, share it, and download as Excel or CSV. Files live in the database and are private to
the account that made them, unless that account shares them by email or by link.

Every account has one notebook (kind "main"): its first sheet is the agent's Companies sheet and
any sheets added next to it are kept with it. The owner's notebook, id "main", is the Google Sheet one;
everyone else's notebook keeps its Companies table in the database.
"""
from __future__ import annotations

import csv
import io
import json
import secrets
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import desc, func, select

from app import auth
from app.db import Share, User, Workbook

MAIN_ID = "main"
MAIN_NAME = "Company research"
MAX_FILES = 300            # per account
MAX_SHEETS = 20
MAX_ROWS = 2000
MAX_COLS = 60
MAX_CELL = 5000
MAX_BYTES = 2_000_000
MAX_SHARES = 30
ROLES = {"view": 1, "edit": 2, "owner": 3}
_created: dict[int, list[float]] = {}

router = APIRouter()
_cfg: dict = {}


def setup(session_factory, table_for, new_notebook) -> APIRouter:
    """table_for(notebook_id) gives a notebook's Companies sheet as {headers, rows:[{cells}]};
    new_notebook(user) makes an account's notebook the first time it is needed."""
    _cfg.update(Session=session_factory, table_for=table_for, new_notebook=new_notebook)
    return router


def own_notebook_id(me) -> str:
    return MAIN_ID if me.is_owner else f"nb-{me.id}"


def blank_sheet(name: str = "Sheet1") -> dict:
    return {"name": name, "cells": [], "widths": []}


def clean_sheets(sheets: list) -> list[dict]:
    if not isinstance(sheets, list) or len(sheets) > MAX_SHEETS:
        raise HTTPException(400, f"a file can have up to {MAX_SHEETS} sheets")
    out, names = [], set()
    for i, sh in enumerate(sheets):
        if not isinstance(sh, dict):
            raise HTTPException(400, "bad sheet")
        name = str(sh.get("name") or f"Sheet{i + 1}").strip()[:60] or f"Sheet{i + 1}"
        base, n = name, 2
        while name.lower() in names:
            name, n = f"{base} ({n})", n + 1
        names.add(name.lower())
        cells = sh.get("cells") or []
        if not isinstance(cells, list) or len(cells) > MAX_ROWS:
            raise HTTPException(400, f"a sheet can have up to {MAX_ROWS} rows")
        rows = []
        for r in cells:
            r = r if isinstance(r, list) else []
            if len(r) > MAX_COLS:
                raise HTTPException(400, f"a sheet can have up to {MAX_COLS} columns")
            rows.append(["" if v is None else str(v)[:MAX_CELL] for v in r])
        while rows and not any(v.strip() for v in rows[-1]):      # drop empty rows at the end
            rows.pop()
        width = max((max((j + 1 for j, v in enumerate(r) if v.strip()), default=0) for r in rows), default=0)
        rows = [r[:width] + [""] * (width - len(r[:width])) for r in rows]
        widths = [int(w) for w in (sh.get("widths") or [])[:MAX_COLS] if str(w).isdigit() and 20 <= int(w) <= 800]
        out.append({"name": name, "cells": rows, "widths": widths})
    return out




def _companies_sheet(nb_id: str) -> dict:
    t = _cfg["table_for"](nb_id)
    return {"name": "Companies", "cells": [list(t["headers"])] + [list(r["cells"]) for r in t["rows"]], "widths": []}


def _iso(dt) -> str | None:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def role_for(s, wb: Workbook, me) -> str | None:
    """owner, edit, view or None, like Google Sheets: the owner, people it was shared with, or anyone with the link."""
    if me is not None and wb.owner == me.id:
        return "owner"
    best = None
    if me is not None:
        sh = s.scalar(select(Share).where(Share.file_id == wb.id, Share.email == me.email))
        best = sh.role if sh else None
    link = wb.link_access if wb.link_access in ("view", "edit") else None
    if link and (best is None or ROLES[link] > ROLES[best]):
        best = link
    return best


def resolve_id(request: Request, fid: str) -> str:
    """"main" means the notebook in ?nb=, or else the signed-in account's own notebook."""
    if fid != MAIN_ID:
        return fid
    nb = request.query_params.get("nb")
    if nb:
        return nb
    return own_notebook_id(auth.require_user(request))


def open_file(s, request: Request, fid: str, need: str = "view") -> tuple[Workbook, str]:
    me = auth.current_user(request)
    fid = resolve_id(request, fid)
    wb = s.get(Workbook, fid)
    if wb is None and me is not None and fid == own_notebook_id(me):
        _cfg["new_notebook"](me)
        wb = s.get(Workbook, fid)
    role = role_for(s, wb, me) if wb is not None else None
    if role is None and wb is None and me is not None and fid == own_notebook_id(me) and not me.is_owner:
        raise HTTPException(404, "You don't have a Company research notebook. You can make your own files from the home page.")
    if role is None:
        if me is None:
            raise HTTPException(401, "Sign in to open this file")
        raise HTTPException(404, "You don't have access to this file, or it doesn't exist any more")
    if ROLES[role] < ROLES[need]:
        raise HTTPException(403, "You can view this file but not change it" if role == "view" else "Only the owner can do that")
    return wb, role


def _owner_email(s, wb: Workbook) -> str | None:
    return s.scalar(select(User.email).where(User.id == wb.owner)) if wb.owner else None


def _out(wb: Workbook, full: bool = True, role: str = "owner", owner_email: str | None = None) -> dict:
    d = {"id": wb.id, "kind": wb.kind, "name": wb.name, "updated_at": _iso(wb.updated_at),
         "sheet_count": len(wb.sheets or []) + (1 if wb.kind == "main" else 0), "access": role,
         "link_access": wb.link_access or "restricted", "agent": wb.kind == "main",
         "google_sheet": wb.id == MAIN_ID}
    if owner_email:
        d["owner_email"] = owner_email
    if full:
        d["sheets"] = wb.sheets or []
    return d


class NewFile(BaseModel):
    name: str = ""
    template: str = ""


class SaveFile(BaseModel):
    name: str | None = None
    sheets: list | None = None


def _rows(*rows):
    return [list(r) for r in rows]


TEMPLATES = {
    "lead-list": ("Lead list", [110 + 50, 150, 120, 120, 130, 180], _rows(
        ("Company", "Website", "Contact", "Stage", "Deal size (Rs)", "Next step"),
        ("Northwind Foods", "northwind.example", "Asha", "Contacted", "45000", "Send pricing"),
        ("Blue Pine Studio", "bluepine.example", "Kabir", "Demo booked", "80000", "Prepare demo"),
        ("Lotus Logistics", "lotus.example", "Meera", "New", "120000", "First call"),
        ("", "", "", "Total", "=SUM(E2:E4)", ""),
        ("", "", "", "Demos booked", '=COUNTIF(D2:D4,"Demo booked")', ""))),
    "monthly-budget": ("Monthly budget", [170, 120, 120, 120], _rows(
        ("Category", "Planned (Rs)", "Actual (Rs)", "Left (Rs)"),
        ("Rent", "15000", "15000", "=B2-C2"),
        ("Food", "6000", "6800", "=B3-C3"),
        ("Travel", "2500", "1900", "=B4-C4"),
        ("Phone and internet", "800", "800", "=B5-C5"),
        ("Fun", "2000", "1200", "=B6-C6"),
        ("Total", "=SUM(B2:B6)", "=SUM(C2:C6)", "=SUM(D2:D6)"))),
    "trip-budget": ("Trip budget", [160, 120, 120], _rows(
        ("Item", "Cost (Rs)", "Paid by"),
        ("Train tickets", "3200", ""), ("Stay, 3 nights", "7500", ""), ("Food", "4000", ""),
        ("Local travel", "1500", ""), ("Total", "=SUM(B2:B5)", ""),
        ("Per person (4)", "=B6/4", ""))),
    "weekly-planner": ("Weekly planner", [110, 220, 220, 90], _rows(
        ("Day", "Top task", "Also", "Done?"),
        ("Monday", "", "", ""), ("Tuesday", "", "", ""), ("Wednesday", "", "", ""), ("Thursday", "", "", ""),
        ("Friday", "", "", ""), ("Saturday", "", "", ""), ("Sunday", "", "", ""),
        ("Tasks done", '=COUNTIF(D2:D8,"yes")', "", ""))),
}


@router.get("/api/files")
def list_files(request: Request):
    """The signed-in account's own files, its notebook first."""
    me = auth.require_user(request)
    nb_id = own_notebook_id(me)
    with _cfg["Session"]() as s:
        main = s.get(Workbook, nb_id)
        if main is None:
            _cfg["new_notebook"](me)
            main = s.get(Workbook, nb_id)
        files = s.scalars(select(Workbook).where(Workbook.kind == "file", Workbook.owner == me.id)
                          .order_by(desc(Workbook.updated_at)).limit(MAX_FILES)).all()
        return ([_out(main, False)] if main is not None else []) + [_out(f, False) for f in files]


@router.get("/api/files-shared")
def shared_with_me(request: Request):
    me = auth.require_user(request)
    with _cfg["Session"]() as s:
        out = []
        for sh in s.scalars(select(Share).where(Share.email == me.email)).all():
            wb = s.get(Workbook, sh.file_id)
            if wb is not None and wb.owner != me.id:
                out.append(_out(wb, False, sh.role, _owner_email(s, wb)))
        out.sort(key=lambda f: f["updated_at"] or "", reverse=True)
        return out


@router.post("/api/files")
def new_file(body: NewFile, request: Request):
    me = auth.require_user(request)
    return _make_file(me, body.name, body.template)


def _make_file(me, name: str, template: str = "", sheets: list | None = None) -> dict:
    now = time.time()
    made = _created.setdefault(me.id, [])
    made[:] = [t for t in made if now - t < 3600]
    if len(made) >= 40:
        raise HTTPException(429, "Lots of new files this hour; try again a little later")
    tpl = TEMPLATES.get(template) if template else None
    if template and not tpl:
        raise HTTPException(400, "There's no template with that name")
    with _cfg["Session"]() as s:
        if (s.scalar(select(func.count()).select_from(Workbook).where(Workbook.owner == me.id)) or 0) >= MAX_FILES:
            raise HTTPException(400, "You have too many files; delete one first")
        name = (name or "").strip()[:120] or (tpl[0] if tpl else "Untitled spreadsheet")
        if sheets is None:
            # like Excel: a template opens with its column headers only; the example rows are just the preview
            sheets = [{"name": "Sheet1", "cells": [list(tpl[2][0])], "widths": list(tpl[1])}] if tpl else [blank_sheet()]
        sheets = clean_sheets(sheets) or [blank_sheet()]
        if len(json.dumps(sheets)) > MAX_BYTES:
            raise HTTPException(400, "This file is too big to save")
        wb = Workbook(id=secrets.token_urlsafe(9), kind="file", name=name, sheets=sheets, owner=me.id,
                      link_access="restricted")
        s.add(wb)
        s.commit()
        made.append(now)
        return _out(wb)


@router.get("/api/files/{fid}")
def get_file(fid: str, request: Request):
    with _cfg["Session"]() as s:
        wb, role = open_file(s, request, fid)
        return _out(wb, True, role, _owner_email(s, wb) if role != "owner" else None)


@router.put("/api/files/{fid}")
def save_file(fid: str, body: SaveFile, request: Request):
    with _cfg["Session"]() as s:
        wb, role = open_file(s, request, fid, "edit")
        if body.name is not None and wb.kind == "file":
            wb.name = body.name.strip()[:120] or "Untitled spreadsheet"
        if body.sheets is not None:
            sheets = clean_sheets(body.sheets)
            if wb.kind == "file" and not sheets:
                sheets = [blank_sheet()]
            if len(json.dumps(sheets)) > MAX_BYTES:
                raise HTTPException(400, "This file is too big to save")
            wb.sheets = sheets
        wb.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        s.commit()
        return _out(wb, False, role)


@router.post("/api/files/{fid}/copy")
def copy_file(fid: str, request: Request):
    me = auth.require_user(request)
    with _cfg["Session"]() as s:
        wb, _ = open_file(s, request, fid)
        name, sheets, kind, wid = wb.name, [dict(x) for x in (wb.sheets or [])], wb.kind, wb.id
    if kind == "main":
        sheets = [_companies_sheet(wid)] + sheets
    return _make_file(me, f"Copy of {name}"[:120], sheets=sheets)


@router.delete("/api/files/{fid}")
def delete_file(fid: str, request: Request):
    with _cfg["Session"]() as s:
        wb, _ = open_file(s, request, fid, "owner")
        if wb.kind == "main":
            raise HTTPException(400, "The Company research notebook can't be deleted")
        for sh in s.scalars(select(Share).where(Share.file_id == wb.id)).all():
            s.delete(sh)
        s.delete(wb)
        s.commit()
    return {"deleted": fid}


# --- sharing, like Google Sheets ---------------------------------------------------------------

class ShareRequest(BaseModel):
    email: str | None = None
    role: str | None = None          # view | edit | remove
    link_access: str | None = None   # restricted | view | edit


def _sharing(s, wb: Workbook) -> dict:
    people = s.scalars(select(Share).where(Share.file_id == wb.id).order_by(Share.created_at)).all()
    return {"id": wb.id, "name": wb.name, "owner_email": _owner_email(s, wb), "link_access": wb.link_access or "restricted",
            "people": [{"email": p.email, "role": p.role} for p in people],
            "link": ("/companies?nb=" + wb.id) if wb.kind == "main" else ("/file/" + wb.id)}


@router.get("/api/files/{fid}/sharing")
def get_sharing(fid: str, request: Request):
    with _cfg["Session"]() as s:
        wb, _ = open_file(s, request, fid, "owner")
        return _sharing(s, wb)


@router.post("/api/files/{fid}/sharing")
def set_sharing(fid: str, body: ShareRequest, request: Request):
    me = auth.require_user(request)
    with _cfg["Session"]() as s:
        wb, _ = open_file(s, request, fid, "owner")
        if body.link_access is not None:
            if body.link_access not in ("restricted", "view", "edit"):
                raise HTTPException(400, "Pick who can open the link")
            wb.link_access = body.link_access
        if body.email is not None:
            email = body.email.strip().lower()
            if not auth.EMAIL_RE.match(email):
                raise HTTPException(400, "Enter a valid email address")
            if email == me.email:
                raise HTTPException(400, "You already own this file")
            sh = s.scalar(select(Share).where(Share.file_id == wb.id, Share.email == email))
            if body.role == "remove":
                if sh:
                    s.delete(sh)
            elif body.role in ("view", "edit"):
                if sh:
                    sh.role = body.role
                else:
                    n = s.scalar(select(func.count()).select_from(Share).where(Share.file_id == wb.id)) or 0
                    if n >= MAX_SHARES:
                        raise HTTPException(400, f"A file can be shared with up to {MAX_SHARES} people")
                    s.add(Share(file_id=wb.id, email=email, role=body.role))
            else:
                raise HTTPException(400, "Pick Viewer or Editor")
        s.commit()
        return _sharing(s, wb)


def _all_sheets(request: Request, fid: str) -> tuple[str, list[dict]]:
    with _cfg["Session"]() as s:
        wb, _ = open_file(s, request, fid)
        name, sheets, kind, wid = wb.name, list(wb.sheets or []), wb.kind, wb.id
    if kind == "main":
        sheets = [_companies_sheet(wid)] + sheets
    return name, sheets


def _safe_name(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else " " for c in name).strip()
    return "-".join(keep.split())[:60] or "spreadsheet"


def _excel_value(v: str):
    v = str(v)
    if v.startswith("="):
        return v                      # Excel works the formula out itself
    if v.startswith(("+", "-", "@")) and not _number(v):
        return "'" + v                # keep text that looks like a formula as text
    n = _number(v)
    return n if n is not None else v


def _number(v: str):
    try:
        f = float(v.replace(",", "")) if v.strip() and v.strip()[0] in "-+0123456789." else None
    except ValueError:
        return None
    if f is None:
        return None
    return int(f) if f.is_integer() and "." not in v else f


@router.get("/api/files/{fid}/export.xlsx")
def export_xlsx(fid: str, request: Request):
    from openpyxl import Workbook as XL
    from openpyxl.utils import get_column_letter
    name, sheets = _all_sheets(request, fid)
    book = XL()
    book.remove(book.active)
    for sh in sheets or [blank_sheet()]:
        title = "".join(c for c in sh["name"] if c not in '[]:*?/\\')[:31] or "Sheet"
        ws = book.create_sheet(title)
        for r in sh["cells"]:
            ws.append([_excel_value(v) for v in r])
        for i, w in enumerate(sh.get("widths") or []):
            ws.column_dimensions[get_column_letter(i + 1)].width = max(8, round(w / 7))
    buf = io.BytesIO()
    book.save(buf)
    return Response(buf.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{_safe_name(name)}.xlsx"'})


@router.get("/api/files/{fid}/export.csv")
def export_csv(fid: str, request: Request, sheet: int = 0):
    """One sheet as CSV, exactly as typed (formulas included). The page's own CSV download
    gives worked-out values instead."""
    name, sheets = _all_sheets(request, fid)
    if not 0 <= sheet < len(sheets):
        raise HTTPException(404, "no such sheet")
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in sheets[sheet]["cells"]:
        w.writerow([("'" + v) if str(v)[:1] in "=+-@" and _number(str(v)) is None else v for v in r])
    fname = _safe_name(f"{name} {sheets[sheet]['name']}")
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
