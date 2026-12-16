"""The synthetic sample generator writes pairs and labels that the evaluation code can read."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from app.evaluation.metrics import load_labels

BACKEND_DIR = Path(__file__).resolve().parents[2]
SCRIPT = BACKEND_DIR / "scripts" / "make_synthetic_samples.py"


@pytest.fixture(scope="module")
def generated(tmp_path_factory):
    out = tmp_path_factory.mktemp("samples")
    subprocess.run(
        [sys.executable, str(SCRIPT), str(out), "--count", "6", "--seed", "7"],
        check=True,
        cwd=BACKEND_DIR,
        capture_output=True,
    )
    return out


def test_writes_a_docx_and_pdf_for_every_label_entry(generated):
    data = json.loads((generated / "labels.json").read_text(encoding="utf-8"))
    assert len(data["documents"]) == 6
    for doc in data["documents"]:
        assert (generated / doc["docx"]).is_file()
        assert (generated / doc["pdf"]).is_file()


def test_labels_load_with_the_evaluation_code(generated):
    data = json.loads((generated / "labels.json").read_text(encoding="utf-8"))
    labels = load_labels(data)
    assert labels, "the seed should produce at least one labelled error"
    assert all(label.page == 1 for label in labels)
    assert {label.error_type for label in labels} <= {"changed_number", "missing_paragraph"}


def test_clean_documents_have_no_errors(generated):
    data = json.loads((generated / "labels.json").read_text(encoding="utf-8"))
    clean = [d for d in data["documents"] if not d["errors"]]
    assert clean, "every third document should be clean, so false alarms are measured"
