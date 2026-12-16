"""Style lookup: resolves heading levels and caption styles through basedOn chains."""

from __future__ import annotations

import re

from lxml import etree

from .ns import find, qn, w_attr

_HEADING_RE = re.compile(r"^heading\s*(\d)$")


class StyleIndex:
    def __init__(self, root: etree._Element | None) -> None:
        self._styles: dict[str, dict] = {}
        if root is None:
            return
        for st in root.iter(qn("w", "style")):
            sid = st.get(qn("w", "styleId"))
            if not sid:
                continue
            outline = w_attr(find(st, "w:pPr/w:outlineLvl"), "val")
            self._styles[sid] = {
                "name": w_attr(find(st, "w:name"), "val") or sid,
                "based_on": w_attr(find(st, "w:basedOn"), "val"),
                "outline": int(outline) if outline and outline.isdigit() else None,
            }

    def name(self, style_id: str | None) -> str:
        if not style_id:
            return ""
        return self._styles.get(style_id, {}).get("name", style_id)

    def _chain(self, style_id: str | None) -> list[dict]:
        chain: list[dict] = []
        seen: set[str] = set()
        current = style_id
        while current and current in self._styles and current not in seen and len(chain) < 10:
            seen.add(current)
            entry = self._styles[current]
            chain.append(entry)
            current = entry["based_on"]
        return chain

    def heading_level(self, style_id: str | None) -> int | None:
        """1-based heading level for 'Heading N' styles or styles with an outline level."""
        for entry in self._chain(style_id):
            match = _HEADING_RE.match(entry["name"].strip().lower())
            if match:
                return int(match.group(1))
            if entry["outline"] is not None and entry["outline"] < 9:
                return entry["outline"] + 1
        return None

    def is_caption(self, style_id: str | None) -> bool:
        return any(e["name"].strip().lower() == "caption" for e in self._chain(style_id))
