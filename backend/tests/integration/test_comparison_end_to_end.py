"""Full pipeline on real files: extract DOCX and PDF, align, compare.

The DOCX and PDF are built with one changed number and one missing paragraph,
so the expected findings are known in advance.
"""

import fitz
import pytest
from docx import Document

from app.alignment import align_documents
from app.comparison import compare_documents
from app.extraction.docx import extract_docx
from app.extraction.pdf import extract_pdf

DOCX_PARAGRAPHS = [
    "The sample size is 120 participants in the study.",
    "Results show a gain of 5 percent overall.",
    "The final paragraph summarises the conclusions drawn from the work.",
]
PDF_PARAGRAPHS = [
    "The sample size is 130 participants in the study.",
    "The final paragraph summarises the conclusions drawn from the work.",
]


@pytest.fixture
def paired_files(tmp_path):
    doc = Document()
    for text in DOCX_PARAGRAPHS:
        doc.add_paragraph(text)
    docx_path = tmp_path / "source.docx"
    doc.save(docx_path)

    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    y = 120
    for text in PDF_PARAGRAPHS:
        page.insert_text((72, y), text, fontsize=11, fontname="helv")
        y += 24
    pdf_path = tmp_path / "typeset.pdf"
    pdf.save(pdf_path)
    pdf.close()
    return docx_path, pdf_path


def test_changed_number_and_missing_paragraph_are_found(paired_files):
    docx_path, pdf_path = paired_files
    docx = extract_docx(docx_path)
    pdf = extract_pdf(pdf_path, ocr_mode="off")
    alignment = align_documents(docx.objects, pdf.objects)
    result = compare_documents(docx.objects, pdf.objects, alignment)

    changed = [f for f in result.findings if f.error_type == "changed_number"]
    assert len(changed) == 1
    assert changed[0].severity == "critical"
    assert changed[0].status == "MISMATCH"
    assert changed[0].expected == "120"
    assert changed[0].detected == "130"

    missing = [f for f in result.findings if f.error_type == "missing_paragraph"]
    assert len(missing) == 1
    assert "gain of 5 percent" in (missing[0].expected or "")
    assert missing[0].status == "MISSING"


def test_unchanged_paragraph_has_no_findings(paired_files):
    docx_path, pdf_path = paired_files
    docx = extract_docx(docx_path)
    pdf = extract_pdf(pdf_path, ocr_mode="off")
    alignment = align_documents(docx.objects, pdf.objects)
    result = compare_documents(docx.objects, pdf.objects, alignment)

    final_docx = next(o for o in docx.objects if (o.content or "").startswith("The final paragraph"))
    related = [f for f in result.findings if final_docx.object_id in f.docx_object_ids]
    assert related == []
    status = next(s for s in result.object_statuses if final_docx.object_id in s.docx_object_ids)
    assert status.match_status == "MATCHED"


def test_summary_counts_match_findings(paired_files):
    docx_path, pdf_path = paired_files
    docx = extract_docx(docx_path)
    pdf = extract_pdf(pdf_path, ocr_mode="off")
    alignment = align_documents(docx.objects, pdf.objects)
    result = compare_documents(docx.objects, pdf.objects, alignment)
    assert result.summary.findings_total == len(result.findings)
    assert sum(result.summary.findings_by_status.values()) == len(result.findings)
