"""Comparison engines (Phase 5).

Runs the six engines over aligned pairs and unmatched objects, then reports:
- findings: candidate errors, each with category, type, severity, confidence and PDF location
- object_statuses: MATCHED, MISMATCH, MISSING, EXTRA or NEEDS_MANUAL_REVIEW per aligned object

Usage:
    from app.comparison import compare_documents
    result = compare_documents(docx.objects, pdf.objects, alignment)

Read-only: works on extracted objects and the alignment, never on the source files.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Iterable

from app.models.alignment import AlignmentResult
from app.models.comparison import Category, ComparisonResult, ComparisonSummary, Finding, MatchStatus, ObjectStatus
from app.models.extraction import ExtractedObject

from . import chart_engine, formula_engine, image_engine, structure_engine, table_engine, text_engine
from .context import ComparisonContext
from .findings import FindingFactory, finding_ids

_ENGINES = (text_engine, formula_engine, table_engine, chart_engine, image_engine, structure_engine)
_CATEGORY_BY_KIND = {
    "paragraph": "text",
    "caption": "text",
    "reference": "text",
    "footnote": "text",
    "heading": "structure",
    "header": "structure",
    "footer": "structure",
    "equation": "formula",
    "table": "table",
    "chart": "chart",
    "image": "image",
}
_NOT_VERIFIED = (
    "Not checked yet: text overflow and clipping, object placement on the page, "
    "merged-cell structure in tables, and chart types and data beyond labels."
)


def compare_documents(
    docx_objects: list[ExtractedObject],
    pdf_objects: list[ExtractedObject],
    alignment: AlignmentResult,
) -> ComparisonResult:
    ctx = ComparisonContext(docx_objects, pdf_objects, alignment)
    factory = FindingFactory()
    for engine in _ENGINES:
        engine.run(ctx, factory)

    findings = factory.findings
    statuses = _object_statuses(ctx, findings)
    summary = _summary(findings, statuses)
    warnings = _warnings(findings, summary)
    return ComparisonResult(summary=summary, findings=findings, object_statuses=statuses, warnings=warnings)


def _category(kind: str) -> Category:
    return _CATEGORY_BY_KIND.get(kind, "text")  # type: ignore[return-value]


def _object_statuses(ctx: ComparisonContext, findings: list[Finding]) -> list[ObjectStatus]:
    statuses: list[ObjectStatus] = []

    # Index findings by object id once, instead of scanning every finding for every pair.
    by_object: dict[str, list[Finding]] = defaultdict(list)
    for finding in findings:
        for object_id in finding_ids(finding):
            by_object[object_id].append(finding)

    for pair in ctx.alignment.pairs:
        ids = set(pair.docx_object_ids) | set(pair.pdf_object_ids)
        related = list({id(f): f for oid in ids for f in by_object.get(oid, ())}.values())
        if any(f.status in ("MISMATCH", "MISSING", "EXTRA") for f in related):
            status: MatchStatus = "MISMATCH"
        elif any(f.status == "NEEDS_MANUAL_REVIEW" for f in related):
            status = "NEEDS_MANUAL_REVIEW"
        else:
            status = "MATCHED"
        statuses.append(
            ObjectStatus(
                category=_category(pair.kind),
                docx_object_ids=pair.docx_object_ids,
                pdf_object_ids=pair.pdf_object_ids,
                match_status=status,
                similarity=pair.similarity,
            )
        )

    for item in ctx.alignment.unmatched:
        if item.kind not in _CATEGORY_BY_KIND:
            continue
        is_docx = item.side == "docx"
        statuses.append(
            ObjectStatus(
                category=_category(item.kind),
                docx_object_ids=[item.object_id] if is_docx else [],
                pdf_object_ids=[] if is_docx else [item.object_id],
                match_status="MISSING" if is_docx else "EXTRA",
            )
        )
    return statuses


def _summary(findings: list[Finding], statuses: list[ObjectStatus]) -> ComparisonSummary:
    def count(values: Iterable[str]) -> dict[str, int]:
        return dict(Counter(values))

    by_status = [s.match_status for s in statuses]
    return ComparisonSummary(
        findings_total=len(findings),
        findings_by_category=count(f.category for f in findings),
        findings_by_severity=count(f.severity for f in findings),
        findings_by_status=count(f.status for f in findings),
        objects_matched=by_status.count("MATCHED"),
        objects_mismatched=by_status.count("MISMATCH"),
        objects_missing=by_status.count("MISSING"),
        objects_extra=by_status.count("EXTRA"),
        objects_needing_review=by_status.count("NEEDS_MANUAL_REVIEW"),
    )


def _warnings(findings: list[Finding], summary: ComparisonSummary) -> list[str]:
    warnings = [
        "Findings below the confirmation threshold (0.8) are routed to manual review, not reported as errors.",
        _NOT_VERIFIED,
    ]
    review = summary.findings_by_status.get("NEEDS_MANUAL_REVIEW", 0)
    if review:
        warnings.append(f"{review} finding(s) need manual review.")
    if any(f.category == "chart" and f.error_type == "chart_type_unverified" for f in findings):
        warnings.append("Chart types cannot be confirmed from the PDF; they are listed for manual review.")
    return warnings
