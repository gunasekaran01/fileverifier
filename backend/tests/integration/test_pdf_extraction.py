"""End-to-end PDF extraction on a PDF generated with PyMuPDF."""

import io

import fitz
import pytest
from PIL import Image

from app.core.integrity import sha256_of_file
from app.extraction.pdf import extract_pdf
from app.extraction.pdf.document import PdfExtractionError


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 40), (30, 120, 200)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def sample_pdf(tmp_path):
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    page.insert_text((72, 80), "Introduction", fontsize=20, fontname="helv")
    page.insert_text((72, 120), "The quick brown fox jumps over the lazy dog.", fontsize=11, fontname="helv")
    page.insert_text((72, 140), "Second line of body text here.", fontsize=11, fontname="helv")

    page.insert_image(fitz.Rect(72, 200, 172, 300), stream=_png_bytes())
    page.insert_text((72, 390), "Figure 1: Demo image", fontsize=10, fontname="helv")

    # Vector chart with numeric labels (chart candidate).
    for x0 in (350, 400, 450):
        page.draw_rect(fitz.Rect(x0, 240, x0 + 30, 300), color=(0, 0, 0), fill=(0.2, 0.5, 0.8))
    for x0, label in ((352, "10"), (402, "20"), (452, "30")):
        page.insert_text((x0, 235), label, fontsize=7, fontname="helv")

    # Ruled table.
    xs = [300, 380, 460]
    ys = [500, 520, 540, 560]
    for y in ys:
        page.draw_line((xs[0], y), (xs[-1], y))
    for x in xs:
        page.draw_line((x, ys[0]), (x, ys[-1]))
    page.insert_text((305, 515), "Name", fontsize=9, fontname="helv")
    page.insert_text((385, 515), "Score", fontsize=9, fontname="helv")
    page.insert_text((305, 535), "Ann", fontsize=9, fontname="helv")
    page.insert_text((385, 535), "42", fontsize=9, fontname="helv")

    path = tmp_path / "sample.pdf"
    doc.save(path)
    doc.close()
    return path


def _by_type(result, object_type):
    return [o for o in result.objects if o.object_type == object_type]


def test_pages_and_headings(sample_pdf):
    result = extract_pdf(sample_pdf, ocr_mode="off")
    pages = _by_type(result, "page")
    assert len(pages) == 1
    assert pages[0].metadata["width"] == pytest.approx(595, abs=0.5)

    headings = _by_type(result, "heading")
    assert any(h.content == "Introduction" and h.metadata["level"] == 1 for h in headings)


def test_body_text_block_with_word_positions(sample_pdf):
    result = extract_pdf(sample_pdf, ocr_mode="off")
    body = [o for o in _by_type(result, "text_block") if "quick brown fox" in (o.content or "")]
    assert len(body) == 1
    block = body[0]
    assert block.page_number == 1
    assert block.source_type == "pdf"
    assert block.metadata["bbox"]["x0"] == pytest.approx(72, abs=2)
    assert any(w["text"] == "fox" for w in block.metadata["words"])


def test_image_is_hashed_and_caption_linked(sample_pdf):
    result = extract_pdf(sample_pdf, ocr_mode="off")
    images = _by_type(result, "image")
    assert len(images) == 1
    assert images[0].content["sha256"] is not None

    captions = _by_type(result, "caption")
    assert len(captions) == 1
    assert captions[0].metadata["caption_kind"] == "figure"
    assert captions[0].relationships["captions"] == images[0].object_id


def test_vector_chart_is_a_candidate_not_a_confirmed_chart(sample_pdf):
    result = extract_pdf(sample_pdf, ocr_mode="off")
    candidates = _by_type(result, "chart_candidate")
    assert candidates, "expected the labelled bar drawing to be a chart candidate"
    assert candidates[0].metadata["needs_manual_review"] is True
    assert candidates[0].confidence <= 0.5


def test_ruled_table_is_detected(sample_pdf):
    result = extract_pdf(sample_pdf, ocr_mode="off")
    tables = _by_type(result, "table")
    assert tables, "expected the ruled table to be detected"
    flat = [cell for row in tables[0].content for cell in row]
    assert "Score" in flat and "42" in flat
    assert len(_by_type(result, "table_cell")) >= 4


def test_source_pdf_is_unchanged(sample_pdf):
    before = sha256_of_file(sample_pdf)
    result = extract_pdf(sample_pdf, ocr_mode="off")
    after = sha256_of_file(sample_pdf)
    assert before == after
    assert result.document_info.source_sha256 == before
    assert result.document_info.page_count == 1


def test_non_pdf_is_rejected(tmp_path):
    bogus = tmp_path / "fake.pdf"
    bogus.write_bytes(b"plain text, not a pdf")
    with pytest.raises(PdfExtractionError):
        extract_pdf(bogus, ocr_mode="off")
