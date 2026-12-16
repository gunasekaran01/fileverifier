"""Formula comparison: symbol-level diff, superscripts from OMML structure, equation numbers.

Equations are compared on the linear text of the OMML (for example "x2"), not on
the PDF's rendered glyph positions. Superscripts are checked against the OMML
structure: each superscript the DOCX declares must be a superscript in the PDF.

Subscripts cannot be confirmed from PDF text alone, so they are routed to manual review.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.models.alignment import AlignmentPair
from app.models.extraction import ExtractedObject

from .context import ComparisonContext
from .findings import FindingFactory
from .util import script_texts, union_boxes

ENGINE = "formula"
EQ_NUMBER_RE = re.compile(r"\(\s*(\d+(?:\.\d+)*)\s*\)\s*$")
BRACKETS = set("()[]{}")
_CANDIDATE_CONFIDENCE = 0.55  # PDF side is a heuristic candidate, not a confirmed formula
_CONFIRMED_CONFIDENCE = 0.85


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind == "equation":
            _compare_pair(ctx, f, pair)

    for item in ctx.unmatched("docx", {"equation"}):
        unit = ctx.docx_units.get(item.object_id)
        if unit is None:
            continue
        f.add(
            category="formula",
            error_type="missing_formula",
            status="MISSING",
            severity="critical",
            confidence=0.75,
            engine=ENGINE,
            description="Equation from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
            expected=unit.raw,
        )

    for item in ctx.unmatched("pdf", {"equation"}):
        unit = ctx.pdf_units.get(item.object_id)
        obj = ctx.pdf.get(item.object_id)
        if unit is None or obj is None:
            continue
        f.add(
            category="formula",
            error_type="extra_formula",
            status="EXTRA",
            severity="major",
            confidence=0.4,
            engine=ENGINE,
            description="Formula candidate in the PDF has no equation in the DOCX. Verify manually.",
            pdf_ids=[item.object_id],
            page=item.page,
            bbox=obj.metadata.get("bbox"),
            detected=unit.raw,
        )


def _compare_pair(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    a_id = pair.docx_object_ids[0]
    a_obj = ctx.docx.get(a_id)
    a_unit = ctx.docx_units.get(a_id)
    b_objs = [ctx.pdf[i] for i in pair.pdf_object_ids if i in ctx.pdf]
    if a_obj is None or a_unit is None or not b_objs:
        return

    candidate = any(o.object_type == "formula_candidate" for o in b_objs)
    conf = _CANDIDATE_CONFIDENCE if candidate else _CONFIRMED_CONFIDENCE
    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    bbox = union_boxes(_bbox(o) for o in b_objs)
    b_raw = " ".join(ctx.pdf_units[i].raw for i in pair.pdf_object_ids if i in ctx.pdf_units)

    a_text = EQ_NUMBER_RE.sub("", a_unit.raw).strip()
    b_text = EQ_NUMBER_RE.sub("", b_raw).strip()
    _check_number(f, a_obj, b_raw, pair, page, bbox, conf)

    structure = a_obj.content.get("structure") if isinstance(a_obj.content, dict) else None
    _check_scripts(f, structure, b_objs, pair, page, bbox, conf)

    a_compact = a_text.replace(" ", "")
    b_compact = b_text.replace(" ", "")
    if a_compact == b_compact:
        return

    matcher = SequenceMatcher(None, a_compact, b_compact, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        seg_a = a_compact[i1:i2]
        seg_b = b_compact[j1:j2]
        error_type, status, severity = _classify(tag, seg_a, seg_b)
        f.add(
            category="formula",
            error_type=error_type,
            status=status,
            severity=severity,
            confidence=conf,
            engine=ENGINE,
            description=_describe(error_type, seg_a, seg_b),
            docx_ids=pair.docx_object_ids,
            pdf_ids=pair.pdf_object_ids,
            page=page,
            bbox=bbox,
            expected=seg_a or None,
            detected=seg_b or None,
        )


def _classify(tag: str, seg_a: str, seg_b: str) -> tuple[str, str, str]:
    if tag == "delete":
        return "missing_symbol", "MISSING", ("critical" if _symbolic(seg_a) else "major")
    if tag == "insert":
        return "extra_symbol", "EXTRA", "major"
    if any(c in BRACKETS for c in seg_a + seg_b):
        return "bracket_mismatch", "MISMATCH", "critical"
    critical = _symbolic(seg_a + seg_b) or any(c.isdigit() for c in seg_a + seg_b)
    return "symbol_mismatch", "MISMATCH", ("critical" if critical else "major")


def _symbolic(text: str) -> bool:
    for ch in text:
        code = ord(ch)
        if 0x0370 <= code <= 0x03FF or 0x2200 <= code <= 0x22FF or ch in "+-=<>\u00b1\u00d7\u00f7":
            return True
    return False


def _describe(error_type: str, seg_a: str, seg_b: str) -> str:
    labels = {
        "missing_symbol": "Symbol missing from the PDF formula",
        "extra_symbol": "Extra symbol in the PDF formula",
        "bracket_mismatch": "Bracket differs in the PDF formula",
        "symbol_mismatch": "Symbol differs in the PDF formula",
    }
    return f"{labels.get(error_type, error_type)}: expected '{seg_a}', found '{seg_b}'."


def _check_number(
    f: FindingFactory,
    a_obj: ExtractedObject,
    b_raw: str,
    pair: AlignmentPair,
    page: int | None,
    bbox: dict[str, float] | None,
    conf: float,
) -> None:
    expected = a_obj.metadata.get("number")
    if not expected:
        return
    match = EQ_NUMBER_RE.search(b_raw)
    detected = match.group(1) if match else None
    if detected == expected:
        return
    error_type = "equation_number_mismatch" if detected else "equation_number_missing"
    f.add(
        category="formula",
        error_type=error_type,
        status="MISMATCH" if detected else "MISSING",
        severity="major",
        confidence=conf,
        engine=ENGINE,
        description=f"Equation number expected ({expected}), found ({detected or 'none'}).",
        docx_ids=pair.docx_object_ids,
        pdf_ids=pair.pdf_object_ids,
        page=page,
        bbox=bbox,
        expected=str(expected),
        detected=detected,
    )


def _check_scripts(
    f: FindingFactory,
    structure: object,
    b_objs: list[ExtractedObject],
    pair: AlignmentPair,
    page: int | None,
    bbox: dict[str, float] | None,
    conf: float,
) -> None:
    pdf_sup = "".join(
        s.replace(" ", "") for o in b_objs for s in o.metadata.get("superscript_spans", []) or []
    )
    for text in script_texts(structure, "sup"):
        key = text.replace(" ", "")
        if key and key not in pdf_sup:
            f.add(
                category="formula",
                error_type="superscript_mismatch",
                status="MISMATCH",
                severity="critical",
                confidence=conf,
                engine=ENGINE,
                description=f"Superscript '{text}' in the equation is not superscripted in the PDF.",
                docx_ids=pair.docx_object_ids,
                pdf_ids=pair.pdf_object_ids,
                page=page,
                bbox=bbox,
                expected=text,
            )

    for text in script_texts(structure, "sub"):
        f.add(
            category="formula",
            error_type="subscript_unverified",
            status="NEEDS_MANUAL_REVIEW",
            severity="needs_manual_review",
            confidence=0.4,
            engine=ENGINE,
            description=f"Subscript '{text}' cannot be confirmed from PDF text. Verify visually.",
            docx_ids=pair.docx_object_ids,
            pdf_ids=pair.pdf_object_ids,
            page=page,
            bbox=bbox,
            expected=text,
        )


def _bbox(obj: ExtractedObject) -> dict[str, float] | None:
    return obj.metadata.get("bbox") if isinstance(obj.metadata.get("bbox"), dict) else None
