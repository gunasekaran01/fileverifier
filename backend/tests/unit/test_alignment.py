import pytest

from app.alignment import align_documents
from app.alignment.normalize import comparison_key, normalize_text
from app.alignment.sequence import count_inversions, weighted_lcs
from app.alignment.similarity import score
from app.alignment.units import Unit
from app.models.extraction import ExtractedObject


def dobj(oid, otype, content, order, metadata=None, relationships=None):
    return ExtractedObject(
        object_id=oid,
        source_type="docx",
        object_type=otype,
        object_order=order,
        content=content,
        metadata=metadata or {},
        relationships=relationships or {},
    )


def pobj(oid, otype, content, order, page, metadata=None, relationships=None):
    return ExtractedObject(
        object_id=oid,
        source_type="pdf",
        object_type=otype,
        object_order=order,
        page_number=page,
        content=content,
        metadata=metadata or {},
        relationships=relationships or {},
    )


ALPHA = "Alpha paragraph about cats and dogs living together in the park today."
BETA = "Beta paragraph describing rivers and mountains across the northern region."
GAMMA = "Gamma paragraph discussing computers and networks used inside modern offices."
DELTA = "Delta paragraph exists only in the word document and nowhere in the layout."
EPS = "Epsilon paragraph appears only in the typeset output as a stray line."


def test_normalize_handles_ligatures_soft_hyphens_and_line_breaks():
    assert normalize_text("\ufb01nal exam\u00adple") == "final example"
    assert normalize_text("exam-\nple") == "example"


def test_comparison_key_drops_leading_section_label():
    assert comparison_key("3.2 Methods") == "Methods"
    assert comparison_key("(a) First point") == "First point"


def test_score_rejects_incompatible_kinds():
    a = Unit(side="docx", object_id="T-1", kind="table", raw="x", text="x")
    b = Unit(side="pdf", object_id="PB-1", kind="paragraph", raw="x", text="x")
    assert score(a, b) == 0.0


def test_score_identical_text_is_one():
    a = Unit(side="docx", object_id="P-1", kind="paragraph", raw=ALPHA, text=ALPHA)
    b = Unit(side="pdf", object_id="PB-1", kind="paragraph", raw=ALPHA, text=ALPHA)
    assert score(a, b) == pytest.approx(1.0, abs=1e-6)


def test_weighted_lcs_skips_missing_unit():
    units_a = [Unit("docx", f"P-{i}", "paragraph", t, t) for i, t in enumerate([ALPHA, BETA, GAMMA])]
    units_b = [Unit("pdf", f"PB-{i}", "paragraph", t, t) for i, t in enumerate([ALPHA, GAMMA])]
    pairs = weighted_lcs(units_a, units_b, score, threshold=0.6, band=10)
    assert [(i, j) for i, j, _ in pairs] == [(0, 0), (2, 1)]


def test_count_inversions():
    assert count_inversions([1, 2, 3]) == 0
    assert count_inversions([2, 1, 3]) == 1
    assert count_inversions([3, 2, 1]) == 3


def test_engine_matches_in_order_and_detects_missing_and_extra():
    docx = [
        dobj("P-1", "paragraph", ALPHA, 1),
        dobj("P-2", "paragraph", BETA, 2),
        dobj("P-3", "paragraph", GAMMA, 3),
        dobj("P-4", "paragraph", DELTA, 4),
    ]
    pdf = [
        pobj("PB-1", "text_block", ALPHA, 1, 1),
        pobj("PB-2", "text_block", BETA, 2, 1),
        pobj("PB-3", "text_block", GAMMA, 3, 2),
        pobj("PB-4", "text_block", EPS, 4, 2),
    ]
    result = align_documents(docx, pdf)
    matched_docx = {p.docx_object_ids[0] for p in result.pairs}
    assert {"P-1", "P-2", "P-3"} <= matched_docx
    assert "P-4" not in matched_docx
    assert any(u.side == "docx" and u.object_id == "P-4" for u in result.unmatched)
    assert any(u.side == "pdf" and u.object_id == "PB-4" for u in result.unmatched)
    assert result.summary.unmatched_docx == 1
    assert result.summary.unmatched_pdf == 1


def test_moved_paragraph_is_matched_and_flagged():
    docx = [
        dobj("P-1", "paragraph", ALPHA, 1),
        dobj("P-2", "paragraph", BETA, 2),
        dobj("P-3", "paragraph", GAMMA, 3),
    ]
    # Order in the PDF: Alpha, Gamma (page 1), then Beta (page 2).
    pdf = [
        pobj("PB-1", "text_block", ALPHA, 1, 1),
        pobj("PB-2", "text_block", GAMMA, 2, 1),
        pobj("PB-3", "text_block", BETA, 3, 2),
    ]
    result = align_documents(docx, pdf)
    assert {p.docx_object_ids[0] for p in result.pairs} == {"P-1", "P-2", "P-3"}
    assert result.summary.moved >= 1
    beta_pair = next(p for p in result.pairs if p.docx_object_ids == ["P-2"])
    assert beta_pair.pdf_pages == [2]


def test_paragraph_split_across_pdf_blocks_is_merged():
    long_text = (
        "The first half of this long sentence explains the method in detail "
        "and the second half continues with results and discussion of findings."
    )
    split_at = long_text.index("and the second")
    first, second = long_text[:split_at].strip(), long_text[split_at:]
    docx = [dobj("P-1", "paragraph", long_text, 1)]
    pdf = [
        pobj("PB-1", "text_block", first, 1, 1),
        pobj("PB-2", "text_block", second, 2, 2),
    ]
    result = align_documents(docx, pdf)
    pair = next(p for p in result.pairs if p.docx_object_ids == ["P-1"])
    assert set(pair.pdf_object_ids) == {"PB-1", "PB-2"}
    assert pair.pdf_pages == [1, 2]
    assert pair.method == "merged"


def test_images_match_by_hash():
    docx = [dobj("IMG-1", "image", {"width_pt": 100, "height_pt": 50, "sha256": "abc"}, 1)]
    pdf = [
        pobj("IMG-1", "image", {"sha256": "abc"}, 1, 1, metadata={"bbox": {"x0": 0, "y0": 0, "x1": 100, "y1": 50}}),
    ]
    result = align_documents(docx, pdf)
    assert result.pairs[0].method == "image_hash"
    assert result.pairs[0].similarity == 1.0


def test_replaced_image_is_matched_by_order_and_flagged():
    docx = [dobj("IMG-1", "image", {"width_pt": 100, "height_pt": 50, "sha256": "original"}, 1)]
    pdf = [
        pobj("IMG-1", "image", {"sha256": "replacement"}, 1, 1, metadata={"bbox": {"x0": 0, "y0": 0, "x1": 300, "y1": 200}}),
    ]
    result = align_documents(docx, pdf)
    pair = result.pairs[0]
    assert pair.method == "image_geometry"
    assert pair.needs_review is True


def test_header_and_footer_paired_separately():
    docx = [dobj("HDR-1", "header", "Journal of Things", 1), dobj("P-1", "paragraph", ALPHA, 2)]
    pdf = [
        pobj("HDR-1", "header", "Journal of Things", 1, 1),
        pobj("PB-1", "text_block", ALPHA, 2, 1),
    ]
    result = align_documents(docx, pdf)
    hf = [p for p in result.pairs if p.method == "header_footer"]
    assert len(hf) == 1
    assert hf[0].docx_object_ids == ["HDR-1"]
    assert result.summary.aligned == 1


def test_in_figure_labels_are_not_compared_as_text():
    docx = [dobj("P-1", "paragraph", ALPHA, 1)]
    pdf = [
        pobj("PB-1", "text_block", ALPHA, 1, 1),
        pobj("PB-2", "text_block", "10", 2, 1, metadata={"in_figure": True}),
    ]
    result = align_documents(docx, pdf)
    # The in-figure label is excluded from the units entirely: it is neither matched nor reported as extra.
    assert not any(u.object_id == "PB-2" for u in result.unmatched)
    assert not any("PB-2" in p.pdf_object_ids for p in result.pairs)
