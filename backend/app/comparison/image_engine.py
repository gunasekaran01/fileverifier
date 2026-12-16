"""Image comparison: identity by hash, geometry, captions, and missing or extra figures.

Hashes differ when a converter re-encodes an image even though it looks the same.
So a hash mismatch alone is only a candidate replacement and is routed to review.
"""

from __future__ import annotations

from app.alignment.units import Unit
from app.models.alignment import AlignmentPair

from .context import ComparisonContext
from .findings import FindingFactory
from .util import box_dict_or_none

ENGINE = "image"
ASPECT_TOLERANCE = 0.05


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind == "image":
            _compare_pair(ctx, f, pair)

    for item in ctx.unmatched("docx", {"image"}):
        obj = ctx.docx.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="image",
            error_type="missing_image",
            status="MISSING",
            severity="critical",
            confidence=0.85,
            engine=ENGINE,
            description="Image from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
        )

    for item in ctx.unmatched("pdf", {"image"}):
        obj = ctx.pdf.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="image",
            error_type="extra_image",
            status="EXTRA",
            severity="major",
            confidence=0.7,
            engine=ENGINE,
            description="Image in the PDF has no counterpart in the DOCX.",
            pdf_ids=[item.object_id],
            page=item.page,
            bbox=box_dict_or_none(obj.metadata.get("bbox")),
        )


def _compare_pair(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    a_unit: Unit | None = ctx.docx_units.get(pair.docx_object_ids[0])
    b_unit: Unit | None = ctx.pdf_units.get(pair.pdf_object_ids[0])
    b_obj = ctx.pdf.get(pair.pdf_object_ids[0])
    a_obj = ctx.docx.get(pair.docx_object_ids[0])
    if a_unit is None or b_unit is None or b_obj is None or a_obj is None:
        return

    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    bbox = box_dict_or_none(b_obj.metadata.get("bbox"))
    ids = dict(docx_ids=pair.docx_object_ids, pdf_ids=pair.pdf_object_ids, page=page, bbox=bbox)

    if a_unit.sha256 and b_unit.sha256 and a_unit.sha256 != b_unit.sha256:
        f.add(
            category="image",
            error_type="replaced_image",
            status="MISMATCH",
            severity="major",
            confidence=0.7,
            engine=ENGINE,
            description="Image bytes differ from the DOCX. It may be replaced, or only re-encoded by the converter.",
            expected=a_unit.sha256[:12],
            detected=b_unit.sha256[:12],
            **ids,
        )

    if a_unit.aspect and b_unit.aspect:
        drift = abs(a_unit.aspect - b_unit.aspect) / max(a_unit.aspect, b_unit.aspect)
        if drift > ASPECT_TOLERANCE:
            f.add(
                category="image",
                error_type="distorted_image",
                status="MISMATCH",
                severity="major",
                confidence=0.75,
                engine=ENGINE,
                description=(
                    f"Aspect ratio differs by {drift:.0%} between the DOCX and the PDF "
                    "(distortion or cropping)."
                ),
                expected=f"{a_unit.aspect:.3f}",
                detected=f"{b_unit.aspect:.3f}",
                **ids,
            )

    docx_cap = ctx.caption_for(a_obj.object_id, "docx")
    pdf_cap = ctx.caption_for(b_obj.object_id, "pdf")
    if docx_cap is not None and pdf_cap is None:
        f.add(
            category="image",
            error_type="missing_image_caption",
            status="MISSING",
            severity="major",
            confidence=0.7,
            engine=ENGINE,
            description="Figure caption present in the DOCX is missing in the PDF.",
            expected=str(docx_cap.content or ""),
            **ids,
        )

