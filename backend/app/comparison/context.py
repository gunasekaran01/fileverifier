"""Shared lookups for the comparison engines, built once per run."""

from __future__ import annotations

from app.alignment.units import Unit, build_units
from app.models.alignment import AlignmentResult, UnmatchedObject
from app.models.extraction import ExtractedObject


class ComparisonContext:
    def __init__(
        self,
        docx_objects: list[ExtractedObject],
        pdf_objects: list[ExtractedObject],
        alignment: AlignmentResult,
    ) -> None:
        self.alignment = alignment
        self.docx: dict[str, ExtractedObject] = {o.object_id: o for o in docx_objects}
        self.pdf: dict[str, ExtractedObject] = {o.object_id: o for o in pdf_objects}
        self.docx_units: dict[str, Unit] = {u.object_id: u for u in build_units(docx_objects, "docx")}
        self.pdf_units: dict[str, Unit] = {u.object_id: u for u in build_units(pdf_objects, "pdf")}

        # Caption objects keyed by the id of the figure, table or equation they label.
        self._docx_captions = self._captions(docx_objects)
        self._pdf_captions = self._captions(pdf_objects)

        # PDF table cells keyed by (table id, row, column).
        self.pdf_cells: dict[tuple[str, int, int], ExtractedObject] = {}
        for obj in pdf_objects:
            if obj.object_type == "table_cell":
                parent = obj.relationships.get("parent")
                key = (parent, obj.metadata.get("row"), obj.metadata.get("col"))
                self.pdf_cells[key] = obj

        # Text inside figures (chart labels), used by the chart engine.
        self.pdf_figure_labels = [
            o for o in pdf_objects if o.object_type == "text_block" and o.metadata.get("in_figure")
        ]

    @staticmethod
    def _captions(objects: list[ExtractedObject]) -> dict[str, ExtractedObject]:
        return {
            o.relationships["captions"]: o
            for o in objects
            if o.object_type == "caption" and o.relationships.get("captions")
        }

    def caption_for(self, obj_id: str, side: str) -> ExtractedObject | None:
        table = self._docx_captions if side == "docx" else self._pdf_captions
        return table.get(obj_id)

    def unmatched(self, side: str, kinds: set[str] | None = None) -> list[UnmatchedObject]:
        return [
            u
            for u in self.alignment.unmatched
            if u.side == side and (kinds is None or u.kind in kinds)
        ]
