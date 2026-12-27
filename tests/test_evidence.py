"""End-to-end checks against the prepared database and the published evidence."""
import csv
import json
import re

import pytest

from src.analytics_sql import REPORTS_DIR
from src.build_evidence import economics, quality_report, questions
from src.evidence import DOWNLOADS, download_path, read_evidence
from tests.test_dashboard_app import _open_app, _html
from tests.test_phase3b_api import request


def test_all_answers_match_sql_json_markdown_and_csv():
    qs = questions()
    assert len(qs) == 12 and qs == read_evidence().questions
    md = (REPORTS_DIR / "q1_q12_answers.md").read_text(encoding="utf8")
    rows = [line for line in md.splitlines() if line.startswith("| **Q")]
    assert len(rows) == 12 and all(len(re.findall(r"(?<!\\)\|", line)) == 5 for line in rows)
    with download_path("answers").open(encoding="utf-8-sig", newline="") as f:
        for q, row in zip(qs, csv.DictReader(f), strict=True):
            assert q.sql == row["SQL"] and q.answer == row["Answer"]
            assert q.result.model_dump() == json.loads(row["Results (JSON)"])


def test_quality_counts_and_integrity():
    quality = quality_report()
    assert quality == read_evidence().quality
    assert quality.reconciliation.rows[-1][-1] == "316,981"
    assert len(quality.checksums) == 9
    assert json.loads(download_path("quality").read_bytes())["checksums"] == quality.checksums


def test_city_hours_and_complete_shifts():
    source = json.loads((REPORTS_DIR / "unit_economics_report.json").read_bytes())
    shifts, hours = economics(source)
    snapshot = read_evidence()
    assert shifts == snapshot.shifts and hours == snapshot.hourly
    assert sum(int(r[1]) for r in shifts.rows) == 896
    assert len(hours.rows) == 24
    assert hours.rows[4][1:] == hours.rows[5][1:] == ["—"] * 6
    assert all(float(r[-1]) > 0 for r in hours.rows[:4])


def test_evidence_route_and_download_allowlist():
    response = request("evidence")
    assert response.json() == read_evidence().model_dump()
    for key in DOWNLOADS:
        result = request("evidence/download/" + key)
        assert result.content == download_path(key).read_bytes()
        assert "attachment" in result.headers["content-disposition"]
    assert request("evidence/download/orders.csv").status_code == 404
    assert request("evidence", {"sql": "select"}).status_code == 405


def test_streamlit_evidence():
    app = _open_app().switch_page("evidence_centre.py").run()
    assert "Row reconciliation" in _html(app)
    assert len(app.code) == 12
    assert len(app.get("download_button")) == len(DOWNLOADS)


def test_pdf_coverage():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open(download_path("memo")) as doc:
        assert len(doc) == 1
        assert "0.0814" in doc[0].get_text()
    with pdf.open(download_path("report")) as doc:
        content = "".join("".join(page.get_text().split()) for page in doc)
        for question in read_evidence().questions:
            for t in (question.question, question.answer, question.sql):
                assert "".join(t.split()) in content
