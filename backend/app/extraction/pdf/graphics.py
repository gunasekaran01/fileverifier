"""Images, vector graphic regions and scanned-page detection."""

from __future__ import annotations

from typing import Any

import fitz

from app.core.integrity import sha256_of_bytes

from .geometry import Box, area, center, cluster, height, union, width

MIN_IMAGE_PT = 8.0
MIN_DRAWINGS_FOR_REGION = 3
MIN_REGION_AREA_PT2 = 200.0
# Bars and markers in a chart are often separated by gaps of 10-20 pt.
# Drawings closer than this are treated as one figure.
REGION_CLUSTER_GAP_PT = 24.0
# Drawings thinner than this are rules, underlines or table borders. They are never figures.
RULE_MAX_THICKNESS_PT = 2.0


def extract_images(doc: fitz.Document, page: fitz.Page) -> list[dict[str, Any]]:
    images: list[dict[str, Any]] = []
    for info in page.get_image_info(xrefs=True):
        bbox = tuple(float(v) for v in info["bbox"])
        if width(bbox) < MIN_IMAGE_PT or height(bbox) < MIN_IMAGE_PT:
            continue  # decorative slivers and rules are not figures

        xref = int(info.get("xref") or 0)
        sha: str | None = None
        fmt: str | None = None
        if xref > 0:
            try:
                extracted = doc.extract_image(xref)
                data = extracted.get("image", b"")
                sha = sha256_of_bytes(data) if data else None
                fmt = extracted.get("ext")
            except Exception:
                pass  # some embedded streams cannot be decoded; keep the placement anyway

        images.append(
            {
                "bbox": bbox,
                "xref": xref,
                "sha256": sha,
                "format": fmt,
                "pixel_size": [info.get("width"), info.get("height")],
            }
        )
    return images


def is_scanned(page: fitz.Page, char_count: int, images: list[dict[str, Any]]) -> bool:
    """A page is treated as scanned when it has almost no text and an image covers most of it."""
    if char_count >= 25:
        return False
    page_area = page.rect.width * page.rect.height
    if page_area <= 0:
        return False
    covered = sum(area(img["bbox"]) for img in images)
    return covered >= 0.5 * page_area


def vector_regions(page: fitz.Page, excluded: list[Box]) -> list[tuple[Box, int]]:
    """Clusters of vector drawing commands that likely form a figure or chart.

    Drawings inside images or tables are excluded, so table rules are not
    reported as figures.
    """
    page_w, page_h = page.rect.width, page.rect.height
    boxes: list[Box] = []
    for drawing in page.get_drawings():
        rect = drawing.get("rect")
        if rect is None:
            continue
        box: Box = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        if width(box) >= 0.95 * page_w and height(box) >= 0.95 * page_h:
            continue  # full-page background
        if width(box) < 0.5 and height(box) < 0.5:
            continue  # dot or hairline
        if min(width(box), height(box)) < RULE_MAX_THICKNESS_PT:
            continue  # a rule or underline (for example under a heading), not a figure
        cx, cy = center(box)
        if any(e[0] <= cx <= e[2] and e[1] <= cy <= e[3] for e in excluded):
            continue
        boxes.append(box)

    regions: list[tuple[Box, int]] = []
    for group in cluster(boxes, pad=REGION_CLUSTER_GAP_PT):
        if len(group) < MIN_DRAWINGS_FOR_REGION:
            continue
        bbox = union(boxes[i] for i in group)
        if area(bbox) < MIN_REGION_AREA_PT2:
            continue
        regions.append((bbox, len(group)))
    return regions
