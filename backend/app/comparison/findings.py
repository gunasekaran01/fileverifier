"""Finding factory with confidence gating.

A candidate error is only reported as a confirmed MISMATCH, MISSING or EXTRA
when its confidence reaches CONFIRM_THRESHOLD. Anything weaker is routed to
NEEDS_MANUAL_REVIEW. The intended severity is kept in severity_if_confirmed.
"""

from __future__ import annotations

from typing import Any, Iterable

from app.models.comparison import Category, Finding, MatchStatus, Severity

CONFIRM_THRESHOLD = 0.8
_DESCRIPTION_LIMIT = 500


def _clip(text: str | None) -> str | None:
    if text is None or len(text) <= _DESCRIPTION_LIMIT:
        return text
    return text[:_DESCRIPTION_LIMIT] + "..."


class FindingFactory:
    def __init__(self) -> None:
        self.findings: list[Finding] = []

    def add(
        self,
        *,
        category: Category,
        error_type: str,
        status: MatchStatus,
        severity: Severity,
        confidence: float,
        engine: str,
        description: str,
        docx_ids: Iterable[str] = (),
        pdf_ids: Iterable[str] = (),
        page: int | None = None,
        bbox: dict[str, float] | None = None,
        expected: str | None = None,
        detected: str | None = None,
    ) -> Finding:
        confidence = max(0.0, min(1.0, float(confidence)))
        final_status: MatchStatus = status
        final_severity: Severity = severity
        if status != "MATCHED" and confidence < CONFIRM_THRESHOLD:
            final_status = "NEEDS_MANUAL_REVIEW"
            final_severity = "needs_manual_review"

        finding = Finding(
            finding_id=f"F-{len(self.findings) + 1:04d}",
            category=category,
            error_type=error_type,
            status=final_status,
            severity=final_severity,
            severity_if_confirmed=severity,
            confidence=round(confidence, 3),
            page_number=page,
            docx_object_ids=list(docx_ids),
            pdf_object_ids=list(pdf_ids),
            bbox=bbox,
            expected=_clip(expected),
            detected=_clip(detected),
            description=description,
            engine=engine,
        )
        self.findings.append(finding)
        return finding


def finding_ids(finding: Finding) -> set[str]:
    return set(finding.docx_object_ids) | set(finding.pdf_object_ids)


def page_of(value: Any) -> int | None:
    return value if isinstance(value, int) and value >= 1 else None
