"""Text analysis: sentences, words, captions, cross-references, numbering patterns."""

from __future__ import annotations

import re

CAPTION_RE = re.compile(
    r"^\s*(Figure|Fig\.?|Table|Tab\.?|Equation|Eq\.?)\s*(\d+(?:\.\d+)*)\s*[:.\-\u2013\u2014]?\s*(.*)$",
    re.IGNORECASE | re.DOTALL,
)
CAPTION_STRONG_RE = re.compile(
    r"^\s*(Figure|Fig\.?|Table|Tab\.?|Equation|Eq\.?)\s*\d+(?:\.\d+)*\s*[:.\-\u2013\u2014]",
    re.IGNORECASE,
)
CROSS_REF_RE = re.compile(
    r"\b(Figure|Figs?\.|Table|Tab\.|Equations?|Eqs?\.)\s*(\d+(?:\.\d+)*)",
    re.IGNORECASE,
)
CITATION_RE = re.compile(r"\[(\d+(?:\s*[,\u2013\-]\s*\d+)*)\]")
EQ_NUMBER_RE = re.compile(r"\(\s*(\d+(?:\.\d+)*)\s*\)\s*$")
SECTION_NUMBER_RE = re.compile(r"^\s*(\d+(?:\.\d+){0,4})\.?\s+\S")
REFERENCE_HEADING_RE = re.compile(
    r"^\s*(references|bibliography|works cited|literature cited)\s*$", re.IGNORECASE
)
REFERENCE_INDEX_RE = re.compile(r"^\s*(?:\[(\d+)\]|(\d+)[.)])\s")
WORD_RE = re.compile(r"[^\W_]+(?:['\u2019\-][^\W_]+)*")

_ABBREVIATIONS = (
    "e.g.", "i.e.", "et al.", "Fig.", "Figs.", "Eq.", "Eqs.", "Tab.", "Dr.", "Mr.",
    "Mrs.", "Ms.", "Prof.", "vs.", "No.", "Vol.", "pp.", "approx.", "Ref.", "Refs.",
    "Inc.", "Ltd.", "Co.",
)
_ABBR_RES = [re.compile(re.escape(a), re.IGNORECASE) for a in _ABBREVIATIONS]
_SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])["\u201d\u2019)\]]*\s+(?=["\u201c\u2018(\[]?[A-Z0-9])')
_DOT_MARK = "\x01"


def match_caption(text: str) -> dict[str, str] | None:
    match = CAPTION_RE.match(text.strip())
    if not match:
        return None
    raw = match.group(1).lower()
    if raw.startswith("fig"):
        kind = "figure"
    elif raw.startswith("tab"):
        kind = "table"
    else:
        kind = "equation"
    return {"kind": kind, "label": match.group(2), "text": match.group(3).strip()}


def looks_like_caption(text: str, style_name: str, has_seq_field: bool) -> bool:
    """A caption needs a label pattern plus a strong signal: Caption style, a SEQ field, or 'Figure 1:' form."""
    if match_caption(text) is None:
        return False
    if style_name.strip().lower() == "caption" or has_seq_field:
        return True
    return bool(CAPTION_STRONG_RE.match(text)) and len(text.strip()) <= 300


def find_cross_references(text: str) -> list[dict[str, str]]:
    refs: list[dict[str, str]] = []
    for match in CROSS_REF_RE.finditer(text):
        raw = match.group(1).lower()
        if raw.startswith("fig"):
            kind = "figure"
        elif raw.startswith("tab"):
            kind = "table"
        else:
            kind = "equation"
        refs.append({"kind": kind, "label": match.group(2), "raw": match.group(0)})
    for match in CITATION_RE.finditer(text):
        refs.append({"kind": "citation", "label": match.group(1).replace(" ", ""), "raw": match.group(0)})
    return refs


def split_sentences(text: str) -> list[str]:
    if not text or not text.strip():
        return []
    protected = text
    for rx in _ABBR_RES:
        protected = rx.sub(lambda m: m.group(0).replace(".", _DOT_MARK), protected)
    parts = _SENTENCE_SPLIT_RE.split(protected)
    return [p.replace(_DOT_MARK, ".").strip() for p in parts if p and p.strip()]


def tokenize_words(text: str) -> list[str]:
    return WORD_RE.findall(text)


def typed_section_number(text: str) -> str | None:
    match = SECTION_NUMBER_RE.match(text)
    return match.group(1) if match else None


def reference_index(text: str) -> int | None:
    match = REFERENCE_INDEX_RE.match(text)
    if not match:
        return None
    return int(match.group(1) or match.group(2))
