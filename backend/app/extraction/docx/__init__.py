"""DOCX extraction engine.

Usage:
    from app.extraction.docx import extract_docx
    result = extract_docx("paper.docx")
    print(result.to_json())

The source file is only read. Its SHA-256 is checked before and after extraction.
"""

from __future__ import annotations

from pathlib import Path

from app.models.extraction import ExtractionResult

from .engine import DocxExtractor
from .package import DocxExtractionError


def extract_docx(path: str | Path, *, extract_sentences: bool = True) -> ExtractionResult:
    return DocxExtractor(path, extract_sentences=extract_sentences).extract()


__all__ = ["DocxExtractor", "DocxExtractionError", "extract_docx"]
