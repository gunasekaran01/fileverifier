"""Chart extraction: type, title, axes, legend and series data from chart XML.

Data is read from the chart's cached values, and from the embedded workbook
when one exists, so comparisons use the actual numbers rather than the image.
"""

from __future__ import annotations

import io
from typing import Any

from lxml import etree

from app.core.integrity import sha256_of_bytes

from .ns import NS, find, local_name, qn
from .package import PARSER, DocxPackage

_CHART_TYPES = {
    "barChart": "bar",
    "bar3DChart": "bar3d",
    "lineChart": "line",
    "line3DChart": "line3d",
    "pieChart": "pie",
    "pie3DChart": "pie3d",
    "doughnutChart": "doughnut",
    "areaChart": "area",
    "area3DChart": "area3d",
    "scatterChart": "scatter",
    "bubbleChart": "bubble",
    "radarChart": "radar",
    "stockChart": "stock",
    "surfaceChart": "surface",
}
_AXIS_KINDS = ("catAx", "valAx", "dateAx", "serAx")


def _text(el: etree._Element | None) -> str | None:
    """Concatenated text of a chart element (c:v cached values and a:t runs)."""
    if el is None:
        return None
    parts = [t.text for t in el.iter() if local_name(t) in ("v", "t") and t.text]
    return "".join(parts) or None


def _coerce(text: str) -> float | str:
    try:
        return float(text)
    except (TypeError, ValueError):
        return text


def _values(el: etree._Element | None) -> list[Any]:
    if el is None:
        return []
    points: dict[int, float | str] = {}
    for pt in el.iter(qn("c", "pt")):
        idx = int(pt.get("idx", "0"))
        v = pt.find("c:v", NS)
        points[idx] = _coerce(v.text or "") if v is not None else ""
    if not points:
        return []
    return [points.get(i) for i in range(max(points) + 1)]


def _show_value(dlbls: etree._Element | None) -> bool:
    if dlbls is None:
        return False
    show = dlbls.find("c:showVal", NS)
    return show is not None and show.get("val") in ("1", "true")


def parse_chart_xml(xml: bytes) -> dict[str, Any]:
    root = etree.fromstring(xml, PARSER)
    chart = root.find("c:chart", NS)
    if chart is None:
        raise ValueError("chart part has no c:chart element")

    plot = chart.find("c:plotArea", NS)
    chart_types: list[dict[str, Any]] = []
    axes: list[dict[str, Any]] = []
    series: list[dict[str, Any]] = []
    plot_labels = False

    if plot is not None:
        plot_labels = _show_value(plot.find("c:dLbls", NS))
        for child in plot:
            name = local_name(child)
            if name in _CHART_TYPES:
                entry: dict[str, Any] = {"type": _CHART_TYPES[name]}
                bar_dir = find(child, "c:barDir")
                if bar_dir is not None:
                    entry["direction"] = bar_dir.get("val")
                grouping = find(child, "c:grouping")
                if grouping is not None:
                    entry["grouping"] = grouping.get("val")
                chart_types.append(entry)
            elif name in _AXIS_KINDS:
                axes.append(
                    {
                        "kind": name,
                        "title": _text(find(child, "c:title")),
                        "axis_id": find(child, "c:axId").get("val") if find(child, "c:axId") is not None else None,
                    }
                )

        for ser in plot.iter(qn("c", "ser")):
            series.append(
                {
                    "name": _text(find(ser, "c:tx")),
                    "categories": _values(find(ser, "c:cat")),
                    "values": _values(find(ser, "c:val")) or _values(find(ser, "c:yVal")),
                    "x_values": _values(find(ser, "c:xVal")),
                    "data_labels": _show_value(find(ser, "c:dLbls")),
                }
            )

    legend = chart.find("c:legend", NS)
    legend_pos = None
    if legend is not None:
        pos = find(legend, "c:legendPos")
        legend_pos = pos.get("val") if pos is not None else "r"

    title_el = chart.find("c:title", NS)
    auto_deleted = find(chart, "c:autoTitleDeleted")

    return {
        "chart_types": chart_types,
        "title": _text(title_el),
        "auto_title_deleted": auto_deleted is not None and auto_deleted.get("val") in ("1", "true"),
        "axes": axes,
        "legend": {"present": legend is not None, "position": legend_pos},
        "series": series,
        "data_labels_shown": plot_labels or any(s["data_labels"] for s in series),
    }


def _cell_value(value: Any) -> Any:
    """Keep numbers as numbers; stringify everything else (dates, text) for JSON."""
    if value is None:
        return ""
    if isinstance(value, (int, float)):
        return value
    return str(value)


def read_embedded_workbook(data: bytes, max_rows: int = 200) -> dict[str, Any]:
    """Read the first rows of the workbook behind a chart. Returns an error key on failure."""
    try:
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        names = list(wb.sheetnames)
        rows: list[list[Any]] = []
        if names:
            for row in wb[names[0]].iter_rows(max_row=max_rows, values_only=True):
                rows.append([_cell_value(v) for v in row])
        wb.close()
        return {"sheet_names": names, "first_sheet_rows": rows}
    except Exception as exc:
        return {"error": f"could not read embedded workbook: {exc}"}


def extract_chart(pkg: DocxPackage, chart_part: str) -> dict[str, Any]:
    data = parse_chart_xml(pkg.bytes(chart_part))
    root = pkg.xml(chart_part)
    ext = find(root, "c:externalData")
    rel_id = ext.get(qn("r", "id")) if ext is not None else None
    rel = pkg.rels(chart_part).get(rel_id) if rel_id else None

    if rel is None or rel.external or not pkg.has(rel.target):
        data["embedded_workbook"] = None
        return data

    wb_bytes = pkg.bytes(rel.target)
    workbook = read_embedded_workbook(wb_bytes)
    workbook["part"] = rel.target
    workbook["sha256"] = sha256_of_bytes(wb_bytes)
    data["embedded_workbook"] = workbook
    return data
