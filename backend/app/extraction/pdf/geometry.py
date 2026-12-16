"""Page geometry. Boxes are (x0, y0, x1, y1) in PDF points, origin top-left (PyMuPDF convention)."""

from __future__ import annotations

from typing import Iterable, Sequence

Box = tuple[float, float, float, float]


def width(b: Box) -> float:
    return b[2] - b[0]


def height(b: Box) -> float:
    return b[3] - b[1]


def area(b: Box) -> float:
    return max(0.0, width(b)) * max(0.0, height(b))


def center(b: Box) -> tuple[float, float]:
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def union(boxes: Iterable[Box]) -> Box:
    items = list(boxes)
    return (
        min(b[0] for b in items),
        min(b[1] for b in items),
        max(b[2] for b in items),
        max(b[3] for b in items),
    )


def expand(b: Box, pad: float) -> Box:
    return (b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad)


def intersects(a: Box, b: Box, pad: float = 0.0) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def center_inside(outer: Box, inner: Box, tol: float = 1.0) -> bool:
    cx, cy = center(inner)
    return outer[0] - tol <= cx <= outer[2] + tol and outer[1] - tol <= cy <= outer[3] + tol


def bbox_dict(b: Box) -> dict[str, float]:
    return {"x0": round(b[0], 2), "y0": round(b[1], 2), "x1": round(b[2], 2), "y1": round(b[3], 2)}


def cluster(boxes: Sequence[Box], pad: float) -> list[list[int]]:
    """Group boxes that touch or lie within `pad` points of each other (union-find).

    Boxes are visited in order of their left edge. A box can only touch boxes whose
    left edge lies within its right edge plus `pad`, so the scan for each box stops as
    soon as that is passed. The groups are the same as comparing every pair, but a page
    with thousands of drawing commands no longer costs the square of that number.
    """
    count = len(boxes)
    parent = list(range(count))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(count), key=lambda i: boxes[i][0])
    for pos, i in enumerate(order):
        reach = boxes[i][2] + pad
        for k in range(pos + 1, count):
            j = order[k]
            if boxes[j][0] > reach:
                break  # every later box starts even further right
            if intersects(boxes[i], boxes[j], pad):
                parent[find(i)] = find(j)

    groups: dict[int, list[int]] = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


def reading_order(boxes: Sequence[Box], page_width: float) -> list[int]:
    """Indices of boxes in reading order.

    Full-width items split the page into bands. Inside a band, a two-column
    layout is read left column first, then right. Otherwise top to bottom.
    """
    if not boxes:
        return []

    half = page_width / 2
    spanning = {i for i, b in enumerate(boxes) if width(b) > 0.6 * page_width}
    others = [i for i in range(len(boxes)) if i not in spanning]
    left = [i for i in others if center(boxes[i])[0] < half]
    two_column = len(left) >= 2 and len(others) - len(left) >= 2
    span_tops = sorted(boxes[i][1] for i in spanning)

    keys: dict[int, tuple[int, int, float, float]] = {}
    for i, b in enumerate(boxes):
        band = sum(1 for top in span_tops if top <= b[1] + 0.5)
        if i in spanning:
            column = 0
        elif two_column:
            column = 1 if i in left else 2
        else:
            column = 1
        keys[i] = (band, column, b[1], b[0])
    return sorted(range(len(boxes)), key=lambda i: keys[i])
