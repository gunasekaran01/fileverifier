"""Normalized extraction models shared by the DOCX and PDF engines.

Every extracted element becomes an ExtractedObject with a stable ID, an
order, typed content, formatting/relationship metadata and a confidence.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ExtractedObject(BaseModel):
    object_id: str = Field(..., examples=["P-0001", "EQ-0003", "TC-0012"])
    source_type: Literal["docx", "pdf"] = "docx"
    object_type: str = Field(..., examples=["paragraph", "heading", "equation", "table"])
    object_order: int = Field(..., ge=1, description="Position in document order")
    # DOCX has no fixed pagination; this stays None until the alignment step maps it.
    page_number: int | None = None
    content: Any = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    relationships: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(1.0, ge=0.0, le=1.0)


class DocxDocumentInfo(BaseModel):
    extractor_version: str
    source_sha256: str
    total_objects: int
    object_counts: dict[str, int]
    section_count: int
    rendered_pages_estimate: int = Field(
        ..., description="Pagination hint from Word's lastRenderedPageBreak markers"
    )
    explicit_page_breaks: int
    total_words: int
    total_sentences: int
    has_tracked_changes: bool
    tracked_insertions: int
    tracked_deletions: int
    warnings: list[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    document_info: DocxDocumentInfo
    objects: list[ExtractedObject]

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)


class PdfDocumentInfo(BaseModel):
    extractor_version: str
    source_sha256: str
    page_count: int
    body_font_size: float
    total_objects: int
    object_counts: dict[str, int]
    total_words: int
    scanned_pages: list[int] = Field(default_factory=list)
    ocr_pages: list[int] = Field(default_factory=list)
    needs_manual_review_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class PdfExtractionResult(BaseModel):
    document_info: PdfDocumentInfo
    objects: list[ExtractedObject]

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)
