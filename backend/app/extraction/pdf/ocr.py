"""OCR for scanned pages using PaddleOCR.

PaddleOCR is optional (see requirements-ml.txt). When it is not installed,
callers receive OcrUnavailable and flag the page for manual review.
"""

from __future__ import annotations

from typing import Any

import fitz
import numpy as np
from PIL import Image

_engine: Any | None = None


class OcrUnavailable(RuntimeError):
    """PaddleOCR is not installed or failed to start."""


def _get_engine() -> Any:
    global _engine
    if _engine is None:
        try:
            from paddleocr import PaddleOCR
        except ImportError as exc:
            raise OcrUnavailable("PaddleOCR is not installed (see backend/requirements-ml.txt)") from exc
        _engine = PaddleOCR(use_angle_cls=True, lang="en", show_log=False)
    return _engine


def ocr_page(page: fitz.Page, dpi: int = 200) -> list[dict[str, Any]]:
    """OCR one page. Returns lines with bbox in PDF points and a confidence from 0 to 1."""
    engine = _get_engine()
    pixmap = page.get_pixmap(dpi=dpi)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
    bgr = np.array(image)[:, :, ::-1]

    scale = 72.0 / dpi
    lines: list[dict[str, Any]] = []
    result = engine.ocr(bgr, cls=True) or []
    for page_result in result:
        for box, (text, score) in page_result or []:
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            lines.append(
                {
                    "bbox": (min(xs) * scale, min(ys) * scale, max(xs) * scale, max(ys) * scale),
                    "text": text,
                    "confidence": float(score),
                }
            )
    return lines
