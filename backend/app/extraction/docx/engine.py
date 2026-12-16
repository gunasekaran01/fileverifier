"""DOCX extraction engine.

Walks the body in document order and emits normalized ExtractedObjects.
Post-passes link captions to their figures, tables or equations, mark
reference lists, and attach footnotes. The source file is verified unchanged
before and after extraction.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Callable

from app.core.integrity import sha256_of_file, verify_unchanged
from app.models.extraction import DocxDocumentInfo, ExtractedObject, ExtractionResult

from .charts import extract_chart
from .drawings import parse_drawing
from .numbering import NumberingIndex
from .ns import find, findall, local_name, w_attr
from .omml import linearize
from .package import DocxExtractionError, DocxPackage, Relationship
from .runs import ParagraphReader, build_spans
from .sections import header_footer_text, parse_sect_pr
from .styles import StyleIndex
from .tables import parse_table
from .text_analysis import (
    EQ_NUMBER_RE,
    REFERENCE_HEADING_RE,
    find_cross_references,
    looks_like_caption,
    match_caption,
    reference_index,
    split_sentences,
    tokenize_words,
    typed_section_number,
)

EXTRACTOR_VERSION = "0.2.0"

_PREFIX = {
    "paragraph": "P",
    "heading": "H",
    "caption": "CAP",
    "equation": "EQ",
    "table": "T",
    "table_cell": "TC",
    "image": "IMG",
    "chart": "CH",
    "shape": "SHP",
    "page_break": "BRK",
    "section_break": "SEC",
    "header": "HDR",
    "footer": "FTR",
    "footnote": "FN",
    "reference": "REF",
}
_TEXT_TYPES = {"paragraph", "heading", "caption", "reference"}
_NON_BODY_TYPES = {"table_cell", "footnote", "header", "footer"}
_CAPTION_TARGETS = {
    "figure": {"image", "chart", "shape"},
    "table": {"table"},
    "equation": {"equation"},
}
_CAPTION_WINDOW = 3


class _IdAllocator:
    def __init__(self) -> None:
        self._counts: Counter[str] = Counter()

    def next(self, prefix: str) -> str:
        self._counts[prefix] += 1
        return f"{prefix}-{self._counts[prefix]:04d}"


@dataclass
class _Para:
    style_id: str | None = None
    style_name: str = ""
    heading_level: int | None = None
    list_label: str | None = None
    align: str | None = None
    text: str = ""
    entries: list[tuple[str, Any]] = field(default_factory=list)
    fields: list[dict[str, str]] = field(default_factory=list)
    hyperlinks: list[dict[str, Any]] = field(default_factory=list)
    footnote_refs: list[str] = field(default_factory=list)
    symbol_fonts: list[str] = field(default_factory=list)
    math: list[Any] = field(default_factory=list)
    drawings: list[Any] = field(default_factory=list)
    page_breaks: int = 0
    sect_pr: Any = None


class DocxExtractor:
    def __init__(self, path: str, *, extract_sentences: bool = True) -> None:
        self.path = str(path)
        self.extract_sentences = extract_sentences
        self.objects: list[ExtractedObject] = []
        self.warnings: list[str] = []
        self.sections: list[dict[str, Any]] = []
        self.rels: dict[str, Relationship] = {}
        self.pkg: DocxPackage | None = None
        self.styles = StyleIndex(None)
        self.numbering = NumberingIndex(None)
        self._ids = _IdAllocator()
        self._order = 0
        self._footnote_objs: dict[str, ExtractedObject] = {}
        self.rendered_page_hints = 0
        self.explicit_page_breaks = 0
        self.tracked_insertions = 0
        self.tracked_deletions = 0
        self.symbol_font_chars = 0

    # ------------------------------------------------------------------ entry

    def extract(self) -> ExtractionResult:
        initial_sha = sha256_of_file(self.path)

        with DocxPackage(self.path) as pkg:
            self.pkg = pkg
            self.styles = StyleIndex(pkg.xml("word/styles.xml"))
            self.numbering = NumberingIndex(pkg.xml("word/numbering.xml"))
            self.rels = pkg.rels("word/document.xml")
            body = find(pkg.xml("word/document.xml"), "w:body")
            if body is None:
                raise DocxExtractionError("word/document.xml has no body element")

            for block in body:
                self._block(block)
            self._footnotes(pkg)
            self._headers_footers(pkg)

        self._link_captions()
        self._mark_references()
        self._link_footnotes()
        verify_unchanged(self.path, initial_sha)
        return self._build_result(initial_sha)

    # ------------------------------------------------------------ body walk

    def _block(self, el: Any) -> None:
        name = local_name(el)
        if name == "p":
            self._paragraph(el)
        elif name == "tbl":
            self._table(el)
        elif name == "sdt":
            content = find(el, "w:sdtContent")
            for child in content if content is not None else []:
                self._block(child)
        elif name == "sectPr":
            self._add_section(el, final=True)

    def _add(
        self,
        object_type: str,
        content: Any = None,
        metadata: dict[str, Any] | None = None,
        relationships: dict[str, Any] | None = None,
        confidence: float = 1.0,
    ) -> ExtractedObject:
        self._order += 1
        obj = ExtractedObject(
            object_id=self._ids.next(_PREFIX[object_type]),
            object_type=object_type,
            object_order=self._order,
            content=content,
            metadata=metadata or {},
            relationships=relationships or {},
            confidence=confidence,
        )
        self.objects.append(obj)
        return obj

    def _add_section(self, sp: Any, final: bool) -> None:
        props = parse_sect_pr(sp, self.rels)
        props["final"] = final
        self.sections.append(props)
        if not final:
            self._add("section_break", content=props, metadata={"section_index": len(self.sections) - 1})

    # ------------------------------------------------------------ paragraphs

    def _read_paragraph(self, p: Any) -> _Para:
        ppr = find(p, "w:pPr")
        style_id = w_attr(find(ppr, "w:pStyle"), "val")

        heading_level = self.styles.heading_level(style_id) if style_id else None
        if heading_level is None:
            outline = w_attr(find(ppr, "w:outlineLvl"), "val")
            if outline and outline.isdigit() and int(outline) < 9:
                heading_level = int(outline) + 1

        list_label = None
        numpr = find(ppr, "w:numPr")
        if numpr is not None:
            num_id = w_attr(find(numpr, "w:numId"), "val")
            ilvl = w_attr(find(numpr, "w:ilvl"), "val")
            if num_id and num_id.isdigit() and int(num_id) > 0:
                result = self.numbering.next_label(int(num_id), int(ilvl or 0))
                if result is not None and result[0]:
                    list_label = result[0]

        items = ParagraphReader(self.rels).read(p)
        self.rendered_page_hints += items.rendered_page_breaks
        self.tracked_insertions += items.tracked_insertions
        self.tracked_deletions += items.tracked_deletions
        self.symbol_font_chars += len(items.symbol_fonts)

        return _Para(
            style_id=style_id,
            style_name=self.styles.name(style_id),
            heading_level=heading_level,
            list_label=list_label,
            align=w_attr(find(ppr, "w:jc"), "val"),
            text="".join(payload["text"] for kind, payload in items.entries if kind == "text"),
            entries=items.entries,
            fields=items.fields,
            hyperlinks=items.hyperlinks,
            footnote_refs=items.footnote_refs,
            symbol_fonts=items.symbol_fonts,
            math=[payload for kind, payload in items.entries if kind == "math"],
            drawings=[payload for kind, payload in items.entries if kind == "drawing"],
            page_breaks=sum(1 for kind, _ in items.entries if kind == "page_break"),
            sect_pr=find(ppr, "w:sectPr"),
        )

    def _paragraph(self, p: Any) -> None:
        d = self._read_paragraph(p)
        stripped = d.text.strip()

        # A paragraph that is only an equation (plus its number) becomes an equation object.
        eq_number = None
        body_text = stripped
        if d.math:
            match = EQ_NUMBER_RE.search(stripped)
            if match:
                eq_number = match.group(1)
                body_text = stripped[: match.start()].strip()
        math_only = bool(d.math) and not body_text

        parent_id = None
        if stripped and not math_only:
            parent_id = self._text_object(d).object_id

        for om in d.math:
            result = linearize(om)
            self._add(
                "equation",
                content=result.to_dict(),
                metadata={
                    "number": eq_number if math_only else None,
                    "inline": not math_only,
                    "style": d.style_name,
                    "align": d.align,
                },
                relationships={"parent": parent_id},
                confidence=0.8 if result.unsupported else 1.0,
            )

        for drawing in d.drawings:
            self._drawing(drawing, parent_id)

        for _ in range(d.page_breaks):
            self.explicit_page_breaks += 1
            self._add("page_break", metadata={"kind": "page"}, relationships={"parent": parent_id})

        if d.sect_pr is not None:
            self._add_section(d.sect_pr, final=False)

    def _text_object(self, d: _Para) -> ExtractedObject:
        text = d.text
        has_seq = any("SEQ" in f["instr"].upper() for f in d.fields)
        caption = match_caption(text)

        if d.heading_level is not None:
            kind = "heading"
        elif caption and looks_like_caption(text, d.style_name, has_seq):
            kind = "caption"
        else:
            kind = "paragraph"

        sentences = split_sentences(text)
        metadata: dict[str, Any] = {
            "style_id": d.style_id,
            "style_name": d.style_name,
            "align": d.align,
            "list_label": d.list_label,
            "runs": build_spans(d.entries),
            "fields": d.fields,
            "hyperlinks": d.hyperlinks,
            "footnote_refs": d.footnote_refs,
            "symbol_fonts": d.symbol_fonts,
            "word_count": len(tokenize_words(text)),
            "sentence_count": len(sentences),
            "sentences": sentences if self.extract_sentences else None,
            "section_index": len(self.sections),
        }
        if kind == "heading":
            metadata["level"] = d.heading_level
            metadata["section_number"] = d.list_label or typed_section_number(text)
        elif kind == "caption" and caption is not None:
            metadata["caption_kind"] = caption["kind"]
            metadata["caption_label"] = caption["label"]
            metadata["caption_text"] = caption["text"]

        return self._add(
            kind,
            content=text,
            metadata=metadata,
            relationships={"parent": None, "cross_references": find_cross_references(text)},
            confidence=0.8 if d.symbol_fonts else 1.0,
        )

    # ------------------------------------------------------------- drawings

    def _drawing(self, el: Any, parent_id: str | None) -> None:
        info = parse_drawing(el, self.pkg, self.rels)
        base_meta = {"name": info["name"], "placement": info["placement"], "part": info["part"]}
        size = {"width_pt": info["width_pt"], "height_pt": info["height_pt"], "alt_text": info["alt_text"]}

        if info["kind"] == "image":
            self._add(
                "image",
                content={**size, "format": info["format"], "pixel_size": info["pixel_size"], "sha256": info["sha256"]},
                metadata=base_meta,
                relationships={"parent": parent_id},
                confidence=1.0 if info["sha256"] else 0.8,
            )
        elif info["kind"] == "chart":
            try:
                if info["part"] and self.pkg is not None and self.pkg.has(info["part"]):
                    data = extract_chart(self.pkg, info["part"])
                else:
                    data = {"error": "chart part is missing from the package"}
            except Exception as exc:  # malformed chart XML should not abort the whole document
                data = {"error": f"chart could not be parsed: {exc}"}

            workbook = data.get("embedded_workbook")
            if "error" in data:
                confidence = 0.5
            elif workbook and "error" not in workbook:
                confidence = 1.0
            else:
                confidence = 0.85
            self._add(
                "chart",
                content={**data, **size},
                metadata=base_meta,
                relationships={"parent": parent_id},
                confidence=confidence,
            )
        else:
            self._add(
                "shape",
                content=size,
                metadata=base_meta,
                relationships={"parent": parent_id},
                confidence=0.6,
            )

    # ---------------------------------------------------------------- tables

    def _cell_content(self, tc: Any) -> dict[str, Any]:
        texts: list[str] = []
        equations: list[str] = []
        unsupported: set[str] = set()
        drawings = 0
        for p in findall(tc, "w:p"):
            d = self._read_paragraph(p)
            if d.text.strip():
                texts.append(d.text.strip())
            for om in d.math:
                result = linearize(om)
                equations.append(result.latex)
                unsupported.update(result.unsupported)
            drawings += len(d.drawings)
        return {
            "text": "\n".join(texts),
            "equations": equations,
            "unsupported": sorted(unsupported),
            "drawings": drawings,
            "nested_tables": len(findall(tc, "w:tbl")),
        }

    def _table(self, tbl: Any) -> None:
        read_cell: Callable[[Any], dict[str, Any]] = self._cell_content
        parsed = parse_table(tbl, read_cell)
        table_obj = self._add(
            "table",
            content=parsed["matrix"],
            metadata={
                "style": parsed["style"],
                "rows": parsed["rows"],
                "cols": parsed["cols"],
                "header_rows": parsed["header_rows"],
                "merged_cells": parsed["merged_cells"],
                "nested_tables": parsed["nested_tables"],
            },
            relationships={"parent": None},
            confidence=0.9 if parsed["nested_tables"] else 1.0,
        )
        for cell in parsed["cells"]:
            self._add(
                "table_cell",
                content=cell["text"],
                metadata={
                    "row": cell["row"],
                    "col": cell["col"],
                    "grid_span": cell["grid_span"],
                    "v_merge": cell["v_merge"],
                    "is_header": cell["is_header"],
                    "equations": cell["equations"],
                    "unsupported": cell["unsupported"],
                    "drawings": cell["drawings"],
                    "nested_tables": cell["nested_tables"],
                },
                relationships={"parent": table_obj.object_id},
                confidence=0.8 if cell["unsupported"] else 1.0,
            )

    # ----------------------------------------------------- notes and headers

    def _footnotes(self, pkg: DocxPackage) -> None:
        root = pkg.xml("word/footnotes.xml")
        if root is None:
            return
        for fn in findall(root, "w:footnote"):
            fid = w_attr(fn, "id")
            try:
                if fid is None or int(fid) < 1:  # separators have ids -1 and 0
                    continue
            except ValueError:
                continue
            texts: list[str] = []
            for p in findall(fn, "w:p"):
                text = self._read_paragraph(p).text.strip()
                if text:
                    texts.append(text)
            obj = self._add(
                "footnote",
                content="\n".join(texts),
                metadata={"footnote_id": fid},
                relationships={"referenced_by": []},
            )
            self._footnote_objs[fid] = obj

    def _headers_footers(self, pkg: DocxPackage) -> None:
        seen: dict[str, ExtractedObject] = {}
        for idx, section in enumerate(self.sections):
            for kind in ("headers", "footers"):
                for variant, part in (section.get(kind) or {}).items():
                    if not part:
                        continue
                    if part not in seen:
                        text = header_footer_text(pkg.xml(part)) if pkg.has(part) else ""
                        object_type = "header" if kind == "headers" else "footer"
                        seen[part] = self._add(
                            object_type,
                            content=text,
                            metadata={"part": part, "variant": variant},
                            relationships={"sections": []},
                        )
                    seen[part].relationships["sections"].append(idx)

    # ------------------------------------------------------------ post-passes

    def _body_objects(self) -> list[ExtractedObject]:
        return [o for o in self.objects if o.object_type not in _NON_BODY_TYPES]

    def _link_captions(self) -> None:
        body = self._body_objects()
        for idx, obj in enumerate(body):
            if obj.object_type != "caption":
                continue
            targets = _CAPTION_TARGETS.get(obj.metadata.get("caption_kind", ""), set())
            best: ExtractedObject | None = None
            best_dist = _CAPTION_WINDOW + 1
            lo = max(0, idx - _CAPTION_WINDOW)
            hi = min(len(body), idx + _CAPTION_WINDOW + 1)
            for j in range(lo, hi):
                cand = body[j]
                if j == idx or cand.object_type not in targets or cand.relationships.get("caption"):
                    continue
                if abs(j - idx) < best_dist:
                    best, best_dist = cand, abs(j - idx)
            obj.relationships["captions"] = best.object_id if best else None
            if best is not None:
                best.relationships["caption"] = obj.object_id

    def _mark_references(self) -> None:
        in_refs_level: int | None = None
        for obj in self._body_objects():
            if obj.object_type == "heading":
                level = int(obj.metadata.get("level") or 1)
                if REFERENCE_HEADING_RE.match(obj.content or ""):
                    in_refs_level = level
                elif in_refs_level is not None and level <= in_refs_level:
                    in_refs_level = None
                continue
            if in_refs_level is not None and obj.object_type == "paragraph" and (obj.content or "").strip():
                obj.object_type = "reference"
                obj.metadata["reference_index"] = reference_index(obj.content)

    def _link_footnotes(self) -> None:
        for obj in self.objects:
            for ref_id in obj.metadata.get("footnote_refs", []):
                target = self._footnote_objs.get(ref_id)
                if target is not None:
                    target.relationships["referenced_by"].append(obj.object_id)

    # ------------------------------------------------------------- result

    def _build_result(self, initial_sha: str) -> ExtractionResult:
        counts = dict(Counter(o.object_type for o in self.objects))
        text_objs = [o for o in self.objects if o.object_type in _TEXT_TYPES]
        words = sum(int(o.metadata.get("word_count", 0)) for o in text_objs)
        sentences = sum(int(o.metadata.get("sentence_count", 0)) for o in text_objs)

        warnings = list(self.warnings)
        if self.tracked_insertions or self.tracked_deletions:
            warnings.append(
                f"Tracked changes present (insertions: {self.tracked_insertions}, "
                f"deletions: {self.tracked_deletions}). The accepted view is extracted; "
                "deleted text is excluded."
            )
        if self.symbol_font_chars:
            warnings.append(
                f"{self.symbol_font_chars} symbol-font character(s) found. They are kept as "
                "private-use code points and confidence is reduced."
            )

        unsupported: set[str] = set()
        for o in self.objects:
            if o.object_type == "equation" and isinstance(o.content, dict):
                unsupported.update(o.content.get("unsupported", []))
            if o.object_type == "table_cell":
                unsupported.update(o.metadata.get("unsupported", []))
        if unsupported:
            warnings.append(
                "Unsupported OMML constructs (rendered as plain content, lower confidence): "
                + ", ".join(sorted(unsupported))
            )

        no_workbook = [
            o.object_id
            for o in self.objects
            if o.object_type == "chart" and not (isinstance(o.content, dict) and o.content.get("embedded_workbook"))
        ]
        if no_workbook:
            warnings.append(
                "Charts without an embedded workbook (data from chart cache only): " + ", ".join(no_workbook)
            )

        shapes = [o.object_id for o in self.objects if o.object_type == "shape"]
        if shapes:
            warnings.append("Shapes without picture or chart data (need manual review): " + ", ".join(shapes))

        orphans = [o.object_id for o in self.objects if o.object_type == "caption" and not o.relationships.get("captions")]
        if orphans:
            warnings.append("Captions with no adjacent figure, table or equation: " + ", ".join(orphans))

        nested = sum(int(o.metadata.get("nested_tables", 0)) for o in self.objects if o.object_type == "table")
        if nested:
            warnings.append(f"{nested} nested table(s) inside table cells. Nested content is not extracted yet.")

        info = DocxDocumentInfo(
            extractor_version=EXTRACTOR_VERSION,
            source_sha256=initial_sha,
            total_objects=len(self.objects),
            object_counts=counts,
            section_count=len(self.sections),
            rendered_pages_estimate=1 + self.rendered_page_hints,
            explicit_page_breaks=self.explicit_page_breaks,
            total_words=words,
            total_sentences=sentences,
            has_tracked_changes=bool(self.tracked_insertions or self.tracked_deletions),
            tracked_insertions=self.tracked_insertions,
            tracked_deletions=self.tracked_deletions,
            warnings=warnings,
        )
        return ExtractionResult(document_info=info, objects=self.objects)
