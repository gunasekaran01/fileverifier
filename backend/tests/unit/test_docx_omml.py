from lxml import etree

from app.extraction.docx.omml import linearize

M_NS = 'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"'


def omath(inner: str):
    return etree.fromstring(f"<m:oMath {M_NS}>{inner}</m:oMath>")


def run(text: str) -> str:
    return f"<m:r><m:t>{text}</m:t></m:r>"


def test_superscript_renders_and_keeps_plain_text():
    result = linearize(omath(f"<m:sSup><m:e>{run('x')}</m:e><m:sup>{run('2')}</m:sup></m:sSup>"))
    assert result.latex == "x^2"
    assert result.linear == "x2"
    assert result.unsupported == []


def test_subscript_and_superscript_together():
    inner = f"<m:sSubSup><m:e>{run('x')}</m:e><m:sub>{run('i')}</m:sub><m:sup>{run('2')}</m:sup></m:sSubSup>"
    assert linearize(omath(inner)).latex == "x_i^2"


def test_fraction_uses_braces_and_linear_text():
    inner = f"<m:f><m:num>{run('a')}</m:num><m:den>{run('b+1')}</m:den></m:f>"
    result = linearize(omath(inner))
    assert result.latex == r"\frac{a}{b+1}"
    assert result.linear == "a/b+1"


def test_summation_with_limits():
    inner = (
        '<m:nary><m:naryPr><m:chr m:val="\u2211"/></m:naryPr>'
        f"<m:sub>{run('i=1')}</m:sub><m:sup>{run('n')}</m:sup><m:e>{run('x')}</m:e></m:nary>"
    )
    assert linearize(omath(inner)).latex == "\u2211_{i=1}^n x"


def test_default_delimiters_are_parentheses():
    inner = f"<m:d><m:e>{run('a+b')}</m:e></m:d>"
    assert linearize(omath(inner)).latex == "(a+b)"


def test_radical_without_degree():
    inner = (
        '<m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/>'
        f"<m:e>{run('x')}</m:e></m:rad>"
    )
    assert linearize(omath(inner)).latex == r"\sqrt{x}"


def test_greek_letters_are_preserved():
    result = linearize(omath(run("\u03b1+\u03b2")))
    assert result.linear == "\u03b1+\u03b2"


def test_unknown_construct_is_recorded_not_dropped():
    result = linearize(omath(f"<m:weird>{run('q')}</m:weird>"))
    assert "weird" in result.unsupported
    assert result.linear == "q"
