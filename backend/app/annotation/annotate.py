"""Write a new, annotated copy of the typeset PDF.

Marking, drawn on the page itself:
- A red box around each issue, with a red circle badge showing its number.
  Issues routed to manual review get a dashed box, so they are not mistaken for confirmed errors.
- A green tick in the top-right corner of every page that has no issue at all (confirmed or manual review).
- An issue with no known position gets its badge in the top-left corner of the page.

Details for each issue (expected, detected, confidence) are in the CSV and Excel
reports, not on the page. The source PDF is only read. Markup goes into a new
file. The source hash is checked before and after, and an existing output file is
never overwritten.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import fitz

from app.core.integrity import sha256_of_file, verify_unchanged
from app.models.errors import DetectedError, Severity

RED = (0.82, 0.0, 0.0)
GREEN = (0.05, 0.6, 0.2)
WHITE = (1.0, 1.0, 1.0)
BOX_WIDTH_PT = 1.8
TICK_WIDTH_PT = 3.0
BOX_PADDING_PT = 3.0
BADGE_RADIUS_PT = 7.5
BADGE_FONT_PT = 7.0
TICK_RADIUS_PT = 13.0
REVIEW_DASHES = "[4 2] 0"
UNLOCATED_BADGE_POINT = (24.0, 24.0)
TICK_OFFSET_PT = 36.0
_MIN_BOX_PT = 4.0


@dataclass
class AnnotationReport:
    output_path: Path
    source_sha256: str
    annotated_ids: list[str] = field(default_factory=list)
    unlocated_ids: list[str] = field(default_factory=list)  # no bounding box: badge placed in the page corner
    skipped_ids: list[str] = field(default_factory=list)  # page number outside the document
    clean_pages: list[int] = field(default_factory=list)  # pages marked with a green tick


def _badge_text(error_id: str) -> str:
    digits = error_id.rsplit("-", 1)[-1]
    return str(int(digits)) if digits.isdigit() else error_id[-3:]


def _rect_for(error: DetectedError, page: fitz.Page) -> fitz.Rect | None:
    c = error.coordinates
    if c is None:
        return None
    rect = fitz.Rect(c.x0, c.y0, c.x1, c.y1)
    if rect.width < _MIN_BOX_PT:
        rect.x0 -= _MIN_BOX_PT / 2
        rect.x1 += _MIN_BOX_PT / 2
    if rect.height < _MIN_BOX_PT:
        rect.y0 -= _MIN_BOX_PT / 2
        rect.y1 += _MIN_BOX_PT / 2
    return rect & page.rect  # keep the markup on the page


def _draw_badge(page: fitz.Page, center: fitz.Point, text: str) -> None:
    shape = page.new_shape()
    shape.draw_circle(center, BADGE_RADIUS_PT)
    shape.finish(color=RED, fill=RED, width=0)
    shape.commit()
    # Approximate centring: each digit is about 0.55 em wide at this size.
    x = center.x - len(text) * BADGE_FONT_PT * 0.55 / 2
    page.insert_text(fitz.Point(x, center.y + BADGE_FONT_PT * 0.36), text, fontsize=BADGE_FONT_PT, color=WHITE)


def _mark_issue(page: fitz.Page, error: DetectedError, badge: str) -> bool:
    """Draw the red box and badge for one issue. Returns True when the issue has a position."""
    rect = _rect_for(error, page)
    if rect is None or rect.is_empty:
        _draw_badge(page, fitz.Point(*UNLOCATED_BADGE_POINT), badge)
        return False

    box = fitz.Rect(
        rect.x0 - BOX_PADDING_PT,
        rect.y0 - BOX_PADDING_PT,
        rect.x1 + BOX_PADDING_PT,
        rect.y1 + BOX_PADDING_PT,
    ) & page.rect
    finish_args: dict = {"color": RED, "width": BOX_WIDTH_PT}
    if error.severity == Severity.NEEDS_MANUAL_REVIEW:
        finish_args["dashes"] = REVIEW_DASHES
    shape = page.new_shape()
    shape.draw_rect(box)
    shape.finish(**finish_args)
    shape.commit()

    _draw_badge(page, fitz.Point(box.x0, box.y0), badge)
    return True


def _draw_tick(page: fitz.Page) -> None:
    """A green tick in a green ring, top-right, to show the page has no confirmed issue."""
    r = page.rect
    cx, cy = r.x1 - TICK_OFFSET_PT, r.y0 + TICK_OFFSET_PT

    ring = page.new_shape()
    ring.draw_circle(fitz.Point(cx, cy), TICK_RADIUS_PT)
    ring.finish(color=GREEN, width=2.0)
    ring.commit()

    tick = page.new_shape()
    p1 = fitz.Point(cx - 6.0, cy)
    p2 = fitz.Point(cx - 1.5, cy + 5.0)
    p3 = fitz.Point(cx + 7.0, cy - 6.0)
    tick.draw_line(p1, p2)
    tick.draw_line(p2, p3)
    tick.finish(color=GREEN, width=TICK_WIDTH_PT)
    tick.commit()


def annotate_pdf(
    source: str | Path,
    errors: Iterable[DetectedError],
    output: str | Path,
) -> AnnotationReport:
    source = Path(source)
    output = Path(output)
    errors = list(errors)
    if output.resolve() == source.resolve():
        raise ValueError("Annotated output must be a new file, not the source PDF")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {output}")

    before = sha256_of_file(source)
    report = AnnotationReport(output_path=output, source_sha256=before)

    doc = fitz.open(str(source))
    try:
        # A page gets a tick only when nothing is reported on it. Items routed to manual review
        # are drawn dashed, and they also keep the tick off.
        flagged_pages: set[int] = set()
        for error in errors:
            if not 1 <= error.page_number <= doc.page_count:
                report.skipped_ids.append(error.error_id)
                continue
            page = doc[error.page_number - 1]
            if _mark_issue(page, error, _badge_text(error.error_id)):
                report.annotated_ids.append(error.error_id)
            else:
                report.unlocated_ids.append(error.error_id)
            flagged_pages.add(error.page_number)

        for number in range(1, doc.page_count + 1):
            if number not in flagged_pages:
                _draw_tick(doc[number - 1])
                report.clean_pages.append(number)

        output.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(output), garbage=3, deflate=True)
    finally:
        doc.close()

    verify_unchanged(source, before)
    return report
