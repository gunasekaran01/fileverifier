"""Alignment engine.

Passes, in order:
  1. Ordered match: weighted LCS in a diagonal band (document order preserved).
  2. Moved match: remaining units matched across the whole document (order changed).
  3. Fragment extension: a DOCX paragraph split across several PDF blocks, across pages, is merged.
  4. Fragment merge: unmatched DOCX text matched against chains of unmatched PDF blocks.
  5. Header and footer pairing, separately from the body.
"""

from __future__ import annotations

import statistics
from functools import partial
from typing import Any

from app.models.alignment import AlignmentPair, AlignmentResult, AlignmentSummary, UnmatchedObject
from app.models.extraction import ExtractedObject

from .sequence import count_inversions, weighted_lcs
from .similarity import MAIN_KINDS, TEXT_KINDS, score, text_ratio
from .units import Unit, build_units

MATCH_THRESHOLD = 0.6
FALLBACK_THRESHOLD = 0.85
HEADER_FOOTER_THRESHOLD = 0.8
REVIEW_BELOW = 0.9
FRAGMENT_MAX = 4
EXTEND_MARGIN = 0.05
HF_KINDS = {"header", "footer"}
PREVIEW_CHARS = 120

# Scorers that return 0 for anything below their threshold. The decisions are the same as
# comparing the full score with the threshold, but unrelated pairs are rejected much faster.
_LCS_SCORE = partial(score, cutoff=MATCH_THRESHOLD)
_FALLBACK_SCORE = partial(score, cutoff=FALLBACK_THRESHOLD)


def _preview(text: str) -> str:
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + "..."


def _may_reach(len_a: int, len_b: int, cutoff: float) -> bool:
    """False when no two strings of these lengths can reach the cutoff (exact bound, no comparison needed)."""
    total = len_a + len_b
    return total > 0 and 2.0 * min(len_a, len_b) / total >= cutoff - 1e-9


class AlignmentEngine:
    def __init__(self, *, band: int | None = None) -> None:
        self.band = band

    def align(self, docx_objects: list[ExtractedObject], pdf_objects: list[ExtractedObject]) -> AlignmentResult:
        units_a = build_units(docx_objects, "docx")
        units_b = build_units(pdf_objects, "pdf")
        a = [u for u in units_a if u.kind in MAIN_KINDS]
        b = [u for u in units_b if u.kind in MAIN_KINDS]

        matches: dict[int, dict[str, Any]] = {}
        b_used: set[int] = set()

        band = self.band or max(60, int(0.3 * max(len(a), len(b), 1)))
        for i, j, s in weighted_lcs(a, b, _LCS_SCORE, MATCH_THRESHOLD, band):
            matches[i] = {"b": [j], "score": s, "method": "sequence"}
            b_used.add(j)

        self._match_moved(a, b, matches, b_used)
        self._extend_fragments(a, b, matches, b_used)
        self._merge_unmatched(a, b, matches, b_used)

        pairs, unmatched, page_map = self._assemble(a, b, matches, b_used)
        hf_pairs, hf_unmatched = self._header_footer(units_a, units_b)
        pairs += hf_pairs
        unmatched += hf_unmatched

        pairs = [p.model_copy(update={"pair_id": f"AL-{i:04d}"}) for i, p in enumerate(pairs, start=1)]
        summary, warnings = self._summary(a, b, matches, b_used, pairs, unmatched)
        return AlignmentResult(
            summary=summary,
            pairs=pairs,
            unmatched=unmatched,
            docx_page_map=page_map,
            warnings=warnings,
        )

    # ------------------------------------------------------------ matching

    def _match_moved(self, a: list[Unit], b: list[Unit], matches: dict[int, dict], b_used: set[int]) -> None:
        free_a = [i for i in range(len(a)) if i not in matches and a[i].kind in TEXT_KINDS]
        free_b = [j for j in range(len(b)) if j not in b_used and b[j].kind in TEXT_KINDS]
        candidates: list[tuple[float, int, int]] = []
        for i in free_a:
            for j in free_b:
                s = _FALLBACK_SCORE(a[i], b[j])
                if s >= FALLBACK_THRESHOLD:
                    candidates.append((s, i, j))
        candidates.sort(reverse=True)
        for s, i, j in candidates:
            if i in matches or j in b_used:
                continue
            matches[i] = {"b": [j], "score": s, "method": "moved"}
            b_used.add(j)

    def _extend_fragments(self, a: list[Unit], b: list[Unit], matches: dict[int, dict], b_used: set[int]) -> None:
        """A paragraph matched to one PDF block may continue in neighbouring blocks (even on the next page)."""
        for i, m in list(matches.items()):
            if a[i].kind not in TEXT_KINDS or m["score"] >= 0.95 or m["method"] == "merged":
                continue
            anchor = m["b"][0]
            best: tuple[float, list[int]] | None = None
            for start in range(anchor - FRAGMENT_MAX + 1, anchor + 1):
                for end in range(anchor, anchor + FRAGMENT_MAX):
                    if start < 0 or end >= len(b) or (start, end) == (anchor, anchor):
                        continue
                    window = list(range(start, end + 1))
                    if any(x != anchor and (x in b_used or b[x].kind not in TEXT_KINDS) for x in window):
                        continue
                    s = text_ratio(a[i].text, " ".join(b[x].text for x in window))
                    if best is None or s > best[0]:
                        best = (s, window)
            if best and best[0] >= FALLBACK_THRESHOLD and best[0] > m["score"] + EXTEND_MARGIN:
                matches[i] = {"b": best[1], "score": best[0], "method": "merged"}
                b_used.update(best[1])

    def _merge_unmatched(self, a: list[Unit], b: list[Unit], matches: dict[int, dict], b_used: set[int]) -> None:
        free_a = [i for i in range(len(a)) if i not in matches and a[i].kind in TEXT_KINDS]
        for i in free_a:
            best: tuple[float, list[int]] | None = None
            for start in range(len(b)):
                if start in b_used or b[start].kind not in TEXT_KINDS:
                    continue
                chain: list[int] = []
                chars = 0  # length of the chain once joined with single spaces
                for j in range(start, min(len(b), start + FRAGMENT_MAX)):
                    if j in b_used or b[j].kind not in TEXT_KINDS:
                        break
                    chain.append(j)
                    chars += len(b[j].text) + (1 if len(chain) > 1 else 0)
                    if len(chain) < 2:
                        continue
                    if not _may_reach(len(a[i].text), chars, FALLBACK_THRESHOLD):
                        continue
                    s = text_ratio(a[i].text, " ".join(b[x].text for x in chain), FALLBACK_THRESHOLD)
                    if s >= FALLBACK_THRESHOLD and (best is None or s > best[0]):
                        best = (s, list(chain))
            if best:
                matches[i] = {"b": best[1], "score": best[0], "method": "merged"}
                b_used.update(best[1])

    # ------------------------------------------------------------ assembly

    def _assemble(
        self,
        a: list[Unit],
        b: list[Unit],
        matches: dict[int, dict[str, Any]],
        b_used: set[int],
    ) -> tuple[list[AlignmentPair], list[UnmatchedObject], dict[str, int]]:
        pairs: list[AlignmentPair] = []
        unmatched: list[UnmatchedObject] = []
        page_map: dict[str, int] = {}
        estimated = 1

        for i, ua in enumerate(a):
            m = matches.get(i)
            if m is None:
                page_map[ua.object_id] = estimated
                unmatched.append(
                    UnmatchedObject(side="docx", object_id=ua.object_id, kind=ua.kind, page=estimated, text_preview=_preview(ua.raw))
                )
                continue

            matched = [b[j] for j in m["b"]]
            pages = sorted({u.page for u in matched if u.page is not None})
            if pages:
                estimated = pages[0]
            page_map[ua.object_id] = estimated

            method = m["method"]
            if ua.kind == "image":
                method = "image_hash" if m["score"] >= 1.0 else "image_geometry"
            elif ua.kind == "chart" and method == "sequence" and m["score"] < REVIEW_BELOW:
                method = "image_geometry"

            pairs.append(
                AlignmentPair(
                    pair_id="",
                    kind=ua.kind,
                    method=method,
                    docx_object_ids=[ua.object_id],
                    pdf_object_ids=[u.object_id for u in matched],
                    pdf_pages=pages,
                    docx_estimated_page=estimated,
                    similarity=round(m["score"], 3),
                    order_moved=m["method"] == "moved",
                    needs_review=m["score"] < REVIEW_BELOW or method in ("image_geometry", "moved", "merged") or ua.kind == "chart",
                )
            )

        for j, ub in enumerate(b):
            if j not in b_used:
                unmatched.append(
                    UnmatchedObject(side="pdf", object_id=ub.object_id, kind=ub.kind, page=ub.page, text_preview=_preview(ub.raw))
                )
        return pairs, unmatched, page_map

    def _header_footer(self, units_a: list[Unit], units_b: list[Unit]) -> tuple[list[AlignmentPair], list[UnmatchedObject]]:
        ha = [u for u in units_a if u.kind in HF_KINDS]
        hb = [u for u in units_b if u.kind in HF_KINDS]
        candidates = sorted(
            (
                (text_ratio(x.text, y.text), i, j)
                for i, x in enumerate(ha)
                for j, y in enumerate(hb)
                if x.kind == y.kind and x.text and y.text
            ),
            reverse=True,
        )
        used_a: set[int] = set()
        used_b: set[int] = set()
        pairs: list[AlignmentPair] = []
        for s, i, j in candidates:
            if s < HEADER_FOOTER_THRESHOLD or i in used_a or j in used_b:
                continue
            used_a.add(i)
            used_b.add(j)
            x, y = ha[i], hb[j]
            pairs.append(
                AlignmentPair(
                    pair_id="",
                    kind=x.kind,
                    method="header_footer",
                    docx_object_ids=[x.object_id],
                    pdf_object_ids=[y.object_id],
                    pdf_pages=[y.page] if y.page else [],
                    docx_estimated_page=None,
                    similarity=round(s, 3),
                    needs_review=s < REVIEW_BELOW,
                )
            )
        unmatched = [
            UnmatchedObject(side="docx", object_id=x.object_id, kind=x.kind, text_preview=_preview(x.raw))
            for i, x in enumerate(ha) if i not in used_a
        ] + [
            UnmatchedObject(side="pdf", object_id=y.object_id, kind=y.kind, page=y.page, text_preview=_preview(y.raw))
            for j, y in enumerate(hb) if j not in used_b
        ]
        return pairs, unmatched

    # ------------------------------------------------------------- summary

    def _summary(
        self,
        a: list[Unit],
        b: list[Unit],
        matches: dict[int, dict[str, Any]],
        b_used: set[int],
        pairs: list[AlignmentPair],
        unmatched: list[UnmatchedObject],
    ) -> tuple[AlignmentSummary, list[str]]:
        body_pairs = [p for p in pairs if p.method != "header_footer"]
        heading_positions = [min(m["b"]) for i, m in sorted(matches.items()) if a[i].kind == "heading"]
        inversions = count_inversions(heading_positions)
        unmatched_docx = sum(1 for u in unmatched if u.side == "docx" and u.kind in MAIN_KINDS)
        unmatched_pdf = sum(1 for u in unmatched if u.side == "pdf" and u.kind in MAIN_KINDS)
        sims = [p.similarity for p in body_pairs]

        summary = AlignmentSummary(
            docx_units=len(a),
            pdf_units=len(b),
            aligned=len(body_pairs),
            moved=sum(1 for p in body_pairs if p.method == "moved"),
            merged=sum(1 for p in body_pairs if p.method == "merged"),
            unmatched_docx=unmatched_docx,
            unmatched_pdf=unmatched_pdf,
            heading_pairs=len(heading_positions),
            heading_order_inversions=inversions,
            median_similarity=round(statistics.median(sims), 3) if sims else None,
        )

        warnings: list[str] = []
        if unmatched_docx:
            warnings.append(f"{unmatched_docx} DOCX object(s) have no PDF counterpart (possible missing content).")
        if unmatched_pdf:
            warnings.append(f"{unmatched_pdf} PDF object(s) have no DOCX counterpart (possible extra content).")
        if summary.moved:
            warnings.append(f"{summary.moved} object(s) matched out of order (content moved).")
        if inversions:
            warnings.append(f"Heading order differs from the DOCX: {inversions} inversion(s).")
        review = sum(1 for p in body_pairs if p.needs_review)
        if review:
            warnings.append(f"{review} aligned pair(s) need review (low similarity or weak evidence).")
        return summary, warnings
