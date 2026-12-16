"""Source-file integrity checks.

The uploaded DOCX and PDF must never change. We hash them on upload and
re-verify the hash before and after every processing stage.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK_SIZE = 1024 * 1024


class SourceIntegrityError(RuntimeError):
    """Raised when a source file's SHA-256 no longer matches the recorded value."""


def sha256_of_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_of_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_unchanged(path: str | Path, expected_sha256: str) -> None:
    actual = sha256_of_file(path)
    if actual != expected_sha256:
        raise SourceIntegrityError(
            f"Source file changed during processing: {path} "
            f"(expected {expected_sha256}, got {actual})"
        )
