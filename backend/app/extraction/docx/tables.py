"""Table structure: rows, cells, spans, merges and header rows.

Cell text comes from a callback supplied by the engine, so paragraph and
equation handling stays in one place.
"""

from __future__ import annotations

from typing import Any, Callable

from lxml import etree

from .ns import find, findall, w_attr

CellReader = Callable[[etree._Element], dict[str, Any]]


def parse_table(tbl: etree._Element, read_cell: CellReader) -> dict[str, Any]:
    props = find(tbl, "w:tblPr")
    style = w_attr(find(props, "w:tblStyle"), "val")
    grid_cols = len(findall(tbl, "w:tblGrid/w:gridCol"))

    matrix: list[list[str]] = []
    cells: list[dict[str, Any]] = []
    header_rows = 0
    merged_cells = 0
    nested_tables = 0

    for row_index, tr in enumerate(findall(tbl, "w:tr")):
        is_header = find(find(tr, "w:trPr"), "w:tblHeader") is not None
        if is_header:
            header_rows += 1
        row_text: list[str] = []
        col = 0
        for tc in findall(tr, "w:tc"):
            tc_pr = find(tc, "w:tcPr")
            span = int(w_attr(find(tc_pr, "w:gridSpan"), "val") or 1)
            v_merge = None
            vm = find(tc_pr, "w:vMerge")
            if vm is not None:
                v_merge = w_attr(vm, "val") or "continue"
                merged_cells += 1
            content = read_cell(tc)
            nested_tables += content["nested_tables"]
            cells.append(
                {
                    "row": row_index,
                    "col": col,
                    "grid_span": span,
                    "v_merge": v_merge,
                    "is_header": is_header,
                    "text": content["text"],
                    "equations": content["equations"],
                    "unsupported": content["unsupported"],
                    "drawings": content["drawings"],
                    "nested_tables": content["nested_tables"],
                }
            )
            row_text.append(content["text"])
            col += span
        matrix.append(row_text)

    max_cols = max((len(r) for r in matrix), default=0)
    return {
        "style": style,
        "rows": len(matrix),
        "cols": grid_cols or max_cols,
        "header_rows": header_rows,
        "merged_cells": merged_cells,
        "nested_tables": nested_tables,
        "matrix": matrix,
        "cells": cells,
    }
