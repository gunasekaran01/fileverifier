"""Reports written as new files: error CSV, Excel workbook and Markdown summary.

Every writer refuses to overwrite an existing file. generate_reports checks all
target names before writing any of them.
"""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.models.comparison import ComparisonResult
from app.models.errors import DetectedError

COLUMNS = [
    "error_id",
    "page_number",
    "category",
    "error_type",
    "severity",
    "confidence",
    "review_status",
    "expected_content",
    "detected_content",
    "description",
    "object_id",
    "x0",
    "y0",
    "x1",
    "y1",
]
SEVERITY_ORDER = ["critical", "major", "minor", "needs_manual_review"]
SEVERITY_FILLS = {
    "critical": "F8CBAD",
    "major": "FFE699",
    "minor": "DDEBF7",
    "needs_manual_review": "D9D9D9",
}
# Text starting with these characters is treated as a formula by Excel and spreadsheet apps.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
SUMMARY_ROW_LIMIT = 20
_MAX_COLUMN_WIDTH = 60


def _row(error: DetectedError) -> list:
    c = error.coordinates
    return [
        error.error_id,
        error.page_number,
        error.category.value,
        error.error_type,
        error.severity.value,
        error.confidence,
        error.review_status.value,
        error.expected_content,
        error.detected_content,
        error.description,
        error.object_id,
        c.x0 if c else None,
        c.y0 if c else None,
        c.x1 if c else None,
        c.y1 if c else None,
    ]


def _is_formula_like(value) -> bool:
    return isinstance(value, str) and value.startswith(_FORMULA_PREFIXES)


def _new_file(path: str | Path) -> Path:
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def write_errors_csv(errors: Iterable[DetectedError], path: str | Path) -> Path:
    path = _new_file(path)
    # utf-8-sig adds a BOM so Excel reads non-ASCII text correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(COLUMNS)
        for error in errors:
            writer.writerow(["'" + v if _is_formula_like(v) else ("" if v is None else v) for v in _row(error)])
    return path


def _counts(items: Iterable, key: Callable) -> Counter:
    return Counter(key(item) for item in items)


def write_excel(errors: list[DetectedError], result: ComparisonResult, path: str | Path) -> Path:
    path = _new_file(path)
    wb = Workbook()

    ws = wb.active
    ws.title = "Errors"
    header_font = Font(bold=True)
    for col, name in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=1, column=col, value=name)
        cell.font = header_font
        cell.alignment = Alignment(vertical="top", wrap_text=True)

    for r, error in enumerate(errors, start=2):
        for col, value in enumerate(_row(error), start=1):
            cell = ws.cell(row=r, column=col)
            cell.value = value
            if _is_formula_like(value):
                cell.data_type = "s"  # store as text, never as a formula
            cell.alignment = Alignment(vertical="top", wrap_text=col in (8, 9, 10))
        severity_cell = ws.cell(row=r, column=COLUMNS.index("severity") + 1)
        fill = SEVERITY_FILLS.get(error.severity.value)
        if fill:
            severity_cell.fill = PatternFill("solid", fgColor=fill)

    ws.freeze_panes = "A2"
    if errors:
        ws.auto_filter.ref = f"A1:{ws.cell(row=1, column=len(COLUMNS)).coordinate[:-1]}{len(errors) + 1}"
    for col, name in enumerate(COLUMNS, start=1):
        longest = max([len(name)] + [len(str(ws.cell(row=r, column=col).value or "")) for r in range(2, len(errors) + 2)])
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = min(_MAX_COLUMN_WIDTH, longest + 2)

    sheet = wb.create_sheet("Summary")
    sheet.append(["Measure", "Value"])
    sheet["A1"].font = header_font
    sheet["B1"].font = header_font
    sheet.append(["Errors reported", len(errors)])
    sev = _counts(errors, lambda e: e.severity.value)
    for key in SEVERITY_ORDER:
        sheet.append([f"Severity: {key.replace('_', ' ')}", sev.get(key, 0)])
    cat = _counts(errors, lambda e: e.category.value)
    for key in sorted(cat):
        sheet.append([f"Category: {key}", cat[key]])
    s = result.summary
    for label, value in (
        ("Objects matched", s.objects_matched),
        ("Objects mismatched", s.objects_mismatched),
        ("Objects missing", s.objects_missing),
        ("Objects extra", s.objects_extra),
        ("Objects needing review", s.objects_needing_review),
    ):
        sheet.append([label, value])
    sheet.column_dimensions["A"].width = 32
    sheet.column_dimensions["B"].width = 12

    wb.save(path)
    return path


def build_summary(errors: list[DetectedError], result: ComparisonResult) -> str:
    lines = ["# Typesetting QA summary", "", f"Errors reported: **{len(errors)}**", ""]
    if not errors:
        lines += [
            "No errors were reported. This does not mean the document is correct: check the warnings below for what was not checked.",
            "",
        ]

    sev = _counts(errors, lambda e: e.severity.value)
    lines.append("## By severity")
    lines += [f"- {key.replace('_', ' ')}: {sev.get(key, 0)}" for key in SEVERITY_ORDER]
    lines.append("")

    cat = _counts(errors, lambda e: e.category.value)
    if cat:
        lines.append("## By category")
        lines += [f"- {key}: {cat[key]}" for key in sorted(cat)]
        lines.append("")

    s = result.summary
    lines += [
        "## Objects",
        f"- Matched: {s.objects_matched}",
        f"- Mismatched: {s.objects_mismatched}",
        f"- Missing from PDF: {s.objects_missing}",
        f"- Extra in PDF: {s.objects_extra}",
        f"- Needing manual review: {s.objects_needing_review}",
        "",
    ]

    critical = [e for e in errors if e.severity.value == "critical"]
    if critical:
        lines += [
            f"## Critical errors (first {min(len(critical), SUMMARY_ROW_LIMIT)} of {len(critical)})",
            "",
            "| ID | Page | Type | Expected | Detected |",
            "|---|---|---|---|---|",
        ]
        for e in critical[:SUMMARY_ROW_LIMIT]:
            cells = [e.error_id, str(e.page_number), e.error_type, e.expected_content or "", e.detected_content or ""]
            lines.append("| " + " | ".join(_table_cell(c) for c in cells) + " |")
        lines.append("")

    if result.warnings:
        lines += ["## Warnings and limits", ""]
        lines += [f"- {w}" for w in result.warnings]
        lines.append("")

    return "\n".join(lines)


def _table_cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def write_summary(errors: list[DetectedError], result: ComparisonResult, path: str | Path) -> Path:
    path = _new_file(path)
    path.write_text(build_summary(errors, result), encoding="utf-8")
    return path


def generate_reports(
    errors: list[DetectedError],
    result: ComparisonResult,
    out_dir: str | Path,
    base_name: str = "verified_document",
) -> dict[str, Path]:
    out_dir = Path(out_dir)
    targets = {
        "csv": out_dir / f"{base_name}_errors.csv",
        "excel": out_dir / f"{base_name}_report.xlsx",
        "summary": out_dir / f"{base_name}_summary.md",
    }
    existing = [p for p in targets.values() if p.exists()]
    if existing:
        raise FileExistsError("Refusing to overwrite existing report files: " + ", ".join(str(p) for p in existing))

    return {
        "csv": write_errors_csv(errors, targets["csv"]),
        "excel": write_excel(errors, result, targets["excel"]),
        "summary": write_summary(errors, result, targets["summary"]),
    }
