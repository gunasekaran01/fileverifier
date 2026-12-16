import pytest

from app.core.integrity import SourceIntegrityError, sha256_of_bytes, sha256_of_file, verify_unchanged


def test_hash_matches_bytes_hash(tmp_path):
    payload = b"original document bytes"
    f = tmp_path / "source.docx"
    f.write_bytes(payload)
    assert sha256_of_file(f) == sha256_of_bytes(payload)


def test_verify_unchanged_passes_when_untouched(tmp_path):
    f = tmp_path / "source.pdf"
    f.write_bytes(b"%PDF-1.7 content")
    expected = sha256_of_file(f)
    verify_unchanged(f, expected)  # should not raise


def test_verify_unchanged_detects_modification(tmp_path):
    f = tmp_path / "source.pdf"
    f.write_bytes(b"%PDF-1.7 content")
    expected = sha256_of_file(f)
    f.write_bytes(b"%PDF-1.7 tampered")
    with pytest.raises(SourceIntegrityError):
        verify_unchanged(f, expected)
