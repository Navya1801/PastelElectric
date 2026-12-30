import copy

from sqlalchemy import func, select

from app import pipeline
from app.db import Company, Run, Verdict, session_factory, start_run
from tests.conftest import GOOD_SIGNALS, GOOD_VERDICT


def fake_enrich(calls):
    def _enrich(name, website, settings):
        calls.append(name)
        if name == "Broken Co":
            raise RuntimeError("site exploded")
        return copy.deepcopy(GOOD_SIGNALS), {"website": website or "https://acme.example", "website_source": "sheet"}
    return _enrich


def fake_judge(name, notes, signals, context, settings, fill=None):
    from app.judge import ground
    v = copy.deepcopy(GOOD_VERDICT)
    v["column_values"] = [{"column": c, "value": "2019" if c == "Founded" else "Unknown",
                           "basis": "signal" if c == "Founded" else "unknown", "signal": "wikipedia"} for c in (fill or [])]
    return ground(v, signals, context, fill), "gemini:test"


def counts(settings):
    S = session_factory(settings.database_url)
    with S() as s:
        return s.scalar(select(func.count(Company.id))), s.scalar(select(func.count(Verdict.id)))


def test_new_row_becomes_verdict(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics", "acme.example")
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["status"] == "done" and len(out["processed"]) == 1
    row = sheet.read_rows()[0]
    assert row.fit == "Strong fit"
    assert row.status.startswith("Done")


def test_rerun_does_not_duplicate_or_redo_work(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics", "acme.example")
    pipeline.run_once(settings, sheet=sheet)
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["skipped"] == 1 and out["processed"] == []
    assert counts(settings) == (1, 1)
    assert calls == ["Acme Logistics"]


def test_duplicate_rows_share_one_record(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics")
    sheet.add_company("acme logistics, inc.")
    pipeline.run_once(settings, sheet=sheet)
    rows = sheet.read_rows()
    assert all(r.fit == "Strong fit" for r in rows)
    assert counts(settings) == (1, 1)
    assert len(calls) == 1


def test_one_bad_company_does_not_stop_the_run(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Broken Co")
    sheet.add_company("Acme Logistics")
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["status"] == "done"
    assert len(out["errors"]) == 1 and len(out["processed"]) == 1
    rows = {r.company: r for r in sheet.read_rows()}
    assert rows["Broken Co"].status.startswith("Error")
    assert rows["Acme Logistics"].fit == "Strong fit"
    # The failed company is retried on the next run.
    out2 = pipeline.run_once(settings, sheet=sheet)
    assert [e["company"] for e in out2["errors"]] == ["Broken Co"]


def test_filled_rows_stay_filled_until_asked(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics")
    pipeline.run_once(settings, sheet=sheet)
    sheet.write(2, {"Website": "acme-new.example"})
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["processed"] == []                         # an edit or a scheduled run never re-judges
    out = pipeline.run_once(settings, sheet=sheet, force=["Acme Logistics"])
    assert len(out["processed"]) == 1                     # Fill this row again does
    out = pipeline.run_once(settings, sheet=sheet, force=["*"])
    assert len(out["processed"]) == 1                     # and so does Run agent
    assert counts(settings) == (1, 3)  # same company, verdict history kept


def test_no_model_never_replaces_a_good_verdict(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics")
    pipeline.run_once(settings, sheet=sheet)
    good = sheet.read_rows()[0].fit
    monkeypatch.setattr(pipeline, "judge", lambda *a, **k: ({**GOOD_VERDICT, "fit": "insufficient_evidence",
                                                             "confidence": 0.2, "grounding_notes": []}, "rules-fallback"))
    out = pipeline.run_once(settings, sheet=sheet, force=["*"])
    assert out["processed"][0]["judge"] == "kept-earlier"
    assert sheet.read_rows()[0].fit == good and counts(settings) == (1, 1)
    sheet.write(2, {"Fit": "Insufficient evidence"})          # the Sheet drifted
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["restored"] == 1 and sheet.read_rows()[0].fit == good


def test_cleared_verdict_is_restored_without_new_work(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics")
    pipeline.run_once(settings, sheet=sheet)
    sheet.write(2, {"Fit": ""})
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["restored"] == 1 and len(calls) == 1
    assert sheet.read_rows()[0].fit == "Strong fit"


def test_run_lock_blocks_overlap(settings, sheet):
    S = session_factory(settings.database_url)
    with S() as s:
        assert start_run(s, "test") is not None
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["status"] == "skipped"
    with S() as s:
        assert s.scalar(select(func.count(Run.id))) == 1


def test_max_companies_per_run(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    settings.max_companies_per_run = 2
    for n in ("A One", "B Two", "C Three"):
        sheet.add_company(n)
    out = pipeline.run_once(settings, sheet=sheet)
    assert len(out["processed"]) == 2 and out["left_for_next_run"] == 1
    out2 = pipeline.run_once(settings, sheet=sheet)
    assert len(out2["processed"]) == 1


def test_custom_column_is_filled_from_its_name(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_company("Acme Logistics")
    pipeline.run_once(settings, sheet=sheet)
    sheet.add_column("Founded")
    sheet.add_column("CEO")
    out = pipeline.run_once(settings, sheet=sheet)
    assert len(out["processed"]) == 1          # the new columns triggered a fill
    row = sheet.read_rows()[0]
    assert row.extra == {"Founded": "2019", "CEO": "Unknown"}
    out = pipeline.run_once(settings, sheet=sheet)
    assert out["processed"] == []              # filled cells are left alone


def test_person_typed_custom_value_is_kept(settings, sheet, monkeypatch):
    calls = []
    monkeypatch.setattr(pipeline, "enrich", fake_enrich(calls))
    monkeypatch.setattr(pipeline, "judge", fake_judge)
    sheet.add_column("Founded")
    sheet.add_company("Acme Logistics", extra={"Founded": "1999"})
    pipeline.run_once(settings, sheet=sheet)
    assert sheet.read_rows()[0].extra["Founded"] == "1999"
