"""List numbering: computes the rendered label for each numbered paragraph.

Section numbers such as "3.2" are often produced by Word's multilevel lists
rather than typed text, so the labels must be reproduced here.
"""

from __future__ import annotations

from lxml import etree

from .ns import find, findall, qn, w_attr

_FALLBACK_LEVEL = {"fmt": "decimal", "text": "", "start": 1}


def to_roman(n: int) -> str:
    values = [
        (1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
        (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"),
    ]
    out = []
    for value, symbol in values:
        while n >= value:
            out.append(symbol)
            n -= value
    return "".join(out)


def format_number(n: int, fmt: str) -> str:
    if fmt == "decimalZero":
        return f"{n:02d}"
    if fmt == "lowerLetter":
        return chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""
    if fmt == "upperLetter":
        return chr(ord("A") + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""
    if fmt == "lowerRoman":
        return to_roman(n).lower()
    if fmt == "upperRoman":
        return to_roman(n)
    if fmt in ("bullet", "none"):
        return ""
    return str(n)


class NumberingIndex:
    def __init__(self, root: etree._Element | None) -> None:
        self._abstracts: dict[str, dict[int, dict]] = {}
        self._nums: dict[int, dict] = {}
        self._counters: dict[int, dict[int, int]] = {}
        if root is None:
            return

        for an in findall(root, "w:abstractNum"):
            aid = w_attr(an, "abstractNumId")
            levels: dict[int, dict] = {}
            for lvl in findall(an, "w:lvl"):
                ilvl = int(w_attr(lvl, "ilvl") or 0)
                levels[ilvl] = {
                    "fmt": w_attr(find(lvl, "w:numFmt"), "val") or "decimal",
                    "text": w_attr(find(lvl, "w:lvlText"), "val") or "",
                    "start": int(w_attr(find(lvl, "w:start"), "val") or 1),
                }
            if aid is not None:
                self._abstracts[aid] = levels

        for num in findall(root, "w:num"):
            nid = w_attr(num, "numId")
            if nid is None:
                continue
            overrides: dict[int, int] = {}
            for lo in findall(num, "w:lvlOverride"):
                start = w_attr(find(lo, "w:startOverride"), "val")
                if start is not None:
                    overrides[int(w_attr(lo, "ilvl") or 0)] = int(start)
            self._nums[int(nid)] = {
                "abstract": w_attr(find(num, "w:abstractNumId"), "val"),
                "overrides": overrides,
            }

    def next_label(self, num_id: int, ilvl: int) -> tuple[str, int] | None:
        """Advance the counter for a list item and return (rendered label, counter value)."""
        num = self._nums.get(num_id)
        if num is None:
            return None
        levels = self._abstracts.get(num["abstract"] or "", {})
        lvl_def = levels.get(ilvl, _FALLBACK_LEVEL)
        counters = self._counters.setdefault(num_id, {})

        if ilvl not in counters:
            start = num["overrides"].get(ilvl, lvl_def["start"])
            counters[ilvl] = start - 1
        counters[ilvl] += 1
        for deeper in [k for k in counters if k > ilvl]:
            del counters[deeper]  # deeper levels restart after a higher-level item

        if lvl_def["fmt"] == "bullet":
            return "", counters[ilvl]

        label = lvl_def["text"]
        for i in range(9):
            placeholder = f"%{i + 1}"
            if placeholder not in label:
                continue
            value = counters.get(i)
            level_info = levels.get(i, _FALLBACK_LEVEL)
            if value is None:
                value = level_info["start"]
            label = label.replace(placeholder, format_number(value, level_info["fmt"]))
        return label, counters[ilvl]
