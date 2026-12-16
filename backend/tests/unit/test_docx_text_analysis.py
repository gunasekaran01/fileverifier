from app.extraction.docx.text_analysis import (
    EQ_NUMBER_RE,
    find_cross_references,
    looks_like_caption,
    match_caption,
    reference_index,
    split_sentences,
    tokenize_words,
    typed_section_number,
)


def test_match_caption_figure_with_colon():
    caption = match_caption("Figure 2: Results")
    assert caption == {"kind": "figure", "label": "2", "text": "Results"}


def test_match_caption_table_with_period():
    caption = match_caption("Table 3. Summary")
    assert caption["kind"] == "table"
    assert caption["label"] == "3"


def test_body_sentence_is_not_a_caption():
    assert not looks_like_caption("Figure 1 shows the design of the system", "Normal", False)


def test_strong_caption_pattern_is_accepted():
    assert looks_like_caption("Table 3: Summary", "Normal", False)


def test_caption_style_is_accepted_without_separator():
    assert looks_like_caption("Figure 1 shows x", "Caption", False)


def test_sentences_respect_abbreviations():
    text = "Dr. Smith et al. showed X. Then Y."
    assert split_sentences(text) == ["Dr. Smith et al. showed X.", "Then Y."]


def test_cross_references_and_citations():
    refs = find_cross_references("See Figure 3 and [4, 5].")
    kinds = {(r["kind"], r["label"]) for r in refs}
    assert ("figure", "3") in kinds
    assert ("citation", "4,5") in kinds


def test_words_keep_hyphenated_terms():
    assert "state-of-the-art" in tokenize_words("a state-of-the-art, method")


def test_typed_section_number():
    assert typed_section_number("3.2 Methods") == "3.2"
    assert typed_section_number("Methods") is None


def test_reference_index_from_bracket_and_number():
    assert reference_index("[12] Doe J. Title.") == 12
    assert reference_index("7. Smith A. Title.") == 7


def test_equation_number_at_end_of_paragraph():
    match = EQ_NUMBER_RE.search("E = mc^2 (2.1)")
    assert match is not None and match.group(1) == "2.1"
