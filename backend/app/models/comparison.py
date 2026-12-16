"""Comparison models: findings (candidate errors) and per-object match status."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal["text", "formula", "table", "chart", "image", "structure"]
MatchStatus = Literal["MATCHED", "MISMATCH", "MISSING", "EXTRA", "NEEDS_MANUAL_REVIEW"]
Severity = Literal["critical", "major", "minor", "needs_manual_review"]


class Finding(BaseModel):
    finding_id: str = Field(..., examples=["F-0001"])
    category: Category
    error_type: str = Field(..., examples=["changed_number", "superscript_mismatch"])
    status: MatchStatus
    severity: Severity
    severity_if_confirmed: Severity = Field(
        ..., description="Severity the finding would have if it were confirmed. Kept even when routed to review."
    )
    confidence: float = Field(..., ge=0.0, le=1.0)
    page_number: int | None = None
    docx_object_ids: list[str] = Field(default_factory=list)
    pdf_object_ids: list[str] = Field(default_factory=list)
    bbox: dict[str, float] | None = None
    expected: str | None = None
    detected: str | None = None
    description: str
    engine: str


class ObjectStatus(BaseModel):
    category: Category
    docx_object_ids: list[str] = Field(default_factory=list)
    pdf_object_ids: list[str] = Field(default_factory=list)
    match_status: MatchStatus
    similarity: float | None = None


class ComparisonSummary(BaseModel):
    findings_total: int
    findings_by_category: dict[str, int]
    findings_by_severity: dict[str, int]
    findings_by_status: dict[str, int]
    objects_matched: int
    objects_mismatched: int
    objects_missing: int
    objects_extra: int
    objects_needing_review: int


class ComparisonResult(BaseModel):
    summary: ComparisonSummary
    findings: list[Finding]
    object_statuses: list[ObjectStatus]
    warnings: list[str] = Field(default_factory=list)

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)
