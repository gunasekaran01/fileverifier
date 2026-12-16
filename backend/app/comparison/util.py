"""Helpers shared by the comparison engines: numbers, boxes and script text."""

from __future__ import annotations

import re
from typing import Any, Iterable

_NUMBER_RE = re.compile(r"^[+\-\u2212]?\d+(?:[.,]\d+)*%?$")


def is_number(token: str) -> bool:
    return bool(_NUMBER_RE.match(token.strip(".,;:()[]")))


def to_number(token: str) -> float | None:
    cleaned = token.strip(".,;:()[]").replace(",", "").replace("%", "").replace("\u2212", "-")
    try:
        return float(cleaned)
    except ValueError:
        return None


def numbers_in(tokens: Iterable[str]) -> list[float]:
    values = [to_number(t) for t in tokens if is_number(t)]
    return [v for v in values if v is not None]


def strip_punct(text: str) -> str:
    return re.sub(r"[^\w\s]", "", text)


def as_box(value: Any) -> tuple[float, float, float, float] | None:
    """Accept a bbox as a dict (x0, y0, x1, y1) or a sequence. Returns None when unusable."""
    if value is None:
        return None
    if isinstance(value, dict):
        try:
            return (float(value["x0"]), float(value["y0"]), float(value["x1"]), float(value["y1"]))
        except (KeyError, TypeError, ValueError):
            return None
    try:
        x0, y0, x1, y1 = (float(v) for v in value)
    except (TypeError, ValueError):
        return None
    return (x0, y0, x1, y1)


def box_dict_or_none(value: Any) -> dict[str, float] | None:
    """A bbox as a plain dict with x0, y0, x1, y1, or None when the value is unusable."""
    box = as_box(value)
    if box is None:
        return None
    return {"x0": box[0], "y0": box[1], "x1": box[2], "y1": box[3]}


def union_boxes(values: Iterable[Any]) -> dict[str, float] | None:
    boxes = [b for b in (as_box(v) for v in values) if b is not None]
    if not boxes:
        return None
    return {
        "x0": min(b[0] for b in boxes),
        "y0": min(b[1] for b in boxes),
        "x1": max(b[2] for b in boxes),
        "y1": max(b[3] for b in boxes),
    }


def leaf_text(node: Any) -> str:
    """Plain characters of an OMML structure node, in order."""
    if node is None:
        return ""
    if isinstance(node, list):
        return "".join(leaf_text(item) for item in node)
    if isinstance(node, dict):
        if node.get("op") == "text":
            return str(node.get("text", ""))
        if node.get("op") == "empty":
            return ""
        return "".join(leaf_text(v) for k, v in node.items() if k != "op" and isinstance(v, (dict, list)))
    return ""


def script_texts(structure: Any, kind: str) -> list[str]:
    """Superscript ('sup') or subscript ('sub') text found in an OMML structure tree."""
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        op = node.get("op")
        if op == "sup" and kind == "sup":
            found.append(leaf_text(node.get("sup")))
        elif op == "sub" and kind == "sub":
            found.append(leaf_text(node.get("sub")))
        elif op == "subsup":
            found.append(leaf_text(node.get("sup" if kind == "sup" else "sub")))
        for value in node.values():
            if isinstance(value, (dict, list)):
                walk(value)

    walk(structure)
    return [s.strip() for s in found if s and s.strip()]
