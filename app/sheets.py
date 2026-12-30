"""Google Sheet access, authenticated with a Google Cloud service account (no personal login,
no API key in a URL). Share the Sheet with the service account's email as Editor.

Layout (row 1 is the header; the app adds any missing headers itself):
    Company | Website | Notes | Fit | Confidence | Reasoning | Evidence | Follow-up question | Status | Last checked
People fill the first three columns. The app owns the next seven. Any other column a person adds
(for example "Founded" or "CEO") is a custom column: the agent fills it from the column's name.
"""
from __future__ import annotations

import csv
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path

INPUT_COLS = ["Company", "Website", "Notes"]
OUTPUT_COLS = ["Fit", "Confidence", "Reasoning", "Evidence", "Follow-up question", "Status", "Last checked"]
HEADERS = INPUT_COLS + OUTPUT_COLS
KNOWN = {h.lower() for h in HEADERS}


@dataclass
class SheetRow:
    row_number: int     # 1-based, as the Sheet shows it
    company: str
    website: str
    notes: str
    fit: str
    status: str
    extra: dict[str, str] = field(default_factory=dict)   # custom columns: header -> current value


def _col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def custom_columns(head: list[str]) -> list[str]:
    return [h.strip() for h in head if h.strip() and h.strip().lower() not in KNOWN]


def parse_rows(values: list[list[str]]) -> list[SheetRow]:
    if not values:
        return []
    raw_head = values[0]
    head = [h.strip().lower() for h in raw_head]

    def idx(name: str) -> int:
        return head.index(name.lower()) if name.lower() in head else -1

    ci, wi, ni, fi, si = (idx(n) for n in ("Company", "Website", "Notes", "Fit", "Status"))
    customs = [(j, h.strip()) for j, h in enumerate(raw_head) if h.strip() and h.strip().lower() not in KNOWN]
    rows = []
    for i, raw in enumerate(values[1:], start=2):
        def get(j: int, raw: list[str] = raw) -> str:
            return str(raw[j]).strip() if 0 <= j < len(raw) else ""
        if not get(ci):
            continue
        rows.append(SheetRow(i, get(ci), get(wi), get(ni), get(fi), get(si),
                             {name: get(j) for j, name in customs}))
    return rows


def is_formula(value: str) -> bool:
    return isinstance(value, str) and value.startswith("=")


def shift_formula_rows(formula: str, by: int) -> str:
    """The page's grid has no header row, the Sheet does: A1 on the page is A2 in the Sheet."""
    return re.sub(r"(\$?[A-Z]{1,3}\$?)(\d+)", lambda m: f"{m.group(1)}{int(m.group(2)) + by}", formula)


class GoogleSheet:
    def __init__(self, sheet_id: str, tab: str, credentials: str):
        import gspread
        from google.oauth2.service_account import Credentials

        info = json.loads(Path(credentials).read_text()) if os.path.exists(credentials) else json.loads(credentials)
        creds = Credentials.from_service_account_info(
            info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.client = gspread.authorize(creds)
        book = self.client.open_by_key(sheet_id)
        try:
            self.ws = book.worksheet(tab)
        except gspread.WorksheetNotFound:
            self.ws = book.sheet1
        self.service_account_email = info.get("client_email")

    def _headers(self) -> list[str]:
        head = self.ws.row_values(1)
        missing = [h for h in HEADERS if h.lower() not in [x.strip().lower() for x in head]]
        if missing:
            head = head + missing if head else list(HEADERS)
            self.ws.update(range_name="A1", values=[head])
        return head

    def read_table(self, formulas: bool = False) -> list[list[str]]:
        self._headers()
        if formulas:
            return self.ws.get_all_values(value_render_option="FORMULA")
        return self.ws.get_all_values()

    def read_rows(self) -> list[SheetRow]:
        return parse_rows(self.read_table())

    def write(self, row_number: int, values: dict[str, str]) -> None:
        head = [h.strip().lower() for h in self._headers()]
        raw, formulas = [], []
        for name, val in values.items():
            if name.lower() not in head:
                continue
            j = head.index(name.lower()) + 1
            (formulas if is_formula(val) else raw).append(
                {"range": f"{_col_letter(j)}{row_number}", "values": [[val]]})
        if raw:
            self.ws.batch_update(raw, value_input_option="RAW")
        if formulas:
            self.ws.batch_update(formulas, value_input_option="USER_ENTERED")

    def add_column(self, name: str) -> None:
        head = self._headers()
        if name.strip().lower() in [h.strip().lower() for h in head]:
            return
        self.ws.update(range_name=f"{_col_letter(len(head) + 1)}1", values=[[name.strip()]])

    def add_company(self, company: str, website: str = "", notes: str = "", extra: dict | None = None) -> int:
        row_number = len(self.read_table()) + 1
        self.write(row_number, {"Company": company, "Website": website, "Notes": notes, **(extra or {})})
        return row_number

    @property
    def url(self) -> str:
        return self.ws.spreadsheet.url


class CsvSheet:
    """Stand-in for local runs and tests: same interface, backed by a CSV file."""

    url = None

    def __init__(self, path: str):
        self.path = Path(path)
        self.lock = threading.Lock()
        if not self.path.exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._save([list(HEADERS)])

    def _load(self) -> list[list[str]]:
        with self.path.open(newline="", encoding="utf-8") as f:
            return list(csv.reader(f))

    def _save(self, values: list[list[str]]) -> None:
        with self.path.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(values)

    def read_table(self, formulas: bool = False) -> list[list[str]]:
        with self.lock:
            values = self._load()
            head_l = [h.strip().lower() for h in values[0]] if values else []
            missing = [h for h in HEADERS if h.lower() not in head_l]
            if missing:
                if values:
                    values[0] = values[0] + missing
                else:
                    values = [list(HEADERS)]
                self._save(values)
            return values

    def read_rows(self) -> list[SheetRow]:
        return parse_rows(self.read_table())

    def write(self, row_number: int, values: dict[str, str]) -> None:
        with self.lock:
            data = self._load()
            head = [h.lower() for h in data[0]]
            while len(data) < row_number:
                data.append([""] * len(head))
            row = data[row_number - 1]
            row += [""] * (len(head) - len(row))
            for name, val in values.items():
                if name.lower() in head:
                    row[head.index(name.lower())] = val
            data[row_number - 1] = row
            self._save(data)

    def add_column(self, name: str) -> None:
        with self.lock:
            data = self._load()
            if name.strip().lower() not in [h.strip().lower() for h in data[0]]:
                data[0].append(name.strip())
                self._save(data)

    def add_company(self, company: str, website: str = "", notes: str = "", extra: dict | None = None) -> int:
        row_number = len(self.read_table()) + 1
        self.write(row_number, {"Company": company, "Website": website, "Notes": notes, **(extra or {})})
        return row_number


class NotebookSheet(CsvSheet):
    """A notebook's own Companies table, kept in the database: same interface as the Google Sheet."""

    MAX_ROWS = 26          # header + 25 companies, so one account can't use up the free tiers
    _locks: dict = {}

    def __init__(self, session_factory, notebook_id: str):
        self.Session, self.id = session_factory, notebook_id
        self.lock = self._locks.setdefault(notebook_id, threading.Lock())

    def _load(self) -> list[list[str]]:
        from app.db import Workbook
        with self.Session() as s:
            wb = s.get(Workbook, self.id)
            data = (wb.agent_table if wb else None) or [list(HEADERS)]
            return [list(r) for r in data]

    def _save(self, values: list[list[str]]) -> None:
        from app.db import Workbook
        if len(values) > self.MAX_ROWS and any(str(v).strip() for r in values[self.MAX_ROWS:] for v in r):
            raise ValueError(f"a notebook holds up to {self.MAX_ROWS - 1} companies")
        with self.Session() as s:
            wb = s.get(Workbook, self.id)
            if wb is None:
                raise ValueError("this notebook doesn't exist any more")
            wb.agent_table = [list(r) for r in values[:self.MAX_ROWS]]
            s.commit()


def open_sheet(settings):
    if settings.sheet_id and settings.google_credentials:
        return GoogleSheet(settings.sheet_id, settings.sheet_tab, settings.google_credentials)
    return CsvSheet(os.getenv("LOCAL_SHEET_CSV", "./data/companies.csv"))
