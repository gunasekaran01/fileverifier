"""Generate labelled synthetic sample pairs for Phase 9 evaluation.

Each sample is a DOCX with known text and a PDF rendered from the same text, except
for errors injected on purpose. Every injected error is written to labels.json, so
the labels are exact by construction.

Synthetic samples check that the pipeline finds known changes. They do not replace
real typeset documents when reporting final precision and recall.

Usage (from backend/, with the virtual environment active):
    python scripts/make_synthetic_samples.py ..\\samples --count 10 --seed 1
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

import fitz  # PyMuPDF
from docx import Document

TEMPLATES = [
    "The pilot study enrolled {num} participants over a period of {year} months.",
    "Sales in the northern region rose by {pct} percent compared with the previous year.",
    "The committee approved a budget of {num} units for the {year} programme.",
    "Results from {num} trials confirmed that the method was stable at {pct} percent load.",
    "Reported incidents fell to {num} in {year}, the lowest level since the survey began.",
    "Each sample was measured {num} times and the mean was recorded to {pct} decimal places.",
]


def _sentence(rng: random.Random) -> str:
    return rng.choice(TEMPLATES).format(
        num=rng.randint(10, 9999),
        pct=rng.randint(2, 98),
        year=rng.randint(1990, 2025),
    )


def build_paragraphs(rng: random.Random, count: int = 6) -> list[str]:
    paragraphs = []
    for _ in range(count):
        sentences = [_sentence(rng) for _ in range(rng.randint(2, 3))]
        paragraphs.append(" ".join(sentences))
    return paragraphs


def _change_number(rng: random.Random, paragraphs: list[str]) -> tuple[list[str], int, str, str] | None:
    """Return a copy with one multi-digit number changed, plus the paragraph index and old/new tokens."""
    candidates = [i for i, p in enumerate(paragraphs) if re.search(r"\d{2,}", p)]
    if not candidates:
        return None
    index = rng.choice(candidates)
    matches = list(re.finditer(r"\d{2,}", paragraphs[index]))
    match = rng.choice(matches)
    old = match.group(0)
    length = len(old)
    new = old
    while new == old:
        new = str(rng.randint(10 ** (length - 1), 10**length - 1))
    text = paragraphs[index]
    changed = list(paragraphs)
    changed[index] = text[: match.start()] + new + text[match.end() :]
    return changed, index, old, new


def _pdf_for(path: Path, paragraphs: list[str]) -> fitz.Document:
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_textbox(fitz.Rect(72, 72, 523, 770), "\n\n".join(paragraphs), fontsize=11, fontname="helv")
    pdf.save(path)
    return pdf


def make_sample(out: Path, name: str, rng: random.Random, error_count: int) -> dict:
    original = build_paragraphs(rng)
    docx_name = f"{name}.docx"
    pdf_name = f"{name}.pdf"

    document = Document()
    for paragraph in original:
        document.add_paragraph(paragraph)
    document.save(out / docx_name)

    typeset = list(original)
    errors: list[dict] = []
    kinds = ["changed_number"] * error_count
    if error_count >= 2 and rng.random() < 0.5:
        kinds[-1] = "missing_paragraph"
    # Removals run first, so a number change never targets a paragraph that is missing from the PDF.
    kinds.sort(key=lambda k: k != "missing_paragraph")

    for kind in kinds:
        if kind == "changed_number":
            result = _change_number(rng, typeset)
            if result is None:
                continue
            typeset, _index, _old, new = result
            errors.append({"page": 1, "error_type": "changed_number", "_new": new})
        elif kind == "missing_paragraph" and len(typeset) > 1:
            removed = typeset.pop(rng.randrange(len(typeset)))
            errors.append({"page": 1, "error_type": "missing_paragraph", "_text": removed})

    pdf = _pdf_for(out / pdf_name, typeset)
    pdf.close()

    # Attach a bounding box to a changed number only when the new value appears once on the page.
    # An ambiguous match would give a wrong box, so the label is left without one instead.
    reopened = fitz.open(out / pdf_name)
    page = reopened[0]
    for error in errors:
        if error["error_type"] == "changed_number":
            hits = page.search_for(error.pop("_new"))
            error["bbox"] = [round(v, 1) for v in hits[0]] if len(hits) == 1 else None
            if error["bbox"] is None:
                del error["bbox"]
        else:
            error.pop("_text", None)
    reopened.close()

    return {"name": name, "docx": docx_name, "pdf": pdf_name, "errors": errors}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out", type=Path, help="folder to write samples and labels.json into")
    parser.add_argument("--count", type=int, default=10, help="number of document pairs")
    parser.add_argument("--seed", type=int, default=1, help="random seed, so the set can be regenerated")
    args = parser.parse_args()

    args.out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    documents = []
    for i in range(args.count):
        # Every third document is clean (no errors), so false alarms are measured too.
        error_count = 0 if i % 3 == 0 else rng.randint(1, 3)
        documents.append(make_sample(args.out, f"synthetic{i + 1:02d}", rng, error_count))

    labels = {
        "note": "Synthetic samples: errors were injected on purpose, so labels are exact by construction.",
        "documents": documents,
    }
    (args.out / "labels.json").write_text(json.dumps(labels, indent=2, ensure_ascii=False), encoding="utf-8")
    total = sum(len(d["errors"]) for d in documents)
    print(f"Wrote {len(documents)} document pairs and {total} labelled errors to {args.out}")


if __name__ == "__main__":
    main()
