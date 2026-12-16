"""Structure comparison: headings (order, level, section number), caption numbering, headers and footers.

Heading levels in the PDF come from font size, so a level difference is routed
to manual review rather than reported as a confirmed error.
"""

from __future__ import annotations

import re
from typing import Any

from app.models.alignment import AlignmentPair
from app.models.extraction import ExtractedObject

from .context import ComparisonContext
from .findings import FindingFactory
from .util import box_dict_or_none

ENGINE = "structure"
SECTION_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,4})\.?\s")
HEADER_FOOTER_SIMILARITY = 0.9


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind == "heading":
            _heading(ctx, f, pair)
        elif pair.kind == "caption":
            _caption_numbering(f, pair, ctx)
        elif pair.method == "header_footer" and pair.similarity < HEADER_FOOTER_SIMILARITY:
            f.add(
                category="structure",
                error_type="header_footer_mismatch",
                status="MISMATCH",
                severity="minor",
                confidence=0.8,
                engine=ENGINE,
                description=(
                    "Header or footer text differs between the DOCX and the PDF "
                    f"(similarity {pair.similarity:.0%})."
                ),
                docx_ids=pair.docx_object_ids,
                pdf_ids=pair.pdf_object_ids,
                page=pair.pdf_pages[0] if pair.pdf_pages else None,
            )

    for item in ctx.unmatched("docx", {"heading"}):
        f.add(
            category="structure",
            error_type="missing_heading",
            status="MISSING",
            severity="major",
            confidence=0.8,
            engine=ENGINE,
            description="Heading from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
            expected=ctx.docx_units[item.object_id].raw if item.object_id in ctx.docx_units else None,
        )

    for item in ctx.unmatched("docx", {"header", "footer"}):
        f.add(
            category="structure",
            error_type="missing_header_footer",
            status="MISSING",
            severity="minor",
            confidence=0.6,
            engine=ENGINE,
            description=f"{item.kind.capitalize()} from the DOCX is not repeated in the PDF.",
            docx_ids=[item.object_id],
        )

    for item in ctx.unmatched("pdf", {"header", "footer"}):
        f.add(
            category="structure",
            error_type="extra_header_footer",
            status="EXTRA",
            severity="minor",
            confidence=0.6,
            engine=ENGINE,
            description=f"{item.kind.capitalize()} in the PDF has no counterpart in the DOCX.",
            pdf_ids=[item.object_id],
            page=item.page,
        )


def _heading(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    a_obj = ctx.docx.get(pair.docx_object_ids[0])
    b_obj = ctx.pdf.get(pair.pdf_object_ids[0])
    if a_obj is None or b_obj is None:
        return
    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    ids = dict(
        docx_ids=pair.docx_object_ids,
        pdf_ids=pair.pdf_object_ids,
        page=page,
        bbox=box_dict_or_none(b_obj.metadata.get("bbox")),
    )

    if pair.order_moved:
        f.add(
            category="structure", error_type="heading_sequence_changed", status="MISMATCH",
            severity="major", confidence=0.8, engine=ENGINE,
            description="Heading appears out of order in the PDF compared with the DOCX.",
            expected=str(a_obj.content or ""), detected=str(b_obj.content or ""), **ids,
        )

    a_level = a_obj.metadata.get("level")
    b_level = b_obj.metadata.get("level")
    if a_level and b_level and a_level != b_level:
        f.add(
            category="structure", error_type="heading_level_changed", status="MISMATCH",
            severity="minor", confidence=0.6, engine=ENGINE,
            description=f"Heading level differs: DOCX level {a_level}, PDF level {b_level}.",
            expected=str(a_level), detected=str(b_level), **ids,
        )

    _section_number(f, a_obj, b_obj, ids)


def _section_number(
    f: FindingFactory,
    a_obj: ExtractedObject,
    b_obj: ExtractedObject,
    ids: dict[str, Any],
) -> None:
    expected = str(a_obj.metadata.get("section_number") or "").rstrip(".")
    if not expected:
        return
    match = SECTION_RE.match(str(b_obj.content or ""))
    detected = match.group(1) if match else None
    if detected == expected:
        return
    if detected:
        f.add(
            category="structure", error_type="section_number_mismatch", status="MISMATCH",
            severity="major", confidence=0.85, engine=ENGINE,
            description=f"Section number expected {expected}, found {detected}.",
            expected=expected, detected=detected, **ids,
        )
    else:
        f.add(
            category="structure", error_type="section_number_missing", status="MISSING",
            severity="major", confidence=0.7, engine=ENGINE,
            description=f"Section number {expected} is missing from the PDF heading.",
            expected=expected, **ids,
        )


def _caption_numbering(f: FindingFactory, pair: AlignmentPair, ctx: ComparisonContext) -> None:
    a_obj = ctx.docx.get(pair.docx_object_ids[0])
    b_obj = ctx.pdf.get(pair.pdf_object_ids[0])
    if a_obj is None or b_obj is None:
        return
    a_label = a_obj.metadata.get("caption_label")
    b_label = b_obj.metadata.get("caption_label")
    if a_label and b_label and a_label != b_label:
        f.add(
            category="structure", error_type="caption_numbering_error", status="MISMATCH",
            severity="major", confidence=0.8, engine=ENGINE,
            description=f"Caption number expected {a_label}, found {b_label}.",
            expected=str(a_label), detected=str(b_label),
            docx_ids=pair.docx_object_ids, pdf_ids=pair.pdf_object_ids,
            page=pair.pdf_pages[0] if pair.pdf_pages else None,
            bbox=box_dict_or_none(b_obj.metadata.get("bbox")),
        )
