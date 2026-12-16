"""End-to-end DOCX extraction against a document generated with python-docx."""

import io
import zipfile

import pytest
from docx import Document
from docx.shared import Inches
from lxml import etree
from PIL import Image

from app.core.integrity import sha256_of_file
from app.extraction.docx import extract_docx
from app.extraction.docx.package import DocxExtractionError

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (40, 20), (200, 30, 30)).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def sample_docx(tmp_path):
    doc = Document()
    doc.add_heading("Introduction", level=1)

    p = doc.add_paragraph("The energy is ")
    bold = p.add_run("E")
    bold.bold = True
    p.add_run("= mc")
    sup = p.add_run("2")
    sup.font.superscript = True
    p.add_run(" and Figure 1 shows the setup [1].")

    eq_para = doc.add_paragraph()
    omml = etree.fromstring(
        f'<m:oMathPara xmlns:m="{M_NS}"><m:oMath><m:sSup>'
        "<m:e><m:r><m:t>x</m:t></m:r></m:e>"
        "<m:sup><m:r><m:t>2</m:t></m:r></m:sup>"
        "</m:sSup></m:oMath></m:oMathPara>"
    )
    eq_para._p.append(omml)
    eq_para.add_run("\t(1)")

    doc.add_picture(io.BytesIO(_png_bytes()), width=Inches(1))
    doc.add_paragraph("Figure 1: Experimental setup")

    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Sample"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "A"
    table.cell(1, 1).text = "3.5"

    doc.add_heading("References", level=1)
    doc.add_paragraph("[1] Doe, J. A study of setups. Journal, 2020.")

    section = doc.sections[0]
    section.header.is_linked_to_previous = False
    section.header.paragraphs[0].text = "Running head"

    path = tmp_path / "sample.docx"
    doc.save(path)
    return path


def _by_type(result, object_type):
    return [o for o in result.objects if o.object_type == object_type]


def test_headings_and_formatting(sample_docx):
    result = extract_docx(sample_docx)

    headings = _by_type(result, "heading")
    assert [(h.content, h.metadata["level"]) for h in headings][:1] == [("Introduction", 1)]

    para = next(o for o in result.objects if (o.content or "").startswith("The energy"))
    spans = para.metadata["runs"]
    assert any(s["text"] == "E" and s["format"].get("bold") for s in spans)
    assert any(s["text"] == "2" and s["format"].get("vert_align") == "superscript" for s in spans)


def test_cross_references_and_citations_are_recorded(sample_docx):
    result = extract_docx(sample_docx)
    para = next(o for o in result.objects if (o.content or "").startswith("The energy"))
    kinds = {r["kind"] for r in para.relationships["cross_references"]}
    assert {"figure", "citation"} <= kinds


def test_display_equation_with_number(sample_docx):
    result = extract_docx(sample_docx)
    equations = _by_type(result, "equation")
    assert len(equations) == 1
    assert equations[0].content["latex"] == "x^2"
    assert equations[0].metadata["number"] == "1"
    assert equations[0].metadata["inline"] is False


def test_image_and_caption_are_linked(sample_docx):
    result = extract_docx(sample_docx)

    images = _by_type(result, "image")
    assert len(images) == 1
    assert images[0].content["sha256"] is not None
    assert images[0].content["width_pt"] == pytest.approx(72.0, abs=0.5)

    captions = _by_type(result, "caption")
    assert len(captions) == 1
    assert captions[0].metadata["caption_kind"] == "figure"
    assert captions[0].relationships["captions"] == images[0].object_id
    assert images[0].relationships["caption"] == captions[0].object_id


def test_table_matrix_and_cells(sample_docx):
    result = extract_docx(sample_docx)
    table = _by_type(result, "table")[0]
    assert table.content == [["Sample", "Value"], ["A", "3.5"]]
    cells = _by_type(result, "table_cell")
    assert len(cells) == 4
    assert all(c.relationships["parent"] == table.object_id for c in cells)


def test_reference_list_and_header(sample_docx):
    result = extract_docx(sample_docx)
    refs = _by_type(result, "reference")
    assert len(refs) == 1
    assert refs[0].metadata["reference_index"] == 1

    headers = _by_type(result, "header")
    assert any(h.content == "Running head" for h in headers)


def test_source_file_is_unchanged_and_hash_recorded(sample_docx):
    before = sha256_of_file(sample_docx)
    result = extract_docx(sample_docx)
    after = sha256_of_file(sample_docx)
    assert before == after
    assert result.document_info.source_sha256 == before
    assert result.document_info.has_tracked_changes is False


def test_non_docx_file_is_rejected(tmp_path):
    bogus = tmp_path / "fake.docx"
    bogus.write_bytes(b"this is not a zip archive")
    with pytest.raises(DocxExtractionError):
        extract_docx(bogus)


def test_zip_without_document_part_is_rejected(tmp_path):
    path = tmp_path / "empty.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("readme.txt", "no document here")
    with pytest.raises(DocxExtractionError):
        extract_docx(path)
