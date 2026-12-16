"""The faster code paths must give the same results as the simple versions they replaced."""

import random
from functools import partial

import pytest

from app.alignment.sequence import weighted_lcs
from app.alignment.similarity import score, text_ratio
from app.alignment.units import Unit
from app.extraction.pdf.geometry import center_inside, cluster, intersects
from app.extraction.pdf.text import extract_text_blocks

VOCAB = "the of and model data results method table figure value system study rate sample error set test".split()


def _random_text(rng, words):
    return " ".join(rng.choice(VOCAB) for _ in range(words))


def _brute_cluster(boxes, pad):
    """The original all-pairs clustering, kept here as the reference."""
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if intersects(boxes[i], boxes[j], pad):
                parent[find(i)] = find(j)
    groups = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(i)
    return list(groups.values())


@pytest.mark.parametrize("seed", range(5))
def test_sweep_clustering_matches_all_pairs_clustering(seed):
    rng = random.Random(seed)
    boxes = []
    for _ in range(300):
        x0, y0 = rng.uniform(0, 500), rng.uniform(0, 700)
        boxes.append((x0, y0, x0 + rng.uniform(0.5, 60), y0 + rng.uniform(0.5, 40)))
    for pad in (0.0, 5.0, 24.0):
        fast = sorted(sorted(g) for g in cluster(boxes, pad))
        slow = sorted(sorted(g) for g in _brute_cluster(boxes, pad))
        assert fast == slow


def test_text_ratio_cutoff_keeps_values_at_or_above_cutoff_and_zeroes_the_rest():
    rng = random.Random(3)
    for _ in range(200):
        a = _random_text(rng, rng.randint(3, 12))
        b = _random_text(rng, rng.randint(3, 12))
        exact = text_ratio(a, b)
        cut = text_ratio(a, b, 0.85)
        if exact >= 0.85:
            assert cut == pytest.approx(exact)
        else:
            assert cut == 0.0


def test_text_ratio_identical_and_empty_strings():
    assert text_ratio("same words here", "same words here", 0.85) == pytest.approx(1.0)
    assert text_ratio("", "anything", 0.6) == 0.0


def _unit(i, text, side="docx"):
    return Unit(side=side, object_id=f"{side}-{i}", kind="paragraph", raw=text, text=text)


@pytest.mark.parametrize("seed", range(4))
def test_cutoff_scorer_gives_the_same_alignment_as_the_plain_scorer(seed):
    rng = random.Random(seed)
    base = [_random_text(rng, rng.randint(6, 14)) for _ in range(40)]
    # The PDF side repeats most paragraphs with small edits, drops some and adds others.
    a = [_unit(i, t) for i, t in enumerate(base)]
    b_texts = []
    for t in base:
        roll = rng.random()
        if roll < 0.15:
            continue
        if roll < 0.7:
            words = t.split()
            words[rng.randrange(len(words))] = rng.choice(VOCAB)
            b_texts.append(" ".join(words))
        else:
            b_texts.append(t)
    b_texts.insert(rng.randrange(len(b_texts)), _random_text(rng, 9))
    b = [_unit(i, t, side="pdf") for i, t in enumerate(b_texts)]

    plain = weighted_lcs(a, b, score, threshold=0.6, band=60)
    cut = weighted_lcs(a, b, partial(score, cutoff=0.6), threshold=0.6, band=60)
    assert [(i, j) for i, j, _ in plain] == [(i, j) for i, j, _ in cut]
    for (_, _, s1), (_, _, s2) in zip(plain, cut):
        assert s1 == pytest.approx(s2)


def _fake_page(blocks, words):
    class FakePage:
        def get_text(self, kind, flags=None):
            if kind == "dict":
                return {"blocks": blocks}
            if kind == "words":
                return words
            raise AssertionError(kind)

    return FakePage()


def test_word_lookup_matches_the_per_block_scan_and_keeps_page_order():
    rng = random.Random(11)
    blocks = []
    for k in range(25):
        x0, y0 = rng.uniform(0, 400), rng.uniform(0, 700)
        bbox = [x0, y0, x0 + rng.uniform(20, 150), y0 + rng.uniform(8, 60)]
        blocks.append(
            {
                "type": 0,
                "bbox": bbox,
                "lines": [{"spans": [{"text": f"block{k}", "size": 10, "font": "Times", "flags": 0}]}],
            }
        )
    words = []
    for n in range(400):
        x0, y0 = rng.uniform(0, 550), rng.uniform(0, 760)
        words.append((x0, y0, x0 + rng.uniform(2, 30), y0 + rng.uniform(4, 12), f"w{n}", 0, 0, n))

    blocks_out = extract_text_blocks(_fake_page(blocks, words))

    for raw, block in zip(blocks, blocks_out):
        expected = [
            (w[4], [w[0], w[1], w[2], w[3]])
            for w in words
            if center_inside(tuple(raw["bbox"]), (w[0], w[1], w[2], w[3]))
        ]
        got = [(w["text"], w["bbox"]) for w in block.words]
        assert got == expected
