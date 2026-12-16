"""Section properties, headers and footers."""

from __future__ import annotations

from typing import Any

from lxml import etree

from .ns import find, findall, local_name, r_attr, w_attr
from .package import Relationship


def _twips_to_pt(value: str | None) -> float | None:
    try:
        return round(int(value) / 20, 2) if value is not None else None
    except ValueError:
        return None


def _resolve_ref(ref: etree._Element, rels: dict[str, Relationship]) -> str | None:
    rid = r_attr(ref, "id")
    rel = rels.get(rid) if rid else None
    return rel.target if rel and not rel.external else None


def parse_sect_pr(sp: etree._Element | None, rels: dict[str, Relationship]) -> dict[str, Any]:
    if sp is None:
        return {}
    pg = find(sp, "w:pgSz")
    mar = find(sp, "w:pgMar")
    cols = find(sp, "w:cols")
    pg_num = find(sp, "w:pgNumType")
    return {
        "break_type": w_attr(find(sp, "w:type"), "val") or "nextPage",
        "page_width_pt": _twips_to_pt(w_attr(pg, "w")),
        "page_height_pt": _twips_to_pt(w_attr(pg, "h")),
        "orientation": w_attr(pg, "orient") or "portrait",
        "margin_top_pt": _twips_to_pt(w_attr(mar, "top")),
        "margin_bottom_pt": _twips_to_pt(w_attr(mar, "bottom")),
        "margin_left_pt": _twips_to_pt(w_attr(mar, "left")),
        "margin_right_pt": _twips_to_pt(w_attr(mar, "right")),
        "columns": int(w_attr(cols, "num") or 1),
        "title_page": find(sp, "w:titlePg") is not None,
        "page_number_start": w_attr(pg_num, "start"),
        "headers": {
            (w_attr(h, "type") or "default"): _resolve_ref(h, rels) for h in findall(sp, "w:headerReference")
        },
        "footers": {
            (w_attr(f, "type") or "default"): _resolve_ref(f, rels) for f in findall(sp, "w:footerReference")
        },
    }


def header_footer_text(root: etree._Element | None) -> str:
    """Plain text of a header or footer part, with {PAGE} markers for page-number fields."""
    if root is None:
        return ""
    out: list[str] = []
    instr = ""
    in_result = False
    skip_result = False
    for el in root.iter():
        name = local_name(el)
        if name == "fldChar":
            kind = w_attr(el, "fldCharType")
            if kind == "begin":
                instr, in_result, skip_result = "", False, False
            elif kind == "separate":
                in_result = True
                if "PAGE" in instr.upper():
                    out.append("{PAGE}")
                    skip_result = True
            elif kind == "end":
                instr, in_result, skip_result = "", False, False
        elif name == "instrText":
            if not in_result:
                instr += el.text or ""
        elif name == "t":
            if not skip_result and el.text:
                out.append(el.text)
        elif name == "tab":
            out.append("\t")
        elif name == "p" and out and out[-1] != "\n":
            out.append("\n")
    return "".join(out).strip()
