import io

import openpyxl

from tests.test_api import make_client


def test_files_new_save_open_copy_export_delete(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    files = c.get("/api/files").json()
    assert files[0]["id"] == "main" and files[0]["name"] == "Company research"
    f = c.post("/api/files", json={"name": "Budget"}).json()
    assert f["sheets"][0]["name"] == "Sheet1"
    sheets = [{"name": "Costs", "cells": [["Item", "Cost"], ["Rent", "1200"], ["Food", "450"], ["Total", "=SUM(B2:B3)"],
                                          ["", ""], ["", ""]]},
              {"name": "costs", "cells": [["notes"]]}]
    assert c.put(f"/api/files/{f['id']}", json={"name": "Q1 budget", "sheets": sheets}).status_code == 200
    got = c.get(f"/api/files/{f['id']}").json()
    assert got["name"] == "Q1 budget"
    assert got["sheets"][0]["cells"][-1] == ["Total", "=SUM(B2:B3)"]          # empty rows at the end dropped
    assert got["sheets"][1]["name"] == "costs (2)"                              # sheet names stay unique
    assert c.get(f"/file/{f['id']}").status_code == 200

    x = c.get(f"/api/files/{f['id']}/export.xlsx")
    assert x.status_code == 200 and 'filename="Q1-budget.xlsx"' in x.headers["content-disposition"]
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Costs", "costs (2)"]
    assert wb["Costs"]["B2"].value == 1200 and wb["Costs"]["B4"].value == "=SUM(B2:B3)"

    csv = c.get(f"/api/files/{f['id']}/export.csv?sheet=0").text
    assert "Rent,1200" in csv and "'=SUM" in csv                                  # formulas can't run in Excel's CSV import

    cp = c.post(f"/api/files/{f['id']}/copy").json()
    assert cp["id"] != f["id"] and c.get(f"/api/files/{cp['id']}").json()["name"] == "Copy of Q1 budget"
    assert c.delete(f"/api/files/{f['id']}").status_code == 200
    assert c.get(f"/api/files/{f['id']}").status_code == 404
    assert c.get(f"/file/{f['id']}").status_code == 404
    assert c.delete("/api/files/main").status_code == 400


def test_main_file_export_includes_companies(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    c.post("/api/add", json={"company": "Acme", "website": "acme.com"})
    c.put("/api/files/main", json={"sheets": [{"name": "Shortlist", "cells": [["Acme"]]}]})
    wb = openpyxl.load_workbook(io.BytesIO(c.get("/api/files/main/export.xlsx").content))
    assert wb.sheetnames == ["Companies", "Shortlist"] and wb["Companies"]["A2"].value == "Acme"
    assert c.get("/file/main").status_code == 200


def test_file_limits(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    f = c.post("/api/files", json={}).json()
    assert f["name"] == "Untitled spreadsheet"
    too_many = [{"name": f"S{i}", "cells": []} for i in range(21)]
    assert c.put(f"/api/files/{f['id']}", json={"sheets": too_many}).status_code == 400
    wide = [{"name": "W", "cells": [["x"] * 61]}]
    assert c.put(f"/api/files/{f['id']}", json={"sheets": wide}).status_code == 400
