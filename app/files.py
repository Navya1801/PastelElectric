"""Files and sheets, like Google Sheets: make a new file, name it, add sheet tabs, open saved files,
make a copy and download as Excel or CSV. Files are kept in the database, so they last across restarts.

"main" is the Company research file: its first sheet is the agent's Companies sheet (the Google Sheet),
and any sheets added next to it are kept here.
"""
from __future__ import annotations

import csv
import io
import json
import secrets
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import desc, func, select

from app.db import Workbook

MAIN_ID = "main"
MAIN_NAME = "Company research"
MAX_FILES = 300
MAX_SHEETS = 20
MAX_ROWS = 2000
MAX_COLS = 60
MAX_CELL = 5000
MAX_BYTES = 2_000_000
_created: list[float] = []

router = APIRouter()
_session = None
_companies_table = None


def setup(session_factory, companies_table) -> APIRouter:
    """companies_table() returns the Companies sheet as {headers, rows:[{cells}]}."""
    global _session, _companies_table
    _session, _companies_table = session_factory, companies_table
    return router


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


def _companies_sheet() -> dict:
    t = _companies_table()
    return {"name": "Companies", "cells": [list(t["headers"])] + [list(r["cells"]) for r in t["rows"]], "widths": []}


def _iso(dt) -> str | None:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def _get(s, fid: str, create_main: bool = True) -> Workbook:
    wb = s.get(Workbook, fid)
    if wb is None and fid == MAIN_ID and create_main:
        wb = Workbook(id=MAIN_ID, kind="main", name=MAIN_NAME, sheets=[])
        s.add(wb)
        s.commit()
    if wb is None:
        raise HTTPException(404, "That file doesn't exist any more")
    return wb


def _out(wb: Workbook, full: bool = True) -> dict:
    d = {"id": wb.id, "kind": wb.kind, "name": wb.name, "updated_at": _iso(wb.updated_at),
         "sheet_count": len(wb.sheets or []) + (1 if wb.kind == "main" else 0)}
    if full:
        d["sheets"] = wb.sheets or []
    return d


class NewFile(BaseModel):
    name: str = ""


class SaveFile(BaseModel):
    name: str | None = None
    sheets: list | None = None


@router.get("/api/files")
def list_files():
    with _session() as s:
        main = _get(s, MAIN_ID)
        files = s.scalars(select(Workbook).where(Workbook.kind == "file")
                          .order_by(desc(Workbook.updated_at)).limit(MAX_FILES)).all()
        return [_out(main, False)] + [_out(f, False) for f in files]


@router.post("/api/files")
def new_file(body: NewFile):
    now = time.time()
    _created[:] = [t for t in _created if now - t < 3600]
    if len(_created) >= 40:
        raise HTTPException(429, "Lots of new files this hour; try again a little later")
    with _session() as s:
        if (s.scalar(select(func.count()).select_from(Workbook)) or 0) >= MAX_FILES:
            raise HTTPException(400, "There are too many files; delete one first")
        name = (body.name or "").strip()[:120] or "Untitled spreadsheet"
        wb = Workbook(id=secrets.token_urlsafe(9), kind="file", name=name, sheets=[blank_sheet()])
        s.add(wb)
        s.commit()
        _created.append(now)
        return _out(wb)


@router.get("/api/files/{fid}")
def get_file(fid: str):
    with _session() as s:
        return _out(_get(s, fid))


@router.put("/api/files/{fid}")
def save_file(fid: str, body: SaveFile):
    with _session() as s:
        wb = _get(s, fid)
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
        return _out(wb, False)


@router.post("/api/files/{fid}/copy")
def copy_file(fid: str):
    with _session() as s:
        wb = _get(s, fid)
        name, sheets = wb.name, [dict(x) for x in (wb.sheets or [])]
        if wb.kind == "main":
            sheets = [_companies_sheet()] + sheets
    return new_file_with(f"Copy of {name}"[:120], sheets)


def new_file_with(name: str, sheets: list) -> dict:
    d = new_file(NewFile(name=name))
    return save_file(d["id"], SaveFile(sheets=sheets)) | {"id": d["id"]}


@router.delete("/api/files/{fid}")
def delete_file(fid: str):
    if fid == MAIN_ID:
        raise HTTPException(400, "The Company research file can't be deleted")
    with _session() as s:
        wb = _get(s, fid, create_main=False)
        s.delete(wb)
        s.commit()
    return {"deleted": fid}


def _all_sheets(fid: str) -> tuple[str, list[dict]]:
    with _session() as s:
        wb = _get(s, fid)
        name, sheets = wb.name, list(wb.sheets or [])
    if fid == MAIN_ID:
        sheets = [_companies_sheet()] + sheets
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
def export_xlsx(fid: str):
    from openpyxl import Workbook as XL
    from openpyxl.utils import get_column_letter
    name, sheets = _all_sheets(fid)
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
def export_csv(fid: str, sheet: int = 0):
    """One sheet as CSV, exactly as typed (formulas included). The page's own CSV download
    gives worked-out values instead."""
    name, sheets = _all_sheets(fid)
    if not 0 <= sheet < len(sheets):
        raise HTTPException(404, "no such sheet")
    buf = io.StringIO()
    w = csv.writer(buf)
    for r in sheets[sheet]["cells"]:
        w.writerow([("'" + v) if str(v)[:1] in "=+-@" and _number(str(v)) is None else v for v in r])
    fname = _safe_name(f"{name} {sheets[sheet]['name']}")
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{fname}.csv"'})
