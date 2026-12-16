"""Run the pipeline on labelled sample pairs and report precision, recall, F1 and localization.

Usage (from backend/):
    python scripts/evaluate.py path/to/labels.json --out path/to/eval_output

Each document's results are written to <out>/<name>/. The summary is written to
<out>/evaluation.json. Existing result folders are never overwritten.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evaluation.metrics import evaluate, load_labels, predictions_from_errors  # noqa: E402
from app.pipeline.run import run_verification  # noqa: E402


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("labels", type=Path, help="labels JSON file")
    parser.add_argument("--out", type=Path, required=True, help="folder for results")
    parser.add_argument("--ocr", default="off", choices=["off", "auto", "force"])
    args = parser.parse_args()

    base = args.labels.resolve().parent
    data = json.loads(args.labels.read_text(encoding="utf-8"))
    labels = load_labels(data)

    predictions = []
    for doc in data["documents"]:
        run = run_verification(base / doc["docx"], base / doc["pdf"], args.out / doc["name"], ocr_mode=args.ocr)
        predictions += predictions_from_errors(doc["name"], run.errors)

    report = evaluate(labels, predictions)
    summary = report.as_dict()
    (args.out / "evaluation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    overall = report.overall
    print(f"Documents: {report.documents}  Labels: {len(labels)}  Predictions: {len(predictions)}")
    print(f"Overall   precision {_pct(overall.precision)}  recall {_pct(overall.recall)}  F1 {_pct(overall.f1)}")
    print(f"Localization {_pct(report.localization)} of {report.labelled_boxes} labelled boxes")
    for error_type, counts in sorted(report.by_type.items()):
        print(
            f"  {error_type:<24} precision {_pct(counts.precision):>7}  recall {_pct(counts.recall):>7}"
            f"  TP {counts.tp} FP {counts.fp} FN {counts.fn}"
        )
    print(f"Full report: {args.out / 'evaluation.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
