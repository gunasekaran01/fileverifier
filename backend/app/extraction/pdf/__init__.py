"""PDF extraction engine (Phase 3).

Usage:
    from app.extraction.pdf import extract_pdf
    result = extract_pdf(r"C:\\path\\to\\typeset.pdf")
    print(result.document_info.object_counts)

The source file is only read. Its SHA-256 is checked before and after extraction.
Coordinates are PDF points, origin top-left, with page rotation applied.
"""

from __future__ import annotations

from pathlib import Path

from app.models.extraction import PdfExtractionResult

from .document import PdfExtractionError
from .engine import PdfExtractor


def extract_pdf(path: str | Path, *, ocr_mode: str = "auto", ocr_dpi: int = 200) -> PdfExtractionResult:
    return PdfExtractor(str(path), ocr_mode=ocr_mode, ocr_dpi=ocr_dpi).extract()


__all__ = ["PdfExtractor", "PdfExtractionError", "extract_pdf"]
