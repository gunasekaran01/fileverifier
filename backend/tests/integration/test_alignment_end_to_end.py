"""DOCX and PDF built from the same text, extracted and aligned end to end."""

import fitz
import pytest
from docx import Document

from app.alignment import align_documents
from app.extraction.docx import extract_docx
from app.extraction.pdf import extract_pdf

PARAGRAPHS = [
    "The quick brown fox jumps over the lazy dog near the riverbank.",
    "Second paragraph of body text describes the experimental setup in plain words.",
    "The final paragraph summarises the conclusions drawn from the study results.",
]


@pytest.fixture
def matched_pair(tmp_path):
    doc = Document()
    doc.add_heading("Introduction", level=1)
    for text in PARAGRAPHS:
        doc.add_paragraph(text)
    docx_path = tmp_path / "source.docx"
    doc.save(docx_path)

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_text((72, 80), "Introduction", fontsize=20, fontname="helv")
    y = 120
    for text in PARAGRAPHS:
        page.insert_text((72, y), text, fontsize=11, fontname="helv")
        y += 24
    pdf_path = tmp_path / "typeset.pdf"
    pdf.save(pdf_path)
    pdf.close()
    return docx_path, pdf_path


def test_body_paragraphs_align_in_order(matched_pair):
    docx_path, pdf_path = matched_pair
    docx = extract_docx(docx_path)
    pdf = extract_pdf(pdf_path, ocr_mode="off")

    result = align_documents(docx.objects, pdf.objects)

    paragraph_pairs = [p for p in result.pairs if p.kind == "paragraph"]
    assert len(paragraph_pairs) == len(PARAGRAPHS)
    assert all(p.similarity >= 0.9 for p in paragraph_pairs)
    assert all(p.method == "sequence" for p in paragraph_pairs)
    assert all(p.pdf_pages == [1] for p in paragraph_pairs)

    heading_pairs = [p for p in result.pairs if p.kind == "heading"]
    assert len(heading_pairs) == 1
    assert result.summary.heading_order_inversions == 0
    assert result.summary.unmatched_docx == 0
    assert result.summary.unmatched_pdf == 0


def test_source_files_unchanged_by_alignment(matched_pair):
    from app.core.integrity import sha256_of_file

    docx_path, pdf_path = matched_pair
    before = (sha256_of_file(docx_path), sha256_of_file(pdf_path))
    docx = extract_docx(docx_path)
    pdf = extract_pdf(pdf_path, ocr_mode="off")
    align_documents(docx.objects, pdf.objects)
    assert before == (sha256_of_file(docx_path), sha256_of_file(pdf_path))
