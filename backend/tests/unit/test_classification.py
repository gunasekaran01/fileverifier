from app.classification.classify import classify_findings
from app.models.comparison import Finding


def _finding(fid, *, page, severity="critical", status="MISMATCH", confidence=0.95, bbox=None, pdf_ids=("PB-0001",)):
    return Finding(
        finding_id=fid,
        category="text",
        error_type="changed_number",
        status=status,
        severity=severity if status != "NEEDS_MANUAL_REVIEW" else "needs_manual_review",
        severity_if_confirmed=severity,
        confidence=confidence,
        page_number=page,
        pdf_object_ids=list(pdf_ids),
        bbox=bbox,
        expected="42",
        detected="24",
        description="Number changed.",
        engine="text",
    )


def test_matched_findings_are_dropped():
    out = classify_findings([_finding("F-0001", page=1, status="MATCHED")])
    assert out == []


def test_ids_assigned_after_sorting_by_page_then_severity():
    findings = [
        _finding("F-0001", page=2, severity="minor"),
        _finding("F-0002", page=1, severity="major"),
        _finding("F-0003", page=1, severity="critical"),
    ]
    out = classify_findings(findings)
    assert [e.error_id for e in out] == ["ERR-001", "ERR-002", "ERR-003"]
    assert [e.severity.value for e in out] == ["critical", "major", "minor"]
    assert [e.page_number for e in out] == [1, 1, 2]


def test_review_finding_keeps_intended_severity_in_description():
    out = classify_findings([_finding("F-0001", page=1, status="NEEDS_MANUAL_REVIEW", confidence=0.5)])
    assert out[0].severity.value == "needs_manual_review"
    assert "would be critical if confirmed" in out[0].description


def test_bbox_becomes_coordinates_and_missing_bbox_is_none():
    bbox = {"x0": 10.0, "y0": 20.0, "x1": 30.0, "y1": 40.0}
    out = classify_findings([_finding("F-0001", page=1, bbox=bbox), _finding("F-0002", page=1)])
    located = [e for e in out if e.coordinates is not None]
    assert len(located) == 1
    assert (located[0].coordinates.x0, located[0].coordinates.y1) == (10.0, 40.0)


def test_missing_page_defaults_to_first_page():
    out = classify_findings([_finding("F-0001", page=None)])
    assert out[0].page_number == 1
