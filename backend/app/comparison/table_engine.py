"""Table comparison: cell by cell, with row and column structure, order and captions.

Rows are matched with a sequence diff on their text, so a missing or extra row
does not shift every later cell into a false mismatch.
"""

from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from rapidfuzz import fuzz

from app.alignment.normalize import normalize_text
from app.models.alignment import AlignmentPair
from app.models.extraction import ExtractedObject

from .context import ComparisonContext
from .findings import FindingFactory
from .util import box_dict_or_none, is_number, numbers_in, to_number

ENGINE = "table"
ROW_SEP = "\x1f"


def run(ctx: ComparisonContext, f: FindingFactory) -> None:
    for pair in ctx.alignment.pairs:
        if pair.kind == "table":
            _compare_pair(ctx, f, pair)

    for item in ctx.unmatched("docx", {"table"}):
        obj = ctx.docx.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="table",
            error_type="missing_table",
            status="MISSING",
            severity="critical",
            confidence=0.75,
            engine=ENGINE,
            description="Table from the DOCX was not found in the PDF.",
            docx_ids=[item.object_id],
            expected=_flatten(obj.content)[:300],
        )

    for item in ctx.unmatched("pdf", {"table"}):
        obj = ctx.pdf.get(item.object_id)
        if obj is None:
            continue
        f.add(
            category="table",
            error_type="extra_table",
            status="EXTRA",
            severity="major",
            confidence=0.6,
            engine=ENGINE,
            description="Table in the PDF has no counterpart in the DOCX.",
            pdf_ids=[item.object_id],
            page=item.page,
            bbox=box_dict_or_none(obj.metadata.get("bbox")),
            detected=_flatten(obj.content)[:300],
        )


def _compare_pair(ctx: ComparisonContext, f: FindingFactory, pair: AlignmentPair) -> None:
    a_obj = ctx.docx.get(pair.docx_object_ids[0])
    b_obj = ctx.pdf.get(pair.pdf_object_ids[0])
    if a_obj is None or b_obj is None:
        return

    a_mat = _matrix(a_obj.content)
    b_mat = _matrix(b_obj.content)
    page = pair.pdf_pages[0] if pair.pdf_pages else pair.docx_estimated_page
    table_box = box_dict_or_none(b_obj.metadata.get("bbox"))
    ids = dict(docx_ids=pair.docx_object_ids, pdf_ids=pair.pdf_object_ids, page=page)

    _check_captions(ctx, f, a_obj, b_obj, ids)

    a_cols = max((len(r) for r in a_mat), default=0)
    b_cols = max((len(r) for r in b_mat), default=0)
    if a_cols > b_cols:
        f.add(
            category="table", error_type="missing_column", status="MISMATCH", severity="critical",
            confidence=0.75, engine=ENGINE, bbox=table_box,
            description=f"PDF table has {b_cols} column(s); DOCX has {a_cols}.",
            expected=str(a_cols), detected=str(b_cols), **ids,
        )
    elif b_cols > a_cols:
        f.add(
            category="table", error_type="extra_column", status="EXTRA", severity="major",
            confidence=0.7, engine=ENGINE, bbox=table_box,
            description=f"PDF table has {b_cols} column(s); DOCX has {a_cols}.",
            expected=str(a_cols), detected=str(b_cols), **ids,
        )

    a_keys = [ROW_SEP.join(r) for r in a_mat]
    b_keys = [ROW_SEP.join(r) for r in b_mat]
    if a_keys != b_keys and sorted(a_keys) == sorted(b_keys):
        f.add(
            category="table", error_type="incorrect_cell_order", status="MISMATCH", severity="major",
            confidence=0.8, engine=ENGINE, bbox=table_box,
            description="Table rows appear in a different order in the PDF.", **ids,
        )
        return

    header_rows = int(a_obj.metadata.get("header_rows") or 0)
    row_pairs: list[tuple[int, int]] = []
    matcher = SequenceMatcher(None, a_keys, b_keys, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            row_pairs.extend(zip(range(i1, i2), range(j1, j2)))
            continue
        if tag == "replace":
            n = min(i2 - i1, j2 - j1)
            row_pairs.extend(zip(range(i1, i1 + n), range(j1, j1 + n)))
            i1, j1 = i1 + n, j1 + n
        for i in range(i1, i2):
            _missing_row(f, a_mat[i], i, ids)
        for j in range(j1, j2):
            _extra_row(f, b_mat[j], j, b_obj, ids, table_box)

    for ia, ib in row_pairs:
        _compare_row(ctx, f, a_mat[ia], b_mat[ib], ia, ib, header_rows, b_obj, ids)


def _compare_row(
    ctx: ComparisonContext,
    f: FindingFactory,
    row_a: list[str],
    row_b: list[str],
    ia: int,
    ib: int,
    header_rows: int,
    b_obj: ExtractedObject,
    ids: dict[str, Any],
) -> None:
    for c in range(min(len(row_a), len(row_b))):
        va, vb = row_a[c], row_b[c]
        if va == vb:
            continue
        cell = ctx.pdf_cells.get((b_obj.object_id, ib, c))
        bbox = box_dict_or_none(cell.metadata.get("bbox")) if cell is not None else None
        label = f"row {ia + 1}, column {c + 1}"

        if ia < header_rows:
            error_type, severity, conf = "incorrect_header", "major", 0.8
        elif is_number(va) and is_number(vb) and to_number(va) != to_number(vb):
            error_type, severity, conf = "changed_cell_value", "critical", 0.9
        elif fuzz.ratio(va, vb) >= 90:
            error_type, severity, conf = "changed_cell_value", "minor", 0.85
        else:
            error_type, severity, conf = "changed_cell_value", "major", 0.85

        f.add(
            category="table", error_type=error_type, status="MISMATCH", severity=severity,
            confidence=conf, engine=ENGINE, bbox=bbox,
            description=f"Cell at {label}: expected '{va}', found '{vb}'.",
            expected=va, detected=vb, **ids,
        )


def _missing_row(f: FindingFactory, row: list[str], index: int, ids: dict[str, Any]) -> None:
    severity = "critical" if numbers_in(row) else "major"
    f.add(
        category="table", error_type="missing_row", status="MISSING", severity=severity,
        confidence=0.75, engine=ENGINE,
        description=f"Row {index + 1} from the DOCX is missing in the PDF.",
        expected=" | ".join(row), **ids,
    )


def _extra_row(
    f: FindingFactory,
    row: list[str],
    index: int,
    b_obj: ExtractedObject,
    ids: dict[str, Any],
    table_box: dict[str, float] | None,
) -> None:
    f.add(
        category="table", error_type="extra_row", status="EXTRA", severity="major",
        confidence=0.7, engine=ENGINE, bbox=table_box,
        description=f"Row {index + 1} in the PDF has no counterpart in the DOCX.",
        detected=" | ".join(row), **ids,
    )


def _check_captions(
    ctx: ComparisonContext,
    f: FindingFactory,
    a_obj: ExtractedObject,
    b_obj: ExtractedObject,
    ids: dict[str, Any],
) -> None:
    a_cap = ctx.caption_for(a_obj.object_id, "docx")
    b_cap = ctx.caption_for(b_obj.object_id, "pdf")
    if a_cap is not None and b_cap is None:
        f.add(
            category="table", error_type="missing_table_caption", status="MISSING", severity="major",
            confidence=0.7, engine=ENGINE,
            description="Table caption present in the DOCX is missing in the PDF.",
            expected=str(a_cap.content or ""), **ids,
        )


def _matrix(content: Any) -> list[list[str]]:
    rows = content if isinstance(content, list) else []
    return [[normalize_text(str(cell)) for cell in row] for row in rows]


def _flatten(content: Any) -> str:
    rows = content if isinstance(content, list) else []
    return "\n".join(" | ".join(str(c) for c in row) for row in rows)
