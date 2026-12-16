"""Full verification run on real DOCX and PDF files, with the real engines.

Checks the output set, that both sources are unchanged, and that a failed
integrity check leaves no output files behind.
"""

import fitz
import pytest
from docx import Document

from app.core import integrity
from app.core.integrity import SourceIntegrityError
from app.pipeline import run as pipeline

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


def test_run_writes_all_outputs_and_leaves_sources_unchanged(paired_files, tmp_path):
    docx_path, pdf_path = paired_files
    before = (integrity.sha256_of_file(docx_path), integrity.sha256_of_file(pdf_path))

    out = tmp_path / "results"
    run = pipeline.run_verification(docx_path, pdf_path, out, ocr_mode="off")

    assert sorted(p.name for p in out.iterdir()) == sorted(run.outputs.values())
    assert run.severity_counts.get("critical", 0) >= 1  # the changed number
    assert run.error_count >= 2  # changed number and missing paragraph
    assert (integrity.sha256_of_file(docx_path), integrity.sha256_of_file(pdf_path)) == before
    assert run.docx_sha256 == before[0]
    assert run.pdf_sha256 == before[1]


def test_failed_integrity_check_leaves_no_outputs(paired_files, tmp_path, monkeypatch):
    def fail(path, expected):
        raise SourceIntegrityError("changed")

    monkeypatch.setattr(pipeline, "verify_unchanged", fail)
    out = tmp_path / "results"
    with pytest.raises(SourceIntegrityError):
        pipeline.run_verification(*paired_files, out, ocr_mode="off")
    assert list(out.iterdir()) == []
