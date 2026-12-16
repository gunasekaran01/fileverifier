"""Layout rules: label lines start their own text block, and rules are not figures."""

import fitz

from app.extraction.pdf.graphics import vector_regions
from app.extraction.pdf.text import extract_text_blocks


def _span(text, bold=False):
    return {"text": text, "size": 10, "font": "Times-Bold" if bold else "Times", "flags": 16 if bold else 0}


def _line(x0, y0, spans):
    return {"bbox": [x0, y0, x0 + 200, y0 + 12], "spans": spans}


class _Page:
    def __init__(self, blocks=(), words=(), drawings=(), width=595, height=842):
        self._blocks = list(blocks)
        self._words = list(words)
        self._drawings = list(drawings)
        self.rect = fitz.Rect(0, 0, width, height)

    def get_text(self, kind, flags=None):
        if kind == "dict":
            return {"blocks": self._blocks}
        if kind == "words":
            return self._words
        raise AssertionError(kind)

    def get_drawings(self):
        return self._drawings


def test_a_bold_label_line_starts_a_new_block():
    lines = [
        _line(50, 100, [_span("Plain first line of a paragraph.")]),
        _line(50, 115, [_span("Programming:", bold=True), _span(" Python, Java")]),
        _line(50, 130, [_span("Continuation of the same label line.")]),
    ]
    page = _Page(blocks=[{"type": 0, "bbox": [50, 100, 250, 142], "lines": lines}])
    blocks = extract_text_blocks(page)

    assert len(blocks) == 2
    assert blocks[0].text == "Plain first line of a paragraph."
    assert blocks[1].text == "Programming: Python, Java\nContinuation of the same label line."


def test_plain_multi_line_paragraph_stays_one_block():
    lines = [
        _line(50, 100, [_span("First line of a normal paragraph.")]),
        _line(50, 115, [_span("Second line of the same paragraph.")]),
    ]
    page = _Page(blocks=[{"type": 0, "bbox": [50, 100, 250, 127], "lines": lines}])
    blocks = extract_text_blocks(page)

    assert len(blocks) == 1
    assert blocks[0].line_count == 2


def _rule(x0, y0, width, thickness=0.6):
    return {"rect": fitz.Rect(x0, y0, x0 + width, y0 + thickness), "items": [("l",)]}


def test_thin_rules_under_headings_are_not_figures():
    rules = [_rule(40, 100 + 15 * i, 300) for i in range(6)]
    assert vector_regions(_Page(drawings=rules), excluded=[]) == []


def test_a_real_figure_is_still_detected():
    boxes = [
        {"rect": fitz.Rect(100 + 12 * i, 300, 110 + 12 * i, 360), "items": [("re",)]}
        for i in range(4)
    ]
    regions = vector_regions(_Page(drawings=boxes), excluded=[])
    assert len(regions) == 1
    assert regions[0][1] == 4
