"""Accuracy measurement against labelled documents (Phase 9).

A label is a known error in a document: its page, its error type and, optionally,
its bounding box. A prediction is an error the pipeline reported.

Matching, per document and error type:
- the page must be the same;
- when the label has a bounding box, the prediction must have one that overlaps it;
- each label matches at most one prediction, and each prediction at most one label.

Localization is the share of labelled boxes that were found at the right place.
A metric is None when there is nothing to measure (for example, no predictions).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Label:
    document: str
    page: int
    error_type: str
    bbox: Box | None = None


@dataclass(frozen=True)
class Prediction:
    document: str
    page: int
    error_type: str
    bbox: Box | None = None


@dataclass
class Counts:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if (self.tp + self.fp) else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if (self.tp + self.fn) else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if p is None or r is None:
            return None
        return 0.0 if p + r == 0 else 2 * p * r / (p + r)

    def as_dict(self) -> dict[str, Any]:
        return {
            "true_positive": self.tp,
            "false_positive": self.fp,
            "false_negative": self.fn,
            "precision": _round(self.precision),
            "recall": _round(self.recall),
            "f1": _round(self.f1),
        }


@dataclass
class Report:
    overall: Counts = field(default_factory=Counts)
    by_type: dict[str, Counts] = field(default_factory=dict)
    labelled_boxes: int = 0
    localized: int = 0
    documents: int = 0

    @property
    def localization(self) -> float | None:
        return self.localized / self.labelled_boxes if self.labelled_boxes else None

    def as_dict(self) -> dict[str, Any]:
        return {
            "documents": self.documents,
            "overall": self.overall.as_dict(),
            "by_type": {t: c.as_dict() for t, c in sorted(self.by_type.items())},
            "localization": _round(self.localization),
            "labelled_boxes": self.labelled_boxes,
        }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 3)


def _overlaps(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _matches(label: Label, pred: Prediction) -> bool:
    if label.page != pred.page or label.error_type != pred.error_type:
        return False
    if label.bbox is None:
        return True
    return pred.bbox is not None and _overlaps(label.bbox, pred.bbox)


def _match(labels: list[Label], preds: list[Prediction]) -> tuple[list[tuple[Label, Prediction]], list[Label], list[Prediction]]:
    used: set[int] = set()
    matched: list[tuple[Label, Prediction]] = []
    missed: list[Label] = []
    for label in labels:
        index = next((i for i, p in enumerate(preds) if i not in used and _matches(label, p)), None)
        if index is None:
            missed.append(label)
        else:
            used.add(index)
            matched.append((label, preds[index]))
    extra = [p for i, p in enumerate(preds) if i not in used]
    return matched, missed, extra


def evaluate(labels: list[Label], predictions: list[Prediction]) -> Report:
    report = Report()
    documents = {l.document for l in labels} | {p.document for p in predictions}
    report.documents = len(documents)
    for doc in sorted(documents):
        doc_labels = [l for l in labels if l.document == doc]
        doc_preds = [p for p in predictions if p.document == doc]
        for error_type in sorted({l.error_type for l in doc_labels} | {p.error_type for p in doc_preds}):
            ls = [l for l in doc_labels if l.error_type == error_type]
            ps = [p for p in doc_preds if p.error_type == error_type]
            matched, missed, extra = _match(ls, ps)
            counts = report.by_type.setdefault(error_type, Counts())
            counts.tp += len(matched)
            counts.fn += len(missed)
            counts.fp += len(extra)
            report.labelled_boxes += sum(1 for l in ls if l.bbox is not None)
            report.localized += sum(1 for l, _ in matched if l.bbox is not None)

    report.overall = Counts(
        tp=sum(c.tp for c in report.by_type.values()),
        fp=sum(c.fp for c in report.by_type.values()),
        fn=sum(c.fn for c in report.by_type.values()),
    )
    return report


def _box(value: Any) -> Box | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return (float(value["x0"]), float(value["y0"]), float(value["x1"]), float(value["y1"]))
    x0, y0, x1, y1 = value
    return (float(x0), float(y0), float(x1), float(y1))


def load_labels(data: dict[str, Any]) -> list[Label]:
    """Read the labels file: {"documents": [{"name": ..., "errors": [{"page", "error_type", "bbox"?}]}]}."""
    labels: list[Label] = []
    for doc in data["documents"]:
        for err in doc.get("errors", []):
            labels.append(
                Label(
                    document=doc["name"],
                    page=int(err["page"]),
                    error_type=str(err["error_type"]),
                    bbox=_box(err.get("bbox")),
                )
            )
    return labels


def predictions_from_errors(document: str, errors: list[dict[str, Any]]) -> list[Prediction]:
    """Turn pipeline error records (as saved in run.errors) into predictions."""
    return [
        Prediction(
            document=document,
            page=int(e["page_number"]),
            error_type=str(e["error_type"]),
            bbox=_box(e.get("coordinates")),
        )
        for e in errors
    ]
