"""PDF extraction engine.

Collects every page first, so body font size and repeated headers and footers
can be estimated across the whole document. Then emits normalized objects in
reading order and links captions to figures, tables and formulas.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

import fitz

from app.core.integrity import sha256_of_file, verify_unchanged
from app.extraction.docx.text_analysis import looks_like_caption, match_caption, tokenize_words
from app.models.extraction import ExtractedObject, PdfDocumentInfo, PdfExtractionResult

from .document import open_pdf
from .geometry import Box, bbox_dict, center_inside, expand, reading_order
from .graphics import extract_images, is_scanned, vector_regions
from .ocr import OcrUnavailable, ocr_page
from .tables import extract_tables
from .text import TextBlock, extract_text_blocks

EXTRACTOR_VERSION = "0.3.0"

_PREFIX = {
    "page": "PG",
    "text_block": "PB",
    "heading": "H",
    "caption": "CAP",
    "formula_candidate": "FC",
    "image": "IMG",
    "vector_graphic": "VG",
    "chart_candidate": "CC",
    "table": "T",
    "table_cell": "TC",
    "header": "HDR",
    "footer": "FTR",
}
_NON_BODY_TYPES = {"page", "table_cell", "header", "footer"}
_CAPTION_TARGETS = {
    "figure": {"image", "vector_graphic", "chart_candidate"},
    "table": {"table"},
    "equation": {"formula_candidate"},
}
_CAPTION_WINDOW = 3
_HEADING_SIZE_RATIO = 1.15
_HEADING_MAX_WORDS = 20
_FORMULA_MAX_CHARS = 200
_FORMULA_MIN_MATH_RATIO = 0.3
_BAND_FRACTION = 0.08
_CHART_LABEL_MARGIN_PT = 20.0


@dataclass
class _Region:
    bbox: Box
    drawing_count: int
    chart_like: bool


@dataclass
class _PageData:
    number: int
    width: float
    height: float
    rotation: int
    char_count: int
    blocks: list[TextBlock] = field(default_factory=list)
    images: list[dict[str, Any]] = field(default_factory=list)
    regions: list[_Region] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    scanned: bool = False
    ocr_used: bool = False
    needs_manual_review: bool = False
    warnings: list[str] = field(default_factory=list)


class _IdAllocator:
    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()

    def next(self, prefix: str) -> str:
        self._counts[prefix] += 1
        return f"{prefix}-{self._counts[prefix]:04d}"


def _band(b: TextBlock, page_height: float) -> str | None:
    if b.bbox[3] < _BAND_FRACTION * page_height:
        return "top"
    if b.bbox[1] > (1 - _BAND_FRACTION) * page_height:
        return "bottom"
    return None


def _repeat_key(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", text.lower())).strip()


def _body_size(pages: list[_PageData]) -> float:
    weights: Counter[float] = Counter()
    for page in pages:
        for block in page.blocks:
            for span in block.spans:
                weights[round(span.size, 1)] += len(span.text)
    return weights.most_common(1)[0][0] if weights else 10.0


def _is_heading_candidate(block: TextBlock, body: float) -> bool:
    return (
        block.mean_size >= body * _HEADING_SIZE_RATIO
        and len(tokenize_words(block.text)) <= _HEADING_MAX_WORDS
        and block.line_count <= 3
    )


def _heading_levels(pages: list[_PageData], body: float) -> dict[float, int]:
    sizes = sorted(
        {round(b.mean_size, 1) for p in pages for b in p.blocks if _is_heading_candidate(b, body)},
        reverse=True,
    )
    return {size: min(i + 1, 6) for i, size in enumerate(sizes)}


def _repeated_bands(pages: list[_PageData]) -> dict[str, set[str]]:
    if len(pages) < 2:
        return {}
    seen: dict[str, dict[str, set[int]]] = defaultdict(lambda: defaultdict(set))
    for page in pages:
        for block in page.blocks:
            band = _band(block, page.height)
            if band:
                seen[band][_repeat_key(block.text)].add(page.number)
    threshold = max(2, 0.5 * len(pages))
    return {
        band: {key for key, numbers in keys.items() if len(numbers) >= threshold}
        for band, keys in seen.items()
    }


class PdfExtractor:
    def __init__(self, path: str, *, ocr_mode: str = "auto", ocr_dpi: int = 200) -> None:
        if ocr_mode not in ("off", "auto", "force"):
            raise ValueError("ocr_mode must be 'off', 'auto' or 'force'")
        self.path = str(path)
        self.ocr_mode = ocr_mode
        self.ocr_dpi = ocr_dpi
        self.objects: list[ExtractedObject] = []
        self._ids = _IdAllocator()
        self._order = 0
        self._warnings: list[str] = []

    # ------------------------------------------------------------------ entry

    def extract(self) -> PdfExtractionResult:
        initial_sha = sha256_of_file(self.path)
        with open_pdf(self.path) as src:
            pages = [self._collect(src.doc, i) for i in range(src.page_count)]

        body = _body_size(pages)
        repeated = _repeated_bands(pages)
        levels = _heading_levels(pages, body)
        for page in pages:
            self._emit_page(page, body, repeated, levels)
        self._link_captions()

        verify_unchanged(self.path, initial_sha)
        return self._build_result(initial_sha, pages, body)

    # ------------------------------------------------------------ collection

    def _collect(self, doc: fitz.Document, index: int) -> _PageData:
        page = doc[index]
        number = index + 1
        blocks = extract_text_blocks(page)
        images = extract_images(doc, page)
        char_count = sum(len(b.text) for b in blocks)
        data = _PageData(
            number=number,
            width=float(page.rect.width),
            height=float(page.rect.height),
            rotation=int(page.rotation),
            char_count=char_count,
            blocks=blocks,
            images=images,
        )

        scanned = is_scanned(page, char_count, images)
        if scanned or self.ocr_mode == "force":
            data.scanned = True
            if self.ocr_mode == "off":
                data.needs_manual_review = True
                data.warnings.append(f"Page {number} looks scanned; OCR is disabled.")
            else:
                try:
                    lines = ocr_page(page, dpi=self.ocr_dpi)
                    data.blocks = [_ocr_line_to_block(line) for line in lines]
                    data.ocr_used = True
                except OcrUnavailable as exc:
                    data.needs_manual_review = True
                    data.warnings.append(f"Page {number} looks scanned but OCR is unavailable: {exc}")

        try:
            data.tables = extract_tables(page)
        except Exception as exc:
            data.warnings.append(f"Table detection failed on page {number}: {exc}")

        table_boxes = [t["bbox"] for t in data.tables]
        data.blocks = [b for b in data.blocks if not any(center_inside(tb, b.bbox) for tb in table_boxes)]

        excluded = [img["bbox"] for img in images] + table_boxes
        for bbox, count in vector_regions(page, excluded):
            # PyMuPDF can merge labels on one baseline into a single block, so count lines, not blocks.
            label_count = sum(
                any(ch.isdigit() for span in line for ch in span.text)
                for b in data.blocks
                if center_inside(expand(bbox, _CHART_LABEL_MARGIN_PT), b.bbox)
                for line in b.lines
            )
            data.regions.append(_Region(bbox=bbox, drawing_count=count, chart_like=label_count >= 2))
        return data

    # --------------------------------------------------------------- emission

    def _add(
        self,
        object_type: str,
        *,
        page: int,
        content: Any = None,
        metadata: dict[str, Any] | None = None,
        relationships: dict[str, Any] | None = None,
        confidence: float = 1.0,
    ) -> ExtractedObject:
        self._order += 1
        obj = ExtractedObject(
            object_id=self._ids.next(_PREFIX[object_type]),
            source_type="pdf",
            object_type=object_type,
            object_order=self._order,
            page_number=page,
            content=content,
            metadata=metadata or {},
            relationships=relationships or {},
            confidence=confidence,
        )
        self.objects.append(obj)
        return obj

    def _emit_page(
        self,
        page: _PageData,
        body: float,
        repeated: dict[str, set[str]],
        levels: dict[float, int],
    ) -> None:
        self._add(
            "page",
            page=page.number,
            metadata={
                "width": page.width,
                "height": page.height,
                "rotation": page.rotation,
                "char_count": page.char_count,
                "scanned": page.scanned,
                "ocr_used": page.ocr_used,
                "needs_manual_review": page.needs_manual_review,
                "warnings": page.warnings,
                "coordinate_space": "PDF points, origin top-left, page rotation applied",
            },
        )
        self._warnings.extend(page.warnings)

        items: list[tuple[Box, str, Any]] = []
        items += [(b.bbox, "text", b) for b in page.blocks]
        items += [(img["bbox"], "image", img) for img in page.images]
        items += [(r.bbox, "region", r) for r in page.regions]
        items += [(t["bbox"], "table", t) for t in page.tables]

        order = reading_order([item[0] for item in items], page.width)
        for rank, idx in enumerate(order):
            bbox, kind, payload = items[idx]
            if kind == "text":
                self._emit_text(payload, page, rank, body, repeated, levels)
            elif kind == "image":
                self._add(
                    "image",
                    page=page.number,
                    content={
                        "sha256": payload["sha256"],
                        "format": payload["format"],
                        "pixel_size": payload["pixel_size"],
                    },
                    metadata={"bbox": bbox_dict(bbox), "xref": payload["xref"], "reading_order": rank},
                )
            elif kind == "region":
                object_type = "chart_candidate" if payload.chart_like else "vector_graphic"
                self._add(
                    object_type,
                    page=page.number,
                    metadata={
                        "bbox": bbox_dict(bbox),
                        "drawing_count": payload.drawing_count,
                        "reading_order": rank,
                        "needs_manual_review": payload.chart_like,
                    },
                    confidence=0.5 if payload.chart_like else 0.7,
                )
            elif kind == "table":
                self._emit_table(payload, page, rank)

    def _emit_text(
        self,
        block: TextBlock,
        page: _PageData,
        rank: int,
        body: float,
        repeated: dict[str, set[str]],
        levels: dict[float, int],
    ) -> None:
        text = block.text
        band = _band(block, page.height)
        object_type = "text_block"
        metadata_extra: dict[str, Any] = {}
        confidence = block.confidence

        if band and _repeat_key(text) in repeated.get(band, set()):
            object_type = "header" if band == "top" else "footer"
        elif match_caption(text) and looks_like_caption(text, "", False):
            caption = match_caption(text)
            object_type = "caption"
            metadata_extra = {
                "caption_kind": caption["kind"],
                "caption_label": caption["label"],
                "caption_text": caption["text"],
            }
        elif _is_heading_candidate(block, body) and round(block.mean_size, 1) in levels:
            object_type = "heading"
            metadata_extra = {"level": levels[round(block.mean_size, 1)]}
        elif block.math_ratio >= _FORMULA_MIN_MATH_RATIO and len(text) <= _FORMULA_MAX_CHARS:
            object_type = "formula_candidate"
            metadata_extra = {"math_ratio": round(block.math_ratio, 3), "needs_manual_review": True}
            confidence = min(confidence, 0.5)

        in_figure = any(center_inside(r.bbox, block.bbox) for r in page.regions)
        metadata = {
            "bbox": bbox_dict(block.bbox),
            "fonts": block.fonts,
            "mean_size": round(block.mean_size, 2),
            "bold_ratio": round(block.bold_ratio, 3),
            "line_count": block.line_count,
            "ends_with_hyphen": block.ends_with_hyphen,
            "words": block.words,
            "superscript_spans": [s.text for s in block.spans if s.superscript],
            "word_count": len(tokenize_words(text)),
            "reading_order": rank,
            "source": block.source,
            "in_figure": in_figure,
            **metadata_extra,
        }
        self._add(
            object_type,
            page=page.number,
            content=text,
            metadata=metadata,
            relationships={"parent": None},
            confidence=confidence,
        )

    def _emit_table(self, table: dict[str, Any], page: _PageData, rank: int) -> None:
        table_obj = self._add(
            "table",
            page=page.number,
            content=table["matrix"],
            metadata={
                "bbox": bbox_dict(table["bbox"]),
                "rows": table["rows"],
                "cols": table["cols"],
                "detector": "pymupdf.find_tables",
                "reading_order": rank,
            },
            relationships={"parent": None},
            confidence=0.9,
        )
        cols = table["cols"]
        cell_boxes = table["cell_boxes"]
        for r, row in enumerate(table["matrix"]):
            for c, value in enumerate(row):
                idx = r * cols + c
                box = cell_boxes[idx] if idx < len(cell_boxes) else None
                self._add(
                    "table_cell",
                    page=page.number,
                    content=value,
                    metadata={"row": r, "col": c, "bbox": bbox_dict(tuple(box)) if box else None},
                    relationships={"parent": table_obj.object_id},
                    confidence=0.9,
                )

    # ------------------------------------------------------------ post-pass

    def _body_objects(self) -> list[ExtractedObject]:
        return [o for o in self.objects if o.object_type not in _NON_BODY_TYPES]

    def _link_captions(self) -> None:
        body = self._body_objects()
        for idx, obj in enumerate(body):
            if obj.object_type != "caption":
                continue
            targets = _CAPTION_TARGETS.get(obj.metadata.get("caption_kind", ""), set())
            best: ExtractedObject | None = None
            best_dist = _CAPTION_WINDOW + 1
            for j in range(max(0, idx - _CAPTION_WINDOW), min(len(body), idx + _CAPTION_WINDOW + 1)):
                cand = body[j]
                if j == idx or cand.object_type not in targets or cand.relationships.get("caption"):
                    continue
                if abs(j - idx) < best_dist:
                    best, best_dist = cand, abs(j - idx)
            obj.relationships["captions"] = best.object_id if best else None
            if best is not None:
                best.relationships["caption"] = obj.object_id

    # --------------------------------------------------------------- result

    def _build_result(self, initial_sha: str, pages: list[_PageData], body: float) -> PdfExtractionResult:
        counts = dict(Counter(o.object_type for o in self.objects))
        words = sum(int(o.metadata.get("word_count", 0)) for o in self.objects if o.object_type in ("text_block", "heading", "caption"))
        warnings = list(self._warnings)

        orphans = [o.object_id for o in self.objects if o.object_type == "caption" and not o.relationships.get("captions")]
        if orphans:
            warnings.append("Captions with no adjacent figure, table or formula: " + ", ".join(orphans))
        chart_count = counts.get("chart_candidate", 0)
        if chart_count:
            warnings.append(f"{chart_count} chart candidate(s) detected from vector graphics. Data is not extracted yet.")
        formula_count = counts.get("formula_candidate", 0)
        if formula_count:
            warnings.append(f"{formula_count} formula candidate(s) detected from math fonts and symbols. Needs manual review.")
        repeated_count = counts.get("header", 0) + counts.get("footer", 0)
        if repeated_count:
            warnings.append(f"{repeated_count} repeated header/footer block(s) separated from body text.")

        needs_review = sum(1 for o in self.objects if o.metadata.get("needs_manual_review"))

        info = PdfDocumentInfo(
            extractor_version=EXTRACTOR_VERSION,
            source_sha256=initial_sha,
            page_count=len(pages),
            body_font_size=body,
            total_objects=len(self.objects),
            object_counts=counts,
            total_words=words,
            scanned_pages=[p.number for p in pages if p.scanned],
            ocr_pages=[p.number for p in pages if p.ocr_used],
            needs_manual_review_count=needs_review,
            warnings=warnings,
        )
        return PdfExtractionResult(document_info=info, objects=self.objects)


def _ocr_line_to_block(line: dict[str, Any]) -> TextBlock:
    from .text import TextSpan

    bbox = tuple(float(v) for v in line["bbox"])
    span = TextSpan(text=line["text"], size=max(1.0, bbox[3] - bbox[1]), font="ocr")
    return TextBlock(
        bbox=bbox,
        lines=[[span]],
        words=[{"text": w, "bbox": None} for w in line["text"].split()],
        source="ocr",
        confidence=float(line["confidence"]),
    )
