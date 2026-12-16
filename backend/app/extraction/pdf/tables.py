"""Table detection with PyMuPDF's find_tables.

Only ruled and aligned tables are found by this detector. Other detectors (for
example pdfplumber) are a planned cross-check, not part of this phase.
"""

from __future__ import annotations

from typing import Any

import fitz


def extract_tables(page: fitz.Page) -> list[dict[str, Any]]:
    # Use drawn lines only. The default strategy also treats filled rectangles
    # (chart bars, shaded boxes) as table cells, which hides charts from detection.
    try:
        finder = page.find_tables(strategy="lines_strict")
    except TypeError:  # older PyMuPDF without the strategy argument
        finder = page.find_tables()
    tables: list[dict[str, Any]] = []
    for table in finder.tables:
        raw_matrix = table.extract()
        matrix = [["" if cell is None else str(cell) for cell in row] for row in raw_matrix]
        cols = max((len(row) for row in matrix), default=0)

        # A real table has at least 2x2 cells and some text in it. Filled bars or
        # empty rectangles are reported as tables by find_tables, so they are dropped here.
        non_empty = sum(1 for row in matrix for cell in row if cell.strip())
        if len(matrix) < 2 or cols < 2 or non_empty < 2 or non_empty / (len(matrix) * cols) < 0.25:
            continue

        cell_boxes: list[list[float] | None] = []
        for cell in getattr(table, "cells", []) or []:
            cell_boxes.append(None if cell is None else [float(v) for v in cell])

        tables.append(
            {
                "bbox": tuple(float(v) for v in table.bbox),
                "matrix": matrix,
                "rows": len(matrix),
                "cols": cols,
                "cell_boxes": cell_boxes,
            }
        )
    return tables
