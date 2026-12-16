"""Turn comparison findings into DetectedError records.

Confidence gating already happened in the comparison engines (findings below
CONFIRM_THRESHOLD carry status NEEDS_MANUAL_REVIEW). This step does not change
any status. It gives each finding a stable error ID, a page-first sort order,
and a DetectedError record that the annotation and report steps can use.
"""

from __future__ import annotations

from app.models.comparison import ComparisonResult, Finding
from app.models.errors import BoundingBox, DetectedError, ErrorCategory, Severity

SEVERITY_RANK = {
    Severity.CRITICAL: 0,
    Severity.MAJOR: 1,
    Severity.MINOR: 2,
    Severity.NEEDS_MANUAL_REVIEW: 3,
}


def _bounding_box(bbox: dict[str, float] | None) -> BoundingBox | None:
    if not bbox or not all(k in bbox for k in ("x0", "y0", "x1", "y1")):
        return None
    return BoundingBox(x0=float(bbox["x0"]), y0=float(bbox["y0"]), x1=float(bbox["x1"]), y1=float(bbox["y1"]))


def _description(finding: Finding) -> str:
    text = finding.description
    if finding.status == "NEEDS_MANUAL_REVIEW":
        text += f" Routed to manual review; would be {finding.severity_if_confirmed} if confirmed."
    return text


def _object_id(finding: Finding) -> str | None:
    ids = finding.pdf_object_ids or finding.docx_object_ids
    return ids[0] if ids else None


def classify_findings(findings: list[Finding]) -> list[DetectedError]:
    """Return one DetectedError per non-MATCHED finding, ordered by page, then severity.

    Error IDs are assigned after sorting, so ERR-001 is the first error in the document.
    """
    open_findings = [f for f in findings if f.status != "MATCHED"]
    ordered = sorted(
        open_findings,
        key=lambda f: (
            f.page_number is None,
            f.page_number or 0,
            SEVERITY_RANK[Severity(f.severity)],
            f.finding_id,
        ),
    )

    errors: list[DetectedError] = []
    for index, finding in enumerate(ordered, start=1):
        errors.append(
            DetectedError(
                error_id=f"ERR-{index:03d}",
                category=ErrorCategory(finding.category),
                error_type=finding.error_type,
                severity=Severity(finding.severity),
                page_number=finding.page_number or 1,
                object_id=_object_id(finding),
                expected_content=finding.expected,
                detected_content=finding.detected,
                coordinates=_bounding_box(finding.bbox),
                confidence=finding.confidence,
                description=_description(finding),
            )
        )
    return errors


def classify_result(result: ComparisonResult) -> list[DetectedError]:
    return classify_findings(result.findings)
