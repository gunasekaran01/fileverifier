"""Similarity between alignment units.

Scores are in 0..1. A score of 0 means the pair is not allowed to match.
Figures without comparable content get a neutral score, so they can be matched
by order and flagged for review. That way a replaced image still lines up
with its original and the comparison step reports the change.

Text scores accept an optional cutoff. A score below the cutoff comes back as 0,
which is the same decision the alignment makes when it checks against its
threshold, but most unrelated pairs are rejected without computing their full
similarity.
"""

from __future__ import annotations

from rapidfuzz import fuzz

from .units import Unit

TEXT_KINDS = {"paragraph", "heading", "caption", "reference", "footnote", "equation"}
FIGURE_KINDS = {"image", "chart"}
MAIN_KINDS = TEXT_KINDS | {"table"} | FIGURE_KINDS

COMPAT: dict[str, set[str]] = {
    "paragraph": {"paragraph", "heading", "caption", "reference", "footnote", "equation"},
    "heading": {"heading", "paragraph"},
    "caption": {"caption", "paragraph"},
    "reference": {"reference", "paragraph"},
    "footnote": {"footnote", "paragraph"},
    "equation": {"equation", "paragraph"},
    "table": {"table"},
    "image": {"image", "chart"},
    "chart": {"chart", "image"},
    "header": {"header"},
    "footer": {"footer"},
}

MIN_LENGTH_RATIO = 0.3
NEUTRAL_FIGURE_SCORE = 0.6
ASPECT_TOLERANCE = 0.05
_EPSILON = 1e-9


def compatible(a_kind: str, b_kind: str) -> bool:
    return b_kind in COMPAT.get(a_kind, set()) and a_kind in COMPAT.get(b_kind, set())


def text_ratio(a: str, b: str, cutoff: float = 0.0) -> float:
    """Normalized similarity in 0..1. With a cutoff, any value below it is returned as 0."""
    if not a or not b:
        return 0.0
    if cutoff > 0.0:
        # The similarity of two strings can never exceed 2 * shorter / (total length).
        # When that bound is already under the cutoff, the full comparison is skipped.
        bound = 2.0 * min(len(a), len(b)) / (len(a) + len(b))
        if bound < cutoff - _EPSILON:
            return 0.0
        return fuzz.ratio(a, b, score_cutoff=cutoff * 100.0 - _EPSILON * 100.0) / 100.0
    return fuzz.ratio(a, b) / 100.0


def _figure_score(a: Unit, b: Unit, cutoff: float) -> float:
    if a.sha256 and b.sha256 and a.sha256 == b.sha256:
        return 1.0
    if a.kind == "chart" and b.kind == "chart" and a.text and b.text:
        return text_ratio(a.text, b.text, cutoff)
    if a.aspect and b.aspect and abs(a.aspect - b.aspect) / max(a.aspect, b.aspect) <= ASPECT_TOLERANCE:
        return 0.7
    return NEUTRAL_FIGURE_SCORE


def score(a: Unit, b: Unit, cutoff: float = 0.0) -> float:
    if not compatible(a.kind, b.kind):
        return 0.0
    if a.kind in FIGURE_KINDS or b.kind in FIGURE_KINDS:
        return _figure_score(a, b, cutoff)
    if not a.text or not b.text:
        return 0.0
    longer = max(len(a.text), len(b.text))
    if min(len(a.text), len(b.text)) / longer < MIN_LENGTH_RATIO:
        return 0.0
    return text_ratio(a.text, b.text, cutoff)
