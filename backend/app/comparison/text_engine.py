"""Text comparison: word-level diff of aligned text, missing and extra paragraphs, superscripts.

Words are compared exactly after NFKC and line-break normalization, so case,
punctuation and digits all count. Each change is classified and located in the
PDF using the word boxes from the PDF extraction.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from rapidfuzz import fuzz

from app.models.alignment import AlignmentPair
from app.models.extraction import ExtractedObject

from .context import ComparisonContext
from .findings import FindingFactory
from .util import as_box, is_number, numbers_in, strip_punct, union_boxes

ENGINE = "text"
TEXT_KINDS = {"paragraph", "heading", "caption", "reference", "footnote"}
MISSING_PARAGRAPH_CRITICAL_WORDS = 30
EXTRA_PARAGRAPH_MIN_WORDS = 3
HIGH_SIMILARITY = 0.9
MEDIUM_SIMILARITY = 0.75
SEQUENCE_METHODS = {"sequence", "moved"}


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind in TEXT_KINDS and pair.method != "header_footer":
            _compare_pair(ctx, f, pair)

    for item in ctx.unmatched("docx", TEXT_KINDS):
        unit = ctx.docx_units.get(item.object_id)
        if unit is None:
            continue
        words = len(unit.text.split())
        f.add(
            category="text",
            error_type="missing_paragraph",
            status="MISSING",
            severity="critical" if words >= MISSING_PARAGRAPH_CRITICAL_WORDS else "major",
            confidence=0.8,
            engine=ENGINE,
            description=f"{item.kind.capitalize()} of {words} word(s) from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
            expected=unit.raw,
        )

    for item in ctx.unmatched("pdf", {"paragraph"}):
        unit = ctx.pdf_units.get(item.object_id)
        obj = ctx.pdf.get(item.object_id)
        if unit is None or obj is None:
            continue
        tokens = unit.text.split()
        if len(tokens) < EXTRA_PARAGRAPH_MIN_WORDS or all(is_number(t) for t in tokens):
            continue  # page numbers and similar furniture
        f.add(
            category="text",
            error_type="extra_paragraph",
            status="EXTRA",
            severity="major" if len(tokens) >= 10 else "minor",
            confidence=0.7,
            engine=ENGINE,
            description=f"Text of {len(tokens)} word(s) in the PDF has no counterpart in the DOCX.",
            pdf_ids=[item.object_id],
            page=item.page,
            bbox=_box(obj),
            detected=unit.raw,
        )


def _compare_pair(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    docx_objs = [ctx.docx[i] for i in pair.docx_object_ids if i in ctx.docx]
    pdf_objs = [ctx.pdf[i] for i in pair.pdf_object_ids if i in ctx.pdf]
    if not docx_objs or not pdf_objs:
        return

    a_text = " ".join(ctx.docx_units[i].text for i in pair.docx_object_ids if i in ctx.docx_units)
    b_text = " ".join(ctx.pdf_units[i].text for i in pair.pdf_object_ids if i in ctx.pdf_units)
    a_tokens = a_text.split()
    b_tokens = b_text.split()
    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    base = _pair_confidence(pair)
    pair_box = union_boxes(_box(o) for o in pdf_objs)

    if pair.order_moved:
        f.add(
            category="text",
            error_type="sequence_changed",
            status="MISMATCH",
            severity="major",
            confidence=base,
            engine=ENGINE,
            description="Paragraph appears out of order in the PDF compared with the DOCX.",
            docx_ids=pair.docx_object_ids,
            pdf_ids=pair.pdf_object_ids,
            page=page,
            bbox=pair_box,
            expected=a_text[:200],
            detected=b_text[:200],
        )

    if a_tokens != b_tokens:
        _diff_words(ctx, f, pair, a_tokens, b_tokens, pdf_objs, page, base)

    _check_superscripts(ctx, f, pair, docx_objs, pdf_objs, page, base)


def _pair_confidence(pair: AlignmentPair) -> float:
    """Ceiling for word-level findings, based on how sure the alignment is about this pair.

    The word diff itself is exact, so a changed number is strong evidence even when the
    paragraph as a whole differs a little from the PDF (for example, extra text added by
    the typesetter). Only weakly aligned pairs are capped below the confirmation threshold.
    """
    if pair.similarity >= HIGH_SIMILARITY:
        return 0.9
    if pair.similarity >= MEDIUM_SIMILARITY and pair.method in SEQUENCE_METHODS:
        return 0.85
    return 0.7


def _diff_words(
    ctx: ComparisonContext,
    f: FindingFactory,
    pair: AlignmentPair,
    a_tokens: list[str],
    b_tokens: list[str],
    pdf_objs: list[ExtractedObject],
    page: int | None,
    base: float,
) -> None:
    words = _pdf_words(pdf_objs, len(b_tokens))
    matcher = SequenceMatcher(None, a_tokens, b_tokens, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        expected = " ".join(a_tokens[i1:i2])
        detected = " ".join(b_tokens[j1:j2])
        error_type, severity, conf = _classify(tag, a_tokens[i1:i2], b_tokens[j1:j2])
        status = {"delete": "MISSING", "insert": "EXTRA"}.get(tag, "MISMATCH")
        f.add(
            category="text",
            error_type=error_type,
            status=status,
            severity=severity,
            confidence=min(conf, base),
            engine=ENGINE,
            description=_describe(error_type, expected, detected),
            docx_ids=pair.docx_object_ids,
            pdf_ids=pair.pdf_object_ids,
            page=page,
            bbox=_token_box(words, pdf_objs, j1, j2),
            expected=expected or None,
            detected=detected or None,
        )


def _classify(tag: str, a_seg: list[str], b_seg: list[str]) -> tuple[str, str, float]:
    if tag == "delete":
        return "missing_words", ("major" if len(a_seg) >= 3 else "minor"), 0.9
    if tag == "insert":
        return "extra_words", ("major" if len(b_seg) >= 3 else "minor"), 0.9

    expected = " ".join(a_seg)
    detected = " ".join(b_seg)
    nums_a = numbers_in(a_seg)
    nums_b = numbers_in(b_seg)
    if (nums_a or nums_b) and nums_a != nums_b:
        return "changed_number", "critical", 0.95
    if expected.casefold() == detected.casefold():
        return "case_mismatch", "minor", 0.9
    if strip_punct(expected).casefold() == strip_punct(detected).casefold():
        return "punctuation_mismatch", "minor", 0.9
    # PDF kerning often splits a word ("W ord") or joins two ("ofthe"). The letters match,
    # so this is most likely layout, not a changed word: route it to manual review.
    if expected.replace(" ", "").casefold() == detected.replace(" ", "").casefold():
        return "spacing_difference", "minor", 0.7
    if fuzz.ratio(expected, detected) >= 80:
        return "spelling_difference", "minor", 0.85
    return "replaced_words", "major", 0.9


def _describe(error_type: str, expected: str, detected: str) -> str:
    labels = {
        "missing_words": "Words missing from the PDF",
        "extra_words": "Extra words in the PDF",
        "changed_number": "Number changed",
        "case_mismatch": "Letter case differs",
        "punctuation_mismatch": "Punctuation differs",
        "spelling_difference": "Spelling differs",
        "spacing_difference": "Spacing differs",
        "replaced_words": "Wording differs",
    }
    return f"{labels.get(error_type, error_type)}: expected '{expected}', found '{detected}'."


def _check_superscripts(
    ctx: ComparisonContext,
    f: FindingFactory,
    pair: AlignmentPair,
    docx_objs: list[ExtractedObject],
    pdf_objs: list[ExtractedObject],
    page: int | None,
    base: float,
) -> None:
    expected_sup: list[str] = []
    for obj in docx_objs:
        for span in obj.metadata.get("runs", []) or []:
            if (span.get("format") or {}).get("vert_align") == "superscript":
                text = str(span.get("text", "")).replace(" ", "").strip()
                if text:
                    expected_sup.append(text)
    if not expected_sup:
        return

    pdf_sup = "".join(
        s.replace(" ", "")
        for obj in pdf_objs
        for s in obj.metadata.get("superscript_spans", []) or []
    )
    for text in expected_sup:
        if text not in pdf_sup:
            f.add(
                category="text",
                error_type="superscript_mismatch",
                status="MISMATCH",
                severity="critical",
                confidence=min(0.85, base),
                engine=ENGINE,
                description=f"'{text}' is set as a superscript in the DOCX but is not a superscript in the PDF.",
                docx_ids=pair.docx_object_ids,
                pdf_ids=pair.pdf_object_ids,
                page=page,
                bbox=union_boxes(_box(o) for o in pdf_objs),
                expected=text,
            )


def _pdf_words(objs: list[ExtractedObject], total_tokens: int) -> list[dict[str, Any]] | None:
    """Word boxes in token order, usable only when they line up one-to-one with the tokens."""
    words: list[dict[str, Any]] = []
    for obj in objs:
        words.extend(obj.metadata.get("words") or [])
    return words if len(words) == total_tokens else None


def _token_box(
    words: list[dict[str, Any]] | None,
    objs: list[ExtractedObject],
    j1: int,
    j2: int,
) -> dict[str, float] | None:
    if words is not None and j2 > j1:
        boxes = [words[k].get("bbox") for k in range(j1, min(j2, len(words)))]
        box = union_boxes(b for b in boxes if b)
        if box:
            return box
    return union_boxes(_box(o) for o in objs)


def _box(obj: ExtractedObject) -> dict[str, float] | None:
    box = as_box(obj.metadata.get("bbox"))
    if box is None:
        return None
    return {"x0": box[0], "y0": box[1], "x1": box[2], "y1": box[3]}
