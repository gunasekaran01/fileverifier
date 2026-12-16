import json

from app.evaluation.metrics import Label, Prediction, evaluate, load_labels, predictions_from_errors


def L(doc="d", page=1, t="changed_number", bbox=None):
    return Label(doc, page, t, bbox)


def P(doc="d", page=1, t="changed_number", bbox=None):
    return Prediction(doc, page, t, bbox)


def test_perfect_match_gives_full_scores():
    r = evaluate([L(), L(page=2, t="missing_paragraph")], [P(), P(page=2, t="missing_paragraph")])
    assert r.overall.precision == 1.0 and r.overall.recall == 1.0 and r.overall.f1 == 1.0


def test_false_positive_lowers_precision_only():
    r = evaluate([L()], [P(), P(page=3)])
    assert (r.overall.tp, r.overall.fp, r.overall.fn) == (1, 1, 0)
    assert r.overall.precision == 0.5 and r.overall.recall == 1.0


def test_missed_error_lowers_recall_only():
    r = evaluate([L(), L(page=2)], [P()])
    assert r.overall.recall == 0.5 and r.overall.precision == 1.0


def test_one_prediction_cannot_match_two_labels():
    r = evaluate([L(), L()], [P()])
    assert r.overall.tp == 1 and r.overall.fn == 1


def test_wrong_error_type_is_not_a_match():
    r = evaluate([L(t="changed_number")], [P(t="missing_paragraph")])
    assert r.overall.tp == 0 and r.overall.fp == 1 and r.overall.fn == 1


def test_bbox_label_needs_overlapping_prediction():
    label = L(bbox=(10, 10, 50, 50))
    inside = evaluate([label], [P(bbox=(20, 20, 40, 40))])
    away = evaluate([label], [P(bbox=(200, 200, 240, 240))])
    no_box = evaluate([label], [P(bbox=None)])
    assert inside.overall.tp == 1 and inside.localization == 1.0
    assert away.overall.tp == 0 and away.localization == 0.0
    assert no_box.overall.tp == 0


def test_metrics_are_none_when_nothing_to_measure():
    r = evaluate([L()], [])
    assert r.overall.precision is None
    assert r.overall.recall == 0.0
    assert r.overall.f1 is None


def test_documents_are_scored_separately():
    r = evaluate([L(doc="a")], [P(doc="b")])
    assert r.documents == 2
    assert r.overall.tp == 0 and r.overall.fp == 1 and r.overall.fn == 1


def test_by_type_breakdown():
    r = evaluate([L(t="changed_number"), L(t="missing_paragraph", page=2)], [P(t="changed_number")])
    assert r.by_type["changed_number"].tp == 1
    assert r.by_type["missing_paragraph"].fn == 1


def test_load_labels_and_predictions_from_pipeline_records():
    labels = load_labels({"documents": [{"name": "p1", "errors": [
        {"page": 2, "error_type": "changed_number", "bbox": [1, 2, 3, 4]},
        {"page": 1, "error_type": "missing_paragraph"},
    ]}]})
    assert labels[0].bbox == (1.0, 2.0, 3.0, 4.0) and labels[1].bbox is None
    preds = predictions_from_errors("p1", [{
        "page_number": 2, "error_type": "changed_number",
        "coordinates": {"x0": 0, "y0": 0, "x1": 5, "y1": 5},
    }])
    assert preds[0].page == 2 and preds[0].bbox == (0.0, 0.0, 5.0, 5.0)


def test_report_dict_is_json_friendly():
    r = evaluate([L()], [P()])
    json.dumps(r.as_dict())
    assert r.as_dict()["overall"]["f1"] == 1.0
