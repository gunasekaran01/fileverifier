from app.alignment import align_documents
from app.comparison import compare_documents
from app.comparison.findings import CONFIRM_THRESHOLD, FindingFactory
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


def run(docx, pdf):
    alignment = align_documents(docx, pdf)
    return compare_documents(docx, pdf, alignment)


def findings_of(result, error_type):
    return [f for f in result.findings if f.error_type == error_type]


def test_changed_number_is_critical_confirmed_mismatch():
    docx = [dobj("P-1", "paragraph", "The sample size is 120 participants in the study.", 1)]
    pdf = [pobj("PB-1", "text_block", "The sample size is 130 participants in the study.", 1, 1)]
    result = run(docx, pdf)
    found = findings_of(result, "changed_number")
    assert len(found) == 1
    assert found[0].status == "MISMATCH"
    assert found[0].severity == "critical"
    assert found[0].expected == "120"
    assert found[0].detected == "130"
    assert found[0].page_number == 1


def test_missing_paragraph_is_reported_as_missing():
    docx = [
        dobj("P-1", "paragraph", "The method was validated in the laboratory with care.", 1),
        dobj("P-2", "paragraph", "Delta paragraph exists only in the word document and nowhere in the layout.", 2),
    ]
    pdf = [pobj("PB-1", "text_block", "The method was validated in the laboratory with care.", 1, 1)]
    result = run(docx, pdf)
    missing = findings_of(result, "missing_paragraph")
    assert len(missing) == 1
    assert missing[0].status == "MISSING"
    assert missing[0].docx_object_ids == ["P-2"]


def test_punctuation_difference_is_minor():
    docx = [dobj("P-1", "paragraph", "The method was validated in the laboratory.", 1)]
    pdf = [pobj("PB-1", "text_block", "The method was validated in the laboratory", 1, 1)]
    result = run(docx, pdf)
    found = findings_of(result, "punctuation_mismatch")
    assert len(found) == 1
    assert found[0].severity == "minor"


def test_case_difference_is_minor():
    docx = [dobj("P-1", "paragraph", "Results show a clear gain across all groups.", 1)]
    pdf = [pobj("PB-1", "text_block", "results show a clear gain across all groups.", 1, 1)]
    result = run(docx, pdf)
    found = findings_of(result, "case_mismatch")
    assert len(found) == 1
    assert found[0].severity == "minor"


def test_superscript_declared_in_docx_but_not_in_pdf_is_critical():
    docx = [
        dobj(
            "P-1",
            "paragraph",
            "The energy is mc2 in this simple model of motion.",
            1,
            metadata={
                "runs": [
                    {"text": "The energy is mc", "format": {}, "link": None},
                    {"text": "2", "format": {"vert_align": "superscript"}, "link": None},
                    {"text": " in this simple model of motion.", "format": {}, "link": None},
                ]
            },
        )
    ]
    pdf = [
        pobj(
            "PB-1",
            "text_block",
            "The energy is mc2 in this simple model of motion.",
            1,
            1,
            metadata={"superscript_spans": []},
        )
    ]
    result = run(docx, pdf)
    found = findings_of(result, "superscript_mismatch")
    assert len(found) == 1
    assert found[0].severity == "critical"
    assert found[0].status == "MISMATCH"


def test_formula_superscript_from_omml_structure_is_flagged():
    structure = {
        "op": "seq",
        "items": [
            {
                "op": "sup",
                "base": {"op": "text", "text": "x"},
                "sup": {"op": "text", "text": "2"},
            }
        ],
    }
    docx = [
        dobj(
            "EQ-1",
            "equation",
            {"latex": "x^2", "linear": "x2", "structure": structure, "unsupported": []},
            1,
            metadata={"number": None},
        )
    ]
    pdf = [pobj("PB-1", "text_block", "x2", 1, 1, metadata={"superscript_spans": []})]
    result = run(docx, pdf)
    found = findings_of(result, "superscript_mismatch")
    assert len(found) == 1
    assert found[0].category == "formula"
    assert found[0].severity == "critical"


def test_missing_formula_is_routed_to_review_and_keeps_intended_severity():
    docx = [dobj("EQ-1", "equation", {"latex": "a+b", "linear": "a+b", "structure": {}, "unsupported": []}, 1)]
    result = run(docx, [])
    found = findings_of(result, "missing_formula")
    assert len(found) == 1
    assert found[0].status == "NEEDS_MANUAL_REVIEW"
    assert found[0].severity == "needs_manual_review"
    assert found[0].severity_if_confirmed == "critical"


def test_changed_numeric_table_cell_is_critical():
    docx = [
        dobj(
            "T-1",
            "table",
            [["Sample", "Value"], ["A", "3.5"]],
            1,
            metadata={"header_rows": 1},
        )
    ]
    pdf = [pobj("PT-1", "table", [["Sample", "Value"], ["A", "3.9"]], 1, 1)]
    result = run(docx, pdf)
    found = findings_of(result, "changed_cell_value")
    assert len(found) == 1
    assert found[0].severity == "critical"
    assert found[0].expected == "3.5"
    assert found[0].detected == "3.9"


def test_missing_table_row_is_reported():
    docx = [
        dobj(
            "T-1",
            "table",
            [["Sample", "Value"], ["A", "3.5"], ["B", "4.1"]],
            1,
            metadata={"header_rows": 1},
        )
    ]
    pdf = [pobj("PT-1", "table", [["Sample", "Value"], ["A", "3.5"]], 1, 1)]
    result = run(docx, pdf)
    assert findings_of(result, "missing_row")


def test_replaced_image_is_routed_to_review():
    docx = [dobj("IMG-1", "image", {"width_pt": 100, "height_pt": 50, "sha256": "aaa"}, 1)]
    pdf = [
        pobj(
            "IMG-1",
            "image",
            {"sha256": "bbb"},
            1,
            1,
            metadata={"bbox": {"x0": 0, "y0": 0, "x1": 200, "y1": 100}},
        )
    ]
    result = run(docx, pdf)
    found = findings_of(result, "replaced_image")
    assert len(found) == 1
    assert found[0].status == "NEEDS_MANUAL_REVIEW"
    assert found[0].severity_if_confirmed == "major"


def test_section_number_mismatch_is_confirmed():
    docx = [dobj("H-1", "heading", "Methods", 1, metadata={"level": 1, "section_number": "3.2"})]
    pdf = [pobj("PH-1", "heading", "3.3 Methods", 1, 1, metadata={"level": 1})]
    result = run(docx, pdf)
    found = findings_of(result, "section_number_mismatch")
    assert len(found) == 1
    assert found[0].status == "MISMATCH"
    assert found[0].expected == "3.2"
    assert found[0].detected == "3.3"


def test_chart_label_missing_from_pdf_is_routed_to_review():
    docx = [
        dobj(
            "CH-1",
            "chart",
            {
                "title": "Sales",
                "series": [{"name": "2025", "categories": ["Q1", "Q2"], "values": [10.0, 12.5]}],
                "data_labels_shown": False,
            },
            1,
        )
    ]
    region = {"x0": 300, "y0": 200, "x1": 480, "y1": 320}
    pdf = [
        pobj("CC-1", "chart_candidate", None, 1, 1, metadata={"bbox": region}),
        pobj(
            "PB-Q1",
            "text_block",
            "Q1",
            2,
            1,
            metadata={"in_figure": True, "bbox": {"x0": 310, "y0": 300, "x1": 330, "y1": 310}},
        ),
    ]
    result = run(docx, pdf)
    found = findings_of(result, "chart_label_missing")
    assert len(found) == 1
    assert found[0].expected == "Q2"
    assert found[0].status == "NEEDS_MANUAL_REVIEW"


def test_gating_routes_low_confidence_to_review():
    factory = FindingFactory()
    finding = factory.add(
        category="text",
        error_type="replaced_words",
        status="MISMATCH",
        severity="major",
        confidence=CONFIRM_THRESHOLD - 0.1,
        engine="test",
        description="test",
    )
    assert finding.status == "NEEDS_MANUAL_REVIEW"
    assert finding.severity == "needs_manual_review"
    assert finding.severity_if_confirmed == "major"


def test_matched_paragraph_produces_no_findings():
    text = "The method was validated in the laboratory with care."
    result = run([dobj("P-1", "paragraph", text, 1)], [pobj("PB-1", "text_block", text, 1, 1)])
    assert result.findings == []
    assert result.object_statuses[0].match_status == "MATCHED"
