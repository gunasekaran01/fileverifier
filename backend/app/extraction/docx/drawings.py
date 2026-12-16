"""Drawings: pictures, charts and shapes anchored in a paragraph (DrawingML and legacy VML)."""

from __future__ import annotations

import io
import posixpath
import re
from typing import Any

from lxml import etree

from app.core.integrity import sha256_of_bytes

from .ns import NS, find, local_name, qn
from .package import DocxPackage, Relationship

_EMU_PER_PT = 12700
_VML_WIDTH_RE = re.compile(r"width:\s*([\d.]+)pt")
_VML_HEIGHT_RE = re.compile(r"height:\s*([\d.]+)pt")


def _emu_to_pt(value: str | None) -> float | None:
    try:
        return round(int(value) / _EMU_PER_PT, 2) if value is not None else None
    except ValueError:
        return None


def _pixel_size(data: bytes) -> list[int] | None:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            return [img.width, img.height]
    except Exception:  # not every embedded picture is a raster Pillow can open
        return None


def parse_drawing(el: etree._Element, pkg: DocxPackage, rels: dict[str, Relationship]) -> dict[str, Any]:
    info: dict[str, Any] = {
        "kind": "shape",
        "placement": None,
        "name": "",
        "alt_text": "",
        "width_pt": None,
        "height_pt": None,
        "rel_id": None,
        "part": None,
        "format": None,
        "sha256": None,
        "pixel_size": None,
    }

    if local_name(el) == "drawing":
        container = el.find("wp:inline", NS)
        info["placement"] = "inline"
        if container is None:
            container = el.find("wp:anchor", NS)
            info["placement"] = "anchor"
        if container is None:
            return info
        extent = find(container, "wp:extent")
        if extent is not None:
            info["width_pt"] = _emu_to_pt(extent.get("cx"))
            info["height_pt"] = _emu_to_pt(extent.get("cy"))
        doc_pr = find(container, "wp:docPr")
        if doc_pr is not None:
            info["name"] = doc_pr.get("name", "")
            info["alt_text"] = doc_pr.get("descr", "") or doc_pr.get("title", "")
        graphic = container.find(".//a:graphicData", NS)
        if graphic is None:
            return info
        chart = graphic.find("c:chart", NS)
        if chart is not None:
            info["kind"] = "chart"
            info["rel_id"] = chart.get(qn("r", "id"))
        else:
            blip = graphic.find(".//a:blip", NS)
            if blip is not None:
                info["kind"] = "image"
                info["rel_id"] = blip.get(qn("r", "embed"))
    else:  # legacy VML picture (w:pict)
        imagedata = el.find(".//v:imagedata", NS)
        if imagedata is not None:
            info["kind"] = "image"
            info["rel_id"] = imagedata.get(qn("r", "id"))
            info["alt_text"] = imagedata.get("title", "")
        shape = el.find(".//v:shape", NS)
        style = shape.get("style", "") if shape is not None else ""
        width = _VML_WIDTH_RE.search(style)
        height = _VML_HEIGHT_RE.search(style)
        info["width_pt"] = float(width.group(1)) if width else None
        info["height_pt"] = float(height.group(1)) if height else None

    rel = rels.get(info["rel_id"]) if info["rel_id"] else None
    if rel is not None and not rel.external:
        info["part"] = rel.target
        if info["kind"] == "image" and pkg.has(rel.target):
            data = pkg.bytes(rel.target)
            info["sha256"] = sha256_of_bytes(data)
            info["format"] = posixpath.splitext(rel.target)[1].lstrip(".").lower()
            info["pixel_size"] = _pixel_size(data)
    return info
