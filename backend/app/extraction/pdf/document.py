"""Read-only PDF access through PyMuPDF.

The uploaded file is read into memory and never written back.
"""

from __future__ import annotations

from pathlib import Path

import fitz


class PdfExtractionError(Exception):
    """Raised when a file cannot be read as a PDF."""


class PdfSource:
    def __init__(self, doc: fitz.Document) -> None:
        self.doc = doc

    @property
    def page_count(self) -> int:
        return self.doc.page_count

    def __enter__(self) -> "PdfSource":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.doc.close()


def open_pdf(path: str | Path) -> PdfSource:
    data = Path(path).read_bytes()
    if b"%PDF" not in data[:1024]:
        raise PdfExtractionError("File is not a PDF (no %PDF header)")

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfExtractionError(f"PDF could not be opened: {exc}") from exc

    if doc.needs_pass:
        doc.close()
        raise PdfExtractionError("PDF is password-protected. Remove the password before uploading.")
    if doc.page_count == 0:
        doc.close()
        raise PdfExtractionError("PDF has no pages")
    return PdfSource(doc)
