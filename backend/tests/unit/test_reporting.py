import csv

import pytest
from openpyxl import load_workbook

from app.models.comparison import ComparisonResult, ComparisonSummary
from app.models.errors import BoundingBox, DetectedError
from app.reporting.report import build_summary, generate_reports, write_errors_csv, write_excel


def _result(**overrides):
    summary = ComparisonSummary(
        findings_total=2,
        findings_by_category={"text": 2},
        findings_by_severity={"critical": 1, "minor": 1},
        findings_by_status={"MISMATCH": 2},
        objects_matched=10,
        objects_mismatched=1,
        objects_missing=0,
        objects_extra=0,
        objects_needing_review=1,
    )
    return ComparisonResult(summary=summary, findings=[], object_statuses=[], warnings=overrides.get("warnings", []))


def _error(eid, *, severity="critical", expected="42", detected="=HYPERLINK(\"x\")", box=True):
    return DetectedError(
        error_id=eid,
        category="text",
        error_type="changed_number",
        severity=severity,
        page_number=2,
        expected_content=expected,
        detected_content=detected,
        coordinates=BoundingBox(x0=1, y0=2, x1=3, y1=4) if box else None,
        confidence=0.95,
        description="Number | changed\nhere.",
    )


def test_csv_has_header_and_neutralises_formulas(tmp_path):
    path = write_errors_csv([_error("ERR-001")], tmp_path / "e.csv")
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0][0] == "error_id"
    detected_idx = rows[0].index("detected_content")
    assert rows[1][detected_idx].startswith("'=HYPERLINK")
    assert rows[1][rows[0].index("x0")] == "1.0"


def test_excel_stores_formula_text_as_text(tmp_path):
    path = write_excel([_error("ERR-001")], _result(), tmp_path / "r.xlsx")
    wb = load_workbook(path)
    ws = wb["Errors"]
    col = [c.value for c in ws[1]].index("detected_content") + 1
    cell = ws.cell(row=2, column=col)
    assert cell.data_type == "s"
    assert cell.value.startswith("=HYPERLINK")
    assert ws.freeze_panes == "A2"
    summary = wb["Summary"]
    labels = {summary.cell(row=r, column=1).value: summary.cell(row=r, column=2).value for r in range(2, summary.max_row + 1)}
    assert labels["Errors reported"] == 1
    assert labels["Objects matched"] == 10


def test_summary_lists_critical_errors_and_escapes_pipes():
    text = build_summary([_error("ERR-001"), _error("ERR-002", severity="minor")], _result(warnings=["Charts not checked."]))
    assert "Errors reported: **2**" in text
    assert "## Critical errors (first 1 of 1)" in text
    assert "Charts not checked." in text


def test_summary_says_clearly_when_nothing_found():
    text = build_summary([], _result())
    assert "does not mean the document is correct" in text


def test_generate_reports_writes_three_files(tmp_path):
    paths = generate_reports([_error("ERR-001")], _result(), tmp_path)
    assert {p.name for p in paths.values()} == {
        "verified_document_errors.csv",
        "verified_document_report.xlsx",
        "verified_document_summary.md",
    }
    assert all(p.exists() for p in paths.values())


def test_generate_reports_refuses_to_overwrite_and_writes_nothing(tmp_path):
    (tmp_path / "verified_document_summary.md").write_text("old")
    with pytest.raises(FileExistsError):
        generate_reports([_error("ERR-001")], _result(), tmp_path)
    assert not (tmp_path / "verified_document_errors.csv").exists()
