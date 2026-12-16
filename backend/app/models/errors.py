"""Structured error and comparison-status models shared by all engines."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ErrorCategory(str, Enum):
    TEXT = "text"
    FORMULA = "formula"
    TABLE = "table"
    CHART = "chart"
    IMAGE = "image"
    STRUCTURE = "structure"


class Severity(str, Enum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"
    NEEDS_MANUAL_REVIEW = "needs_manual_review"


class MatchStatus(str, Enum):
    MATCHED = "MATCHED"
    MISMATCH = "MISMATCH"
    MISSING = "MISSING"
    EXTRA = "EXTRA"
    NEEDS_MANUAL_REVIEW = "NEEDS_MANUAL_REVIEW"


class ReviewStatus(str, Enum):
    OPEN = "open"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"
    FIXED = "fixed"


class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float


class DetectedError(BaseModel):
    error_id: str = Field(..., examples=["ERR-001"])
    category: ErrorCategory
    error_type: str = Field(..., examples=["superscript_mismatch"])
    severity: Severity
    page_number: int = Field(..., ge=1)
    object_id: str | None = None
    expected_content: str | None = None
    detected_content: str | None = None
    coordinates: BoundingBox | None = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    description: str
    review_status: ReviewStatus = ReviewStatus.OPEN
