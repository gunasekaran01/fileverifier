"""WordprocessingML namespaces and small, None-safe lxml helpers."""

from __future__ import annotations

from lxml import etree

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "pic": "http://schemas.openxmlformats.org/drawingml/2006/picture",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
    "v": "urn:schemas-microsoft-com:vml",
}


def qn(prefix: str, local: str) -> str:
    return f"{{{NS[prefix]}}}{local}"


def local_name(el: etree._Element | None) -> str:
    if el is None or not isinstance(el.tag, str):
        return ""
    return el.tag.rsplit("}", 1)[-1]


def find(el: etree._Element | None, path: str) -> etree._Element | None:
    return None if el is None else el.find(path, NS)


def findall(el: etree._Element | None, path: str) -> list[etree._Element]:
    return [] if el is None else el.findall(path, NS)


def w_attr(el: etree._Element | None, name: str) -> str | None:
    return None if el is None else el.get(qn("w", name))


def r_attr(el: etree._Element | None, name: str) -> str | None:
    return None if el is None else el.get(qn("r", name))


def toggle_on(el: etree._Element | None) -> bool:
    """True when an on/off property element is present and not explicitly disabled."""
    if el is None:
        return False
    value = el.get(qn("w", "val"))
    return value is None or value.lower() not in ("0", "false", "off", "none")
