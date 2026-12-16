"""Alignment engine (Phase 4): matches DOCX objects to PDF objects across pages.

Usage:
    from app.alignment import align_documents
    result = align_documents(docx_result.objects, pdf_result.objects)

Read-only: works on extracted objects, never on the source files.
"""

from __future__ import annotations

from app.models.alignment import AlignmentResult
from app.models.extraction import ExtractedObject

from .engine import AlignmentEngine


def align_documents(
    docx_objects: list[ExtractedObject],
    pdf_objects: list[ExtractedObject],
    *,
    band: int | None = None,
) -> AlignmentResult:
    return AlignmentEngine(band=band).align(docx_objects, pdf_objects)


__all__ = ["AlignmentEngine", "align_documents"]
