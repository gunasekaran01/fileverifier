"""Order-preserving alignment: weighted longest common subsequence in a diagonal band.

Matches never cross, so document order is respected. Content that moved far
away is handled by the fallback passes in the engine.
"""

from __future__ import annotations

from typing import Callable, Sequence

from .units import Unit

ScoreFn = Callable[[Unit, Unit], float]

_SKIP_A = 2  # the DOCX unit is left unmatched
_SKIP_B = 3  # the PDF unit is left unmatched
_DIAGONAL = 1  # the two units are matched


def weighted_lcs(
    a: Sequence[Unit],
    b: Sequence[Unit],
    score: ScoreFn,
    threshold: float,
    band: int,
) -> list[tuple[int, int, float]]:
    """Return (i, j, score) for matched pairs, in order.

    Only cells within `band` of the expected diagonal are scored, which keeps the
    cost at O(n * band). The diagonal follows the length ratio of the two sequences.

    Rows are plain Python lists and byte arrays. Indexing numpy arrays one element at
    a time is much slower than list indexing, and this loop runs once per scored cell.
    """
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        return []

    ratio = m / n
    prev = [0.0] * (m + 1)
    back: list[bytearray] = [bytearray(m + 1)]

    for i in range(1, n + 1):
        center = int(round(i * ratio))
        lo = max(1, center - band)
        hi = min(m, center + band)

        cur = [0.0] * (m + 1)
        ops = bytearray(m + 1)
        cur[:lo] = prev[:lo]
        ops[:lo] = bytes([_SKIP_A]) * lo

        unit_a = a[i - 1]
        for j in range(lo, hi + 1):
            best = prev[j]
            op = _SKIP_A
            left = cur[j - 1]
            if left > best:
                best = left
                op = _SKIP_B
            s = score(unit_a, b[j - 1])
            if s >= threshold:
                candidate = prev[j - 1] + s
                if candidate > best:
                    best = candidate
                    op = _DIAGONAL
            cur[j] = best
            ops[j] = op

        if hi < m:
            cur[hi + 1:] = [cur[hi]] * (m - hi)
            ops[hi + 1:] = bytes([_SKIP_B]) * (m - hi)

        back.append(ops)
        prev = cur

    pairs: list[tuple[int, int, float]] = []
    i, j = n, m
    while i > 0 and j > 0:
        op = back[i][j]
        if op == _DIAGONAL:
            pairs.append((i - 1, j - 1, float(score(a[i - 1], b[j - 1]))))
            i -= 1
            j -= 1
        elif op == _SKIP_A:
            i -= 1
        else:
            j -= 1
    pairs.reverse()
    return pairs


def count_inversions(sequence: Sequence[int]) -> int:
    """Number of pairs that are out of order. Used to measure heading order changes."""
    total = 0
    for p in range(len(sequence)):
        for q in range(p + 1, len(sequence)):
            if sequence[p] > sequence[q]:
                total += 1
    return total
