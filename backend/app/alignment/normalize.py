"""Text normalization for alignment.

Removes presentation noise that differs between DOCX and PDF (ligatures, soft
hyphens, typographic quotes and dashes, line-end hyphenation, list labels)
without changing the words. Case and punctuation are kept, because
differences there can be real errors.
"""

from __future__ import annotations

import re
import unicodedata

_CHAR_MAP = {
    "\u00ad": "",  # soft hyphen
    "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"',
    "\u2013": "-", "\u2014": "-", "\u2212": "-", "\u2010": "-", "\u2011": "-",
    "\u00a0": " ",
}
_LINE_HYPHEN_RE = re.compile(r"(\w)-\s*\n\s*(\w)")
_WS_RE = re.compile(r"\s+")
_LEADING_LABEL_RE = re.compile(
    r"^\s*(?:\d+(?:\.\d+)*\.?|[A-Z]\.|[ivxlc]+\.|\(\w{1,4}\)|[\u2022\u25cf-])\s+"
)


def normalize_text(text: str | None) -> str:
    """Canonical form of visible text: NFKC, mapped punctuation, single spaces."""
    if not text:
        return ""
    out = unicodedata.normalize("NFKC", text)
    for src, dst in _CHAR_MAP.items():
        out = out.replace(src, dst)
    out = _LINE_HYPHEN_RE.sub(r"\1\2", out)
    return _WS_RE.sub(" ", out).strip()


def comparison_key(text: str | None) -> str:
    """Normalized text with a leading section or list label removed, used for similarity.

    A DOCX heading with auto-numbering ("3.2 Methods") and a PDF heading with the
    number printed as text ("3.2 Methods") then compare equal.
    """
    return _LEADING_LABEL_RE.sub("", normalize_text(text), count=1)
