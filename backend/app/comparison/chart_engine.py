"""Chart comparison.

The DOCX gives the real chart data (series, categories, values). The PDF only
gives vector drawings and nearby text. So a chart can be verified only as far as
its labels and values appear as text in the PDF. Everything else is routed to
manual review, and the report says so.
"""

from __future__ import annotations

from typing import Any

from rapidfuzz import fuzz

from app.alignment.normalize import normalize_text
from app.extraction.pdf.geometry import center_inside, expand
from app.models.alignment import AlignmentPair
from app.models.extraction import ExtractedObject

from .context import ComparisonContext
from .findings import FindingFactory
from .util import as_box, is_number, to_number

ENGINE = "chart"
LABEL_MARGIN_PT = 20.0
CAPTION_SIMILARITY = 80


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind == "chart":
            _compare_pair(ctx, f, pair)

    for item in ctx.unmatched("docx", {"chart"}):
        obj = ctx.docx.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="chart",
            error_type="missing_chart",
            status="MISSING",
            severity="critical",
            confidence=0.75,
            engine=ENGINE,
            description="Chart from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
            expected=str((obj.content or {}).get("title") or "chart"),
        )

    for item in ctx.unmatched("pdf", {"chart"}):
        obj = ctx.pdf.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="chart",
            error_type="extra_chart",
            status="EXTRA",
            severity="major",
            confidence=0.4,
            engine=ENGINE,
            description="Vector graphic in the PDF has no chart in the DOCX. Verify manually.",
            pdf_ids=[item.object_id],
            page=item.page,
            bbox=_bbox(obj),
        )


def _compare_pair(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    a_obj = ctx.docx.get(pair.docx_object_ids[0])
    b_obj = ctx.pdf.get(pair.pdf_object_ids[0])
    if a_obj is None or b_obj is None:
        return

    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    region = _bbox(b_obj)
    ids = dict(docx_ids=pair.docx_object_ids, pdf_ids=pair.pdf_object_ids, page=page, bbox=region)

    f.add(
        category="chart",
        error_type="chart_type_unverified",
        status="NEEDS_MANUAL_REVIEW",
        severity="needs_manual_review",
        confidence=0.4,
        engine=ENGINE,
        description="Chart type cannot be confirmed from PDF drawings. Check the chart type visually.",
        **ids,
    )

    content = a_obj.content if isinstance(a_obj.content, dict) else {}
    series = content.get("series") or []
    labels = _labels_near(ctx, b_obj, region)
    joined = " | ".join(labels).casefold()

    seen: set[str] = set()
    for s in series:
        for category in s.get("categories") or []:
            if not isinstance(category, str) or is_number(category.strip()):
                continue
            key = normalize_text(category).casefold()
            if not key or key in seen:
                continue
            seen.add(key)
            if key not in joined:
                f.add(
                    category="chart",
                    error_type="chart_label_missing",
                    status="MISMATCH",
                    severity="major",
                    confidence=0.75,
                    engine=ENGINE,
                    description=f"Category label '{category}' was not found near the chart in the PDF.",
                    expected=category,
                    **ids,
                )

    values = [v for s in series for v in (s.get("values") or []) if isinstance(v, (int, float))]
    if values and content.get("data_labels_shown"):
        tokens = {to_number(t) for label in labels for t in label.split() if is_number(t)}
        for value in values:
            if float(value) not in tokens:
                f.add(
                    category="chart",
                    error_type="chart_value_mismatch",
                    status="MISMATCH",
                    severity="critical",
                    confidence=0.65,
                    engine=ENGINE,
                    description=f"Data value {value:g} from the DOCX chart is not shown in the PDF.",
                    expected=f"{value:g}",
                    **ids,
                )
    elif values:
        f.add(
            category="chart",
            error_type="chart_value_unverified",
            status="NEEDS_MANUAL_REVIEW",
            severity="needs_manual_review",
            confidence=0.4,
            engine=ENGINE,
            description="Chart values are not shown as labels in the PDF, so they cannot be verified automatically.",
            **ids,
        )

    _check_caption(ctx, f, a_obj, b_obj, ids)


def _check_caption(
    ctx: ComparisonContext,
    f: FindingFactory,
    a_obj: ExtractedObject,
    b_obj: ExtractedObject,
    ids: dict[str, Any],
) -> None:
    a_cap = ctx.caption_for(a_obj.object_id, "docx")
    b_cap = ctx.caption_for(b_obj.object_id, "pdf")
    if a_cap is None:
        return
    if b_cap is None:
        f.add(
            category="chart", error_type="missing_chart_caption", status="MISSING", severity="major",
            confidence=0.7, engine=ENGINE,
            description="Chart caption present in the DOCX is missing in the PDF.",
            expected=str(a_cap.content or ""), **ids,
        )
        return
    a_text = normalize_text(str(a_cap.content or ""))
    b_text = normalize_text(str(b_cap.content or ""))
    if fuzz.ratio(a_text, b_text) < CAPTION_SIMILARITY:
        f.add(
            category="chart", error_type="chart_caption_mismatch", status="MISMATCH", severity="major",
            confidence=0.75, engine=ENGINE,
            description="Chart caption text differs between the DOCX and the PDF.",
            expected=a_text, detected=b_text, **ids,
        )


def _labels_near(ctx: ComparisonContext, obj: ExtractedObject, region: dict[str, float] | None) -> list[str]:
    box = as_box(region)
    if box is None:
        return []
    zone = expand(box, LABEL_MARGIN_PT)
    labels: list[str] = []
    for label in ctx.pdf_figure_labels:
        if label.page_number != obj.page_number:
            continue
        label_box = as_box(label.metadata.get("bbox"))
        if label_box and center_inside(zone, label_box):
            labels.append(normalize_text(str(label.content or "")))
    return labels


def _bbox(obj: ExtractedObject) -> dict[str, float] | None:
    box = as_box(obj.metadata.get("bbox"))
    if box is None:
        return None
    return {"x0": box[0], "y0": box[1], "x1": box[2], "y1": box[3]}
