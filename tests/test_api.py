import importlib

from fastapi.testclient import TestClient

OWNER = "owner@example.com"


def make_client(tmp_path, monkeypatch, email: str | None = OWNER):
    """A test client, signed up as the owner by default (email=None stays signed out)."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/api.db")
    monkeypatch.setenv("LOCAL_SHEET_CSV", str(tmp_path / "sheet.csv"))
    monkeypatch.setenv("SCHEDULER_ENABLED", "false")
    monkeypatch.setenv("RUN_TOKEN", "secret")
    monkeypatch.setenv("OWNER_EMAIL", OWNER)
    import app.auth as a
    import app.main as m
    a._tries.clear()
    importlib.reload(m)
    monkeypatch.setattr(m, "_run_in_background", lambda *a, **k: None)
    monkeypatch.setattr(m, "_run_soon", lambda *a, **k: None)
    c = TestClient(m.app)
    c.app_module = m
    if email:
        sign_up(c, email)
    return c


def sign_up(c, email: str, password: str = "correct horse 1"):
    r = c.post("/api/auth/signup", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return c


def another(c, email: str):
    """A second browser on the same app, signed up as someone else."""
    other = TestClient(c.app_module.app)
    other.app_module = c.app_module
    return sign_up(other, email)


def test_health_and_empty_dashboard(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    assert c.get("/health").json()["ok"] is True
    r = c.get("/")
    assert r.status_code == 200 and "Blank workbook" in r.text and "Company research" in r.text   # the home page
    r = c.get("/companies")
    assert r.status_code == 200 and "PastelElectric" in r.text and "jspreadsheet.js" in r.text
    assert c.get("/static/vendor/jspreadsheet.js").status_code == 200
    assert c.get("/runs").status_code == 200
    assert c.get("/static/scout-dark.png").status_code == 200
    assert c.get("/api/companies").json() == []


def test_run_trigger_cooldown_and_token(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    assert c.post("/api/run").status_code == 200
    assert c.post("/api/run").status_code == 429       # public: once a minute
    r = c.post("/api/run", headers={"Authorization": "Bearer secret"}, json={"trigger": "github"})
    assert r.status_code == 200 and r.json()["trigger"] == "github"


def test_scheduled_workflow_works_without_an_account(tmp_path, monkeypatch):
    """The GitHub workflow is signed out: with the token it can start a run and read the run list."""
    c = make_client(tmp_path, monkeypatch, email=None)
    token = {"Authorization": "Bearer secret"}
    assert c.get("/api/runs?limit=1").status_code == 401                      # signed out, no token
    assert c.get("/api/runs?limit=1", headers=token).json() == []
    assert c.post("/api/run", headers=token, json={"trigger": "github-schedule"}).status_code == 200
    wrong = {"Authorization": "Bearer nope"}
    assert c.get("/api/runs?limit=1", headers=wrong).status_code == 401
    assert c.post("/api/run", headers=wrong).status_code == 401
    assert c.get("/api/companies", headers=token).status_code == 401           # the token opens nothing else


def test_add_company_goes_to_sheet(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    assert c.post("/api/add", json={"company": "Acme", "website": "acme.com"}).status_code == 200
    from app.sheets import CsvSheet
    assert CsvSheet(str(tmp_path / "sheet.csv")).read_rows()[0].company == "Acme"
    assert c.get("/api/companies/nope").status_code == 404


def test_table_cells_columns_and_formulas(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    t = c.get("/api/table").json()
    assert t["headers"][:3] == ["Company", "Website", "Notes"] and t["rows"] == []
    assert c.post("/api/cell", json={"row": 0, "column": "Company", "value": "Acme"}).json()["run_started"]
    assert c.post("/api/cell", json={"row": 0, "column": "Fit", "value": "Strong fit"}).status_code == 400
    assert c.post("/api/columns", json={"name": "  Founded  "}).json()["added"] == "Founded"
    # A formula typed on the page (no header row) is stored one row lower in the Sheet, and shown back as typed.
    c.post("/api/cell", json={"row": 1, "column": "Founded", "value": "=SUM(K1:K1)"})
    import app.main as m
    m._invalidate()
    t = c.get("/api/table").json()
    assert "Founded" in t["custom_columns"]
    k = t["headers"].index("Founded")
    assert t["rows"][0]["cells"][0] == "Acme" and t["rows"][1]["cells"][k] == "=SUM(K1:K1)"
    from app.sheets import CsvSheet
    raw = CsvSheet(str(tmp_path / "sheet.csv")).read_table()
    assert raw[2][k] == "=SUM(K2:K2)"


def test_image_upload_adds_rows(tmp_path, monkeypatch):
    c = make_client(tmp_path, monkeypatch)
    import app.judge as J
    monkeypatch.setattr(J, "extract_rows_from_image",
                        lambda data, mime, cols, s: [{"Company": "Acme", "Website": "acme.com", "Notes": ""},
                                                     {"Company": "Beta", "Website": "", "Notes": "from a card"}])
    r = c.post("/api/upload", files={"file": ("card.png", b"\x89PNG fake", "image/png")})
    assert r.json() == {"added": 2, "companies": ["Acme", "Beta"]}
    assert c.post("/api/upload", files={"file": ("x.txt", b"hi", "text/plain")}).status_code == 400


def test_ask_scout_answers_from_the_sheet(tmp_path, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    c = make_client(tmp_path, monkeypatch)
    c.post("/api/cell", json={"row": 0, "column": "Company", "value": "Acme"})
    r = c.post("/api/ask", json={"question": "How many companies are there?"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "sheet" and "1 compan" in body["answer"]
    assert c.post("/api/ask", json={"question": "  "}).status_code == 400


def test_offline_answers_cover_common_questions():
    from app.ask import offline_answer
    recs = [{"Company": "A", "Fit": "Strong fit", "Confidence": "0.80", "Follow-up question": "Who runs ops?"},
            {"Company": "B", "Fit": "Not a fit", "Confidence": "0.40"}]
    assert "A" in offline_answer("which are a strong fit?", recs)
    assert "0.60" in offline_answer("what is the average confidence?", recs)
    assert "Who runs ops?" in offline_answer("what should I ask next?", recs)
    assert "B" in offline_answer("which are not a fit", recs)
