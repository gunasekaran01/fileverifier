"""Paragraph reader: text with run formatting, fields, hyperlinks, math, drawings and breaks.

Reads the accepted view of tracked changes: insertions are kept, deletions are skipped
and counted.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from lxml import etree

from .ns import NS, find, local_name, qn, r_attr, toggle_on, w_attr
from .package import Relationship


@dataclass
class ParagraphItems:
    entries: list[tuple[str, Any]] = field(default_factory=list)  # (kind, payload)
    fields: list[dict[str, str]] = field(default_factory=list)
    hyperlinks: list[dict[str, Any]] = field(default_factory=list)
    footnote_refs: list[str] = field(default_factory=list)
    symbol_fonts: list[str] = field(default_factory=list)
    tracked_insertions: int = 0
    tracked_deletions: int = 0
    rendered_page_breaks: int = 0


def run_format(rpr: etree._Element | None) -> dict[str, Any]:
    """Direct character formatting of a run. Empty dict means plain text."""
    if rpr is None:
        return {}
    fmt: dict[str, Any] = {}
    if toggle_on(find(rpr, "w:b")):
        fmt["bold"] = True
    if toggle_on(find(rpr, "w:i")):
        fmt["italic"] = True
    underline = find(rpr, "w:u")
    if underline is not None:
        value = w_attr(underline, "val") or "single"
        if value != "none":
            fmt["underline"] = value
    if toggle_on(find(rpr, "w:strike")):
        fmt["strike"] = True
    if toggle_on(find(rpr, "w:smallCaps")):
        fmt["small_caps"] = True
    vert = w_attr(find(rpr, "w:vertAlign"), "val")
    if vert:
        fmt["vert_align"] = vert  # superscript / subscript
    size = w_attr(find(rpr, "w:sz"), "val")
    if size and size.isdigit():
        fmt["size_pt"] = int(size) / 2
    color = w_attr(find(rpr, "w:color"), "val")
    if color and color != "auto":
        fmt["color"] = color
    highlight = w_attr(find(rpr, "w:highlight"), "val")
    if highlight:
        fmt["highlight"] = highlight
    font = w_attr(find(rpr, "w:rFonts"), "ascii")
    if font:
        fmt["font"] = font
    char_style = w_attr(find(rpr, "w:rStyle"), "val")
    if char_style:
        fmt["char_style"] = char_style
    return fmt


def build_spans(entries: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    """Merge adjacent text pieces that share formatting and link target."""
    spans: list[dict[str, Any]] = []
    for kind, payload in entries:
        if kind != "text":
            continue
        if spans and spans[-1]["format"] == payload["format"] and spans[-1]["link"] == payload["link"]:
            spans[-1]["text"] += payload["text"]
        else:
            spans.append({"text": payload["text"], "format": payload["format"], "link": payload["link"]})
    return spans


class ParagraphReader:
    def __init__(self, rels: dict[str, Relationship]) -> None:
        self.rels = rels
        self.out = ParagraphItems()
        self._field_stack: list[dict[str, Any]] = []

    def read(self, paragraph: etree._Element) -> ParagraphItems:
        self._children(paragraph, link=None)
        return self.out

    def _children(self, parent: etree._Element, link: str | None) -> None:
        for child in parent:
            name = local_name(child)
            if name == "r":
                self._run_content(child, run_format(find(child, "w:rPr")), link)
            elif name == "hyperlink":
                self._hyperlink(child)
            elif name == "fldSimple":
                self._fld_simple(child, link)
            elif name == "ins":
                self.out.tracked_insertions += 1
                self._children(child, link)
            elif name == "del":
                self.out.tracked_deletions += 1  # deleted text is excluded from the accepted view
            elif name == "sdt":
                content = find(child, "w:sdtContent")
                if content is not None:
                    self._children(content, link)
            elif name in ("smartTag", "customXml", "dir", "bdo"):
                self._children(child, link)
            elif name == "oMath":
                self.out.entries.append(("math", child))
            elif name == "oMathPara":
                for om in child.findall("m:oMath", NS):
                    self.out.entries.append(("math", om))

    def _hyperlink(self, el: etree._Element) -> None:
        rid = r_attr(el, "id")
        anchor = w_attr(el, "anchor")
        rel = self.rels.get(rid) if rid else None
        target = rel.target if rel else None
        link = target or (f"#{anchor}" if anchor else None)
        start = len(self.out.entries)
        self._children(el, link=link)
        text = "".join(p["text"] for k, p in self.out.entries[start:] if k == "text")
        self.out.hyperlinks.append({"text": text, "target": target, "anchor": anchor})

    def _fld_simple(self, el: etree._Element, link: str | None) -> None:
        frame = {"instr": (el.get(qn("w", "instr")) or "").strip(), "result": "", "sep": True}
        self._field_stack.append(frame)
        self._children(el, link)
        self._field_stack.pop()
        self.out.fields.append({"instr": frame["instr"], "result": frame["result"]})

    def _run_content(self, parent: etree._Element, fmt: dict[str, Any], link: str | None) -> None:
        for c in parent:
            name = local_name(c)
            if name == "t":
                self._text(c.text or "", fmt, link)
            elif name == "tab":
                self._text("\t", fmt, link)
            elif name == "br":
                kind = w_attr(c, "type")
                if kind == "page":
                    self.out.entries.append(("page_break", None))
                elif kind == "column":
                    self.out.entries.append(("column_break", None))
                else:
                    self._text("\n", fmt, link)
            elif name == "cr":
                self._text("\n", fmt, link)
            elif name == "noBreakHyphen":
                self._text("-", fmt, link)
            elif name == "sym":
                self._symbol(c, fmt, link)
            elif name in ("drawing", "pict"):
                self.out.entries.append(("drawing", c))
            elif name == "AlternateContent":
                for choice in c:
                    if local_name(choice) == "Choice":
                        self._run_content(choice, fmt, link)
                        break
            elif name == "fldChar":
                self._fld_char(c)
            elif name == "instrText":
                if self._field_stack and not self._field_stack[-1]["sep"]:
                    self._field_stack[-1]["instr"] += c.text or ""
            elif name in ("footnoteReference", "endnoteReference"):
                ref_id = w_attr(c, "id") or ""
                self.out.footnote_refs.append(ref_id)
                self.out.entries.append(("footnote_ref", ref_id))
            elif name == "lastRenderedPageBreak":
                self.out.rendered_page_breaks += 1
            # softHyphen is skipped on purpose: hyphenation is a typesetting decision.
            # delText, rPr and unknown elements are skipped.

    def _fld_char(self, c: etree._Element) -> None:
        kind = w_attr(c, "fldCharType")
        if kind == "begin":
            self._field_stack.append({"instr": "", "result": "", "sep": False})
        elif kind == "separate" and self._field_stack:
            self._field_stack[-1]["sep"] = True
        elif kind == "end" and self._field_stack:
            frame = self._field_stack.pop()
            self.out.fields.append({"instr": frame["instr"].strip(), "result": frame["result"]})

    def _symbol(self, c: etree._Element, fmt: dict[str, Any], link: str | None) -> None:
        font = c.get(qn("w", "font")) or ""
        char = c.get(qn("w", "char")) or ""
        try:
            text = chr(int(char, 16))
        except ValueError:
            text = ""
        self.out.symbol_fonts.append(font or "?")
        symbol_fmt = dict(fmt)
        symbol_fmt["symbol_font"] = font
        self._text(text, symbol_fmt, link)

    def _text(self, text: str, fmt: dict[str, Any], link: str | None) -> None:
        if not text:
            return
        self.out.entries.append(("text", {"text": text, "format": dict(fmt), "link": link}))
        if self._field_stack and self._field_stack[-1]["sep"]:
            self._field_stack[-1]["result"] += text
