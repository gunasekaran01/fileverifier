"""Alignment units: one comparable item per extracted object.

Table cells, page markers and in-figure labels are not separate units. Tables
are compared as a whole, and figure labels belong to the figure.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.models.extraction import ExtractedObject

from .normalize import comparison_key, normalize_text

DOCX_KIND = {
    "paragraph": "paragraph",
    "heading": "heading",
    "caption": "caption",
    "reference": "reference",
    "footnote": "footnote",
    "equation": "equation",
    "table": "table",
    "image": "image",
    "chart": "chart",
    "header": "header",
    "footer": "footer",
}
PDF_KIND = {
    "text_block": "paragraph",
    "heading": "heading",
    "caption": "caption",
    "formula_candidate": "equation",
    "table": "table",
    "image": "image",
    "chart_candidate": "chart",
    "vector_graphic": "chart",
    "header": "header",
    "footer": "footer",
}


@dataclass
class Unit:
    side: str            # "docx" or "pdf"
    object_id: str
    kind: str            # normalized kind shared by both sides
    raw: str             # normalized visible text
    text: str            # comparison key (raw without a leading label)
    page: int | None = None
    aspect: float | None = None   # width / height, for figures
    sha256: str | None = None     # image bytes hash, for figures


def _matrix_text(matrix: Any) -> str:
    rows = matrix or []
    return "\n".join(" | ".join(str(cell or "") for cell in row) for row in rows)


def _aspect(width: float | None, height: float | None) -> float | None:
    if width and height and height > 0:
        return width / height
    return None


def _bbox_aspect(meta: dict[str, Any]) -> float | None:
    bbox = meta.get("bbox") or {}
    width = (bbox.get("x1") or 0) - (bbox.get("x0") or 0)
    height = (bbox.get("y1") or 0) - (bbox.get("y0") or 0)
    return _aspect(width, height)


def _payload(obj: ExtractedObject, side: str, caption_text: dict[str, str]) -> tuple[str, float | None, str | None]:
    kind = obj.object_type
    content = obj.content

    if kind == "table":
        return _matrix_text(content), None, None

    if kind == "equation":
        if isinstance(content, dict):
            return str(content.get("linear", "")), None, None
        return str(content or ""), None, None

    if kind == "image":
        if side == "docx":
            info = content or {}
            aspect = _aspect(info.get("width_pt"), info.get("height_pt"))
            return "", aspect, info.get("sha256")
        aspect = _bbox_aspect(obj.metadata)
        return "", aspect, (content or {}).get("sha256")

    if kind in ("chart", "chart_candidate", "vector_graphic"):
        raw = caption_text.get(obj.object_id, "")
        if not raw and side == "docx" and isinstance(content, dict):
            raw = normalize_text(str(content.get("title") or ""))
        aspect = _bbox_aspect(obj.metadata) if side == "pdf" else None
        return raw, aspect, None

    return (content if isinstance(content, str) else ""), None, None


def build_units(objects: list[ExtractedObject], side: str) -> list[Unit]:
    """Units for one document, in document order. Objects without a kind mapping are skipped."""
    kind_map = DOCX_KIND if side == "docx" else PDF_KIND

    caption_text: dict[str, str] = {}
    for obj in objects:
        if obj.object_type == "caption" and isinstance(obj.content, str):
            target = obj.relationships.get("captions")
            if target:
                caption_text[target] = normalize_text(obj.content)

    units: list[Unit] = []
    for obj in sorted(objects, key=lambda o: o.object_order):
        kind = kind_map.get(obj.object_type)
        if kind is None:
            continue
        if side == "pdf" and obj.object_type == "text_block" and obj.metadata.get("in_figure"):
            continue  # labels inside a figure are compared with the figure, not as text
        raw, aspect, sha = _payload(obj, side, caption_text)
        raw_norm = normalize_text(raw)
        units.append(
            Unit(
                side=side,
                object_id=obj.object_id,
                kind=kind,
                raw=raw_norm,
                text=comparison_key(raw_norm),
                page=obj.page_number if side == "pdf" else None,
                aspect=aspect,
                sha256=sha,
            )
        )
    return units
