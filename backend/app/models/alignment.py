"""Alignment models: which DOCX object corresponds to which PDF object(s)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AlignmentPair(BaseModel):
    pair_id: str = Field(..., examples=["AL-0001"])
    kind: str = Field(..., examples=["paragraph", "heading", "table", "image"])
    method: Literal[
        "sequence",       # matched in document order
        "moved",          # matched out of order (content moved)
        "merged",         # one DOCX object spans several PDF blocks, possibly across pages
        "image_hash",     # identical image bytes
        "image_geometry", # figure matched by order or aspect ratio only, needs review
        "header_footer",
    ]
    docx_object_ids: list[str]
    pdf_object_ids: list[str]
    pdf_pages: list[int] = Field(default_factory=list)
    docx_estimated_page: int | None = None
    similarity: float = Field(..., ge=0.0, le=1.0)
    order_moved: bool = False
    needs_review: bool = False


class UnmatchedObject(BaseModel):
    side: Literal["docx", "pdf"]
    object_id: str
    kind: str
    page: int | None = None
    text_preview: str = ""


class AlignmentSummary(BaseModel):
    docx_units: int
    pdf_units: int
    aligned: int
    moved: int
    merged: int
    unmatched_docx: int
    unmatched_pdf: int
    heading_pairs: int
    heading_order_inversions: int
    median_similarity: float | None = None


class AlignmentResult(BaseModel):
    summary: AlignmentSummary
    pairs: list[AlignmentPair]
    unmatched: list[UnmatchedObject]
    docx_page_map: dict[str, int] = Field(
        default_factory=dict,
        description="Estimated PDF page for each DOCX object. Taken from its match, or from the previous match when unmatched.",
    )
    warnings: list[str] = Field(default_factory=list)

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)
