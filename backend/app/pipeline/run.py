"""End-to-end verification run: extract, align, compare, classify, annotate, report.

The DOCX and PDF are only read. Both are hashed before the run and checked again
at the end. If either hash changed, the run fails and its outputs are deleted,
so no result is ever reported for a source file that was modified.

Independent steps run in parallel: the DOCX and the PDF are extracted together,
and the annotated PDF and the reports are written together.
"""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.alignment import align_documents
from app.annotation.annotate import annotate_pdf
from app.classification.classify import classify_result
from app.comparison import compare_documents
from app.core.integrity import sha256_of_file, verify_unchanged
from app.extraction.docx import extract_docx
from app.extraction.pdf import extract_pdf
from app.reporting.report import generate_reports

BASE_NAME = "verified_document"

# Stages reported while a run is in progress, in order. The web page shows them as steps.
STAGES = ("extracting", "comparing", "writing", "checking")


@dataclass
class VerificationRun:
    outputs: dict[str, str]  # key -> file name inside the output folder
    error_count: int
    severity_counts: dict[str, int]
    comparison_summary: dict
    warnings: list[str] = field(default_factory=list)
    docx_sha256: str = ""
    pdf_sha256: str = ""
    errors: list[dict[str, Any]] = field(default_factory=list)  # full error records, not written to job.json

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("errors")
        return data


def run_verification(
    docx_path: str | Path,
    pdf_path: str | Path,
    out_dir: str | Path,
    *,
    ocr_mode: str = "auto",
    on_stage: Callable[[str], None] | None = None,
) -> VerificationRun:
    docx_path = Path(docx_path)
    pdf_path = Path(pdf_path)
    out_dir = Path(out_dir)
    notify = on_stage or (lambda _stage: None)

    names = {
        "annotated_pdf": f"{BASE_NAME}_annotated.pdf",
        "errors_csv": f"{BASE_NAME}_errors.csv",
        "report_xlsx": f"{BASE_NAME}_report.xlsx",
        "summary_md": f"{BASE_NAME}_summary.md",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    existing = [n for n in names.values() if (out_dir / n).exists()]
    if existing:
        raise FileExistsError(f"Output folder already has results: {', '.join(existing)}")

    docx_sha = sha256_of_file(docx_path)
    pdf_sha = sha256_of_file(pdf_path)

    notify("extracting")
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="extract") as pool:
        docx_future = pool.submit(extract_docx, docx_path)
        pdf_future = pool.submit(extract_pdf, pdf_path, ocr_mode=ocr_mode)
        docx = docx_future.result()
        pdf = pdf_future.result()

    notify("comparing")
    alignment = align_documents(docx.objects, pdf.objects)
    comparison = compare_documents(docx.objects, pdf.objects, alignment)
    errors = classify_result(comparison)

    try:
        notify("writing")
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="write") as pool:
            annotate_future = pool.submit(annotate_pdf, pdf_path, errors, out_dir / names["annotated_pdf"])
            report_future = pool.submit(generate_reports, errors, comparison, out_dir, base_name=BASE_NAME)
            annotate_future.result()
            report_future.result()

        notify("checking")
        verify_unchanged(docx_path, docx_sha)
        verify_unchanged(pdf_path, pdf_sha)
    except BaseException:
        for name in names.values():
            (out_dir / name).unlink(missing_ok=True)
        raise

    return VerificationRun(
        outputs=names,
        error_count=len(errors),
        severity_counts=dict(Counter(e.severity.value for e in errors)),
        comparison_summary=comparison.summary.model_dump(),
        warnings=[*pdf.document_info.warnings, *alignment.warnings, *comparison.warnings],
        docx_sha256=docx_sha,
        pdf_sha256=pdf_sha,
        errors=[e.model_dump(mode="json") for e in errors],
    )
