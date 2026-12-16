"""Text blocks, spans and word positions from a PDF page.

Ligatures and whitespace are preserved, and hyphenation is not removed. Line-end
hyphens are kept in the text and flagged, so the comparison step can decide.

PyMuPDF merges neighbouring lines into one block, even when they belong to
different paragraphs (for example a list of "Label: value" lines). A line that
starts with bold text starts a new block, so each label line can be matched
with its own DOCX paragraph. The alignment step rejoins real multi-line
paragraphs afterwards.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Any

import fitz

from .geometry import Box, center_inside

FLAGS = fitz.TEXT_PRESERVE_LIGATURES | fitz.TEXT_PRESERVE_WHITESPACE

MATH_FONT_HINTS = (
    "cmmi", "cmsy", "cmex", "cmr", "msam", "msbm", "stix", "cambria math",
    "mathtype", "math", "symbol",
)
_MATH_CHAR_RANGES = ((0x0370, 0x03FF), (0x2200, 0x22FF), (0x2190, 0x21FF), (0x27C0, 0x27EF))
_MATH_CHARS = set("\u00b1\u00d7\u00f7\u221a\u2264\u2265\u2260\u2248\u221e\u2202\u2207\u00ac\u2227\u2228\u2295\u2297")


def is_math_font(name: str) -> bool:
    lowered = name.lower()
    return any(hint in lowered for hint in MATH_FONT_HINTS)


def is_math_char(ch: str) -> bool:
    if ch in _MATH_CHARS:
        return True
    code = ord(ch)
    return any(lo <= code <= hi for lo, hi in _MATH_CHAR_RANGES)


@dataclass
class TextSpan:
    text: str
    size: float
    font: str
    bold: bool = False
    italic: bool = False
    superscript: bool = False
    is_math: bool = False


@dataclass
class TextBlock:
    bbox: Box
    lines: list[list[TextSpan]]
    words: list[dict[str, Any]] = field(default_factory=list)
    source: str = "pdf_text"
    confidence: float = 1.0

    @property
    def spans(self) -> list[TextSpan]:
        return [s for line in self.lines for s in line]

    @property
    def text(self) -> str:
        return "\n".join("".join(s.text for s in line) for line in self.lines)

    @property
    def line_count(self) -> int:
        return len(self.lines)

    @property
    def mean_size(self) -> float:
        total = sum(len(s.text) for s in self.spans)
        if not total:
            return 0.0
        return sum(s.size * len(s.text) for s in self.spans) / total

    @property
    def fonts(self) -> list[str]:
        return sorted({s.font for s in self.spans})

    @property
    def bold_ratio(self) -> float:
        chars = sum(len(s.text) for s in self.spans)
        bold = sum(len(s.text) for s in self.spans if s.bold)
        return bold / chars if chars else 0.0

    @property
    def math_ratio(self) -> float:
        total = 0
        math = 0
        for span in self.spans:
            for ch in span.text:
                if ch.isspace():
                    continue
                total += 1
                if span.is_math or is_math_char(ch):
                    math += 1
        return math / total if total else 0.0

    @property
    def ends_with_hyphen(self) -> bool:
        """True when any line ends with a hyphen, which signals a typesetting line-break hyphen."""
        hyphens = ("-", "\u2010", "\u2011")
        for line in self.lines:
            if "".join(s.text for s in line).rstrip().endswith(hyphens):
                return True
        return False


def _starts_new_block(line: list[TextSpan]) -> bool:
    """A line whose first text is bold begins a new label, such as "Programming:"."""
    return bool(line) and line[0].bold and not line[0].text[:1].isspace()


def _split_lines(raw_lines: list[dict[str, Any]], block_box: Box) -> list[tuple[Box, list[list[TextSpan]]]]:
    """Group a block's lines into sub-blocks. Each group has a bounding box and its lines."""
    groups: list[tuple[list[float], list[list[TextSpan]]]] = []
    for raw in raw_lines:
        spans: list[TextSpan] = []
        for s in raw.get("spans", []):
            text = s.get("text", "")
            if not text:
                continue
            font = s.get("font", "")
            flags = int(s.get("flags", 0))
            spans.append(
                TextSpan(
                    text=text,
                    size=float(s.get("size", 0.0)),
                    font=font,
                    bold=bool(flags & 16) or "bold" in font.lower(),
                    italic=bool(flags & 2) or "italic" in font.lower(),
                    superscript=bool(flags & 1),
                    is_math=is_math_font(font),
                )
            )
        if not spans:
            continue
        line_box = [float(v) for v in raw.get("bbox", block_box)]
        if not groups or _starts_new_block(spans):
            groups.append((list(line_box), [spans]))
        else:
            box, lines = groups[-1]
            box[:] = [min(box[0], line_box[0]), min(box[1], line_box[1]), max(box[2], line_box[2]), max(box[3], line_box[3])]
            lines.append(spans)
    return [(tuple(box), lines) for box, lines in groups]  # type: ignore[misc]


def extract_text_blocks(page: fitz.Page) -> list[TextBlock]:
    data = page.get_text("dict", flags=FLAGS)
    words = [(w[0], w[1], w[2], w[3], w[4]) for w in page.get_text("words")]

    # Words sorted by the height of their centre. A block only needs the words whose
    # centre lies within its vertical range, so each lookup is a short binary search.
    centre_y = [(w[1] + w[3]) / 2 for w in words]
    by_y = sorted(range(len(words)), key=lambda i: centre_y[i])
    sorted_y = [centre_y[i] for i in by_y]

    blocks: list[TextBlock] = []
    for raw in data.get("blocks", []):
        if raw.get("type") != 0:  # 0 = text, 1 = image
            continue

        bbox_block = tuple(float(v) for v in raw["bbox"])
        groups = _split_lines(raw.get("lines", []), bbox_block)
        if len(groups) == 1:
            groups = [(bbox_block, groups[0][1])]  # a single group keeps the block's own box, as before

        for bbox, lines in groups:
            block = TextBlock(bbox=bbox, lines=lines)
            # center_inside allows a tolerance of 1 point, so the search window uses the same margin.
            first = bisect_left(sorted_y, bbox[1] - 1.0)
            last = bisect_right(sorted_y, bbox[3] + 1.0)
            block.words = [
                {"text": words[k][4], "bbox": [words[k][0], words[k][1], words[k][2], words[k][3]]}
                for k in sorted(by_y[first:last])  # restore page order, as before
                if center_inside(bbox, (words[k][0], words[k][1], words[k][2], words[k][3]))
            ]
            blocks.append(block)
    return blocks
