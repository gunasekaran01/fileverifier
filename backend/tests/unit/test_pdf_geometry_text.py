from app.extraction.pdf.geometry import cluster, reading_order
from app.extraction.pdf.text import TextBlock, TextSpan, is_math_font


def test_single_column_reads_top_to_bottom():
    boxes = [(50, 200, 500, 220), (50, 100, 500, 120), (50, 150, 500, 170)]
    assert reading_order(boxes, 595) == [1, 2, 0]


def test_two_columns_read_left_then_right():
    left_1 = (50, 100, 250, 120)
    right_1 = (350, 100, 550, 120)
    left_2 = (50, 200, 250, 220)
    right_2 = (350, 200, 550, 220)
    boxes = [left_1, right_1, left_2, right_2]
    assert reading_order(boxes, 595) == [0, 2, 1, 3]


def test_full_width_title_comes_before_columns_below_it():
    left_1 = (50, 100, 250, 120)
    right_1 = (350, 100, 550, 120)
    left_2 = (50, 200, 250, 220)
    right_2 = (350, 200, 550, 220)
    title = (50, 50, 545, 70)
    boxes = [left_1, right_1, left_2, right_2, title]
    assert reading_order(boxes, 595) == [4, 0, 2, 1, 3]


def test_cluster_groups_touching_boxes():
    boxes = [(0, 0, 10, 10), (9, 9, 20, 20), (100, 100, 110, 110)]
    groups = sorted(sorted(g) for g in cluster(boxes, pad=0))
    assert groups == [[0, 1], [2]]


def test_cluster_pad_joins_nearby_boxes():
    boxes = [(0, 0, 10, 10), (14, 0, 20, 10)]
    assert len(cluster(boxes, pad=0)) == 2
    assert len(cluster(boxes, pad=5)) == 1


def test_math_font_detection():
    assert is_math_font("CMMI10")
    assert is_math_font("Symbol")
    assert not is_math_font("Helvetica")


def test_math_ratio_for_math_font_block():
    block = TextBlock(
        bbox=(0, 0, 50, 10),
        lines=[[TextSpan(text="x=1", size=10, font="CMMI10", is_math=True)]],
    )
    assert block.math_ratio == 1.0
    assert block.text == "x=1"


def test_hyphen_at_line_end_is_flagged_not_removed():
    block = TextBlock(
        bbox=(0, 0, 50, 20),
        lines=[
            [TextSpan(text="exam-", size=10, font="Times")],
            [TextSpan(text="ple", size=10, font="Times")],
        ],
    )
    assert block.ends_with_hyphen
    assert block.text == "exam-\nple"
