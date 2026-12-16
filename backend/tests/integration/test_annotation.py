import fitz
import pytest

from app.annotation.annotate import BADGE_RADIUS_PT, GREEN, RED, annotate_pdf
from app.core.integrity import sha256_of_file
from app.models.errors import BoundingBox, DetectedError


@pytest.fixture
def source_pdf(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), "The value is 42 in this sentence.", fontsize=11)
    doc.new_page(width=595, height=842).insert_text((72, 100), "Page two text.", fontsize=11)
    path = tmp_path / "typeset.pdf"
    doc.save(path)
    doc.close()
    return path


def _error(eid, page, *, box=True, severity="critical"):
    return DetectedError(
        error_id=eid,
        category="text",
        error_type="changed_number",
        severity=severity,
        page_number=page,
        expected_content="42",
        detected_content="24",
        coordinates=BoundingBox(x0=72, y0=85, x1=200, y1=105) if box else None,
        confidence=0.95,
        description="Number changed.",
    )


def _drawings_with_color(page, color):
    def same(c):
        return c is not None and len(c) == 3 and all(abs(x - y) < 0.01 for x, y in zip(c, color))

    return [d for d in page.get_drawings() if same(d.get("color")) or same(d.get("fill"))]


def test_writes_new_file_and_leaves_source_unchanged(source_pdf, tmp_path):
    before = sha256_of_file(source_pdf)
    out = tmp_path / "out" / "verified_document_annotated.pdf"
    report = annotate_pdf(source_pdf, [_error("ERR-001", 1)], out)

    assert sha256_of_file(source_pdf) == before
    assert out.exists()
    assert report.annotated_ids == ["ERR-001"]
    assert report.source_sha256 == before


def test_issue_is_boxed_in_red_on_the_right_page(source_pdf, tmp_path):
    out = tmp_path / "annotated.pdf"
    annotate_pdf(source_pdf, [_error("ERR-001", 2)], out)

    doc = fitz.open(out)
    try:
        red = _drawings_with_color(doc[1], RED)
        assert red, "the issue should be drawn in red on page 2"
        issue_box = fitz.Rect(72, 85, 200, 105)
        assert any(d["rect"].intersects(issue_box) for d in red)
        assert not _drawings_with_color(doc[0], RED), "page 1 has no issue"
    finally:
        doc.close()


def test_pages_without_issues_get_a_green_tick(source_pdf, tmp_path):
    out = tmp_path / "annotated.pdf"
    report = annotate_pdf(source_pdf, [_error("ERR-001", 2)], out)

    doc = fitz.open(out)
    try:
        assert report.clean_pages == [1]
        assert _drawings_with_color(doc[0], GREEN), "page 1 should carry the tick"
        assert not _drawings_with_color(doc[1], GREEN), "page 2 has an issue and no tick"
    finally:
        doc.close()


def test_review_items_are_dashed_and_do_not_earn_a_tick(source_pdf, tmp_path):
    out = tmp_path / "annotated.pdf"
    report = annotate_pdf(source_pdf, [_error("ERR-001", 1, severity="needs_manual_review")], out)

    doc = fitz.open(out)
    try:
        assert report.clean_pages == [2]
        boxes = [d for d in _drawings_with_color(doc[0], RED) if d.get("dashes") not in (None, "[] 0")]
        assert boxes, "a manual-review item should be a dashed red box"
        assert not _drawings_with_color(doc[0], GREEN)
    finally:
        doc.close()


def test_badge_is_a_red_circle(source_pdf, tmp_path):
    out = tmp_path / "annotated.pdf"
    annotate_pdf(source_pdf, [_error("ERR-001", 1)], out)

    doc = fitz.open(out)
    try:
        circles = [d for d in _drawings_with_color(doc[0], RED) if d["items"][0][0] == "c"]
        assert circles, "the badge is drawn as a circle"
        assert any(abs(d["rect"].width - 2 * BADGE_RADIUS_PT) < 1.0 for d in circles)
    finally:
        doc.close()


def test_error_without_box_gets_corner_badge(source_pdf, tmp_path):
    report = annotate_pdf(source_pdf, [_error("ERR-002", 1, box=False)], tmp_path / "a.pdf")
    assert report.unlocated_ids == ["ERR-002"]


def test_page_out_of_range_is_skipped(source_pdf, tmp_path):
    report = annotate_pdf(source_pdf, [_error("ERR-003", 9)], tmp_path / "b.pdf")
    assert report.skipped_ids == ["ERR-003"]
    assert report.clean_pages == [1, 2]


def test_refuses_to_write_over_the_source(source_pdf):
    with pytest.raises(ValueError):
        annotate_pdf(source_pdf, [], source_pdf)


def test_refuses_to_overwrite_existing_output(source_pdf, tmp_path):
    out = tmp_path / "exists.pdf"
    out.write_bytes(b"x")
    with pytest.raises(FileExistsError):
        annotate_pdf(source_pdf, [], out)
