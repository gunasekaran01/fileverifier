from lxml import etree

from app.extraction.docx.charts import parse_chart_xml
from app.extraction.docx.numbering import NumberingIndex, format_number, to_roman

C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"

CHART_XML = f"""<?xml version="1.0" encoding="UTF-8"?>
<c:chartSpace xmlns:c="{C_NS}" xmlns:a="{A_NS}">
  <c:chart>
    <c:title><c:tx><c:rich><a:p><a:r><a:t>Sales</a:t></a:r></a:p></c:rich></c:tx></c:title>
    <c:autoTitleDeleted val="0"/>
    <c:plotArea>
      <c:barChart>
        <c:barDir val="col"/>
        <c:grouping val="clustered"/>
        <c:ser>
          <c:idx val="0"/>
          <c:tx><c:strRef><c:f>Sheet1!$B$1</c:f><c:strCache><c:ptCount val="1"/>
            <c:pt idx="0"><c:v>2025</c:v></c:pt></c:strCache></c:strRef></c:tx>
          <c:cat><c:strRef><c:strCache>
            <c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt>
          </c:strCache></c:strRef></c:cat>
          <c:val><c:numRef><c:numCache>
            <c:pt idx="0"><c:v>10</c:v></c:pt><c:pt idx="1"><c:v>12.5</c:v></c:pt>
          </c:numCache></c:numRef></c:val>
        </c:ser>
      </c:barChart>
      <c:catAx><c:axId val="1"/><c:title><c:tx><c:rich><a:p><a:r><a:t>Quarter</a:t></a:r></a:p></c:rich></c:tx></c:title></c:catAx>
    </c:plotArea>
    <c:legend><c:legendPos val="b"/></c:legend>
  </c:chart>
</c:chartSpace>
""".encode("utf-8")


def test_parse_chart_xml_reads_type_title_axes_and_series():
    data = parse_chart_xml(CHART_XML)
    assert data["chart_types"] == [{"type": "bar", "direction": "col", "grouping": "clustered"}]
    assert data["title"] == "Sales"
    assert data["axes"][0]["title"] == "Quarter"
    assert data["legend"] == {"present": True, "position": "b"}
    series = data["series"][0]
    assert series["name"] == "2025"
    assert series["categories"] == ["Q1", "Q2"]
    assert series["values"] == [10.0, 12.5]
    assert data["data_labels_shown"] is False


def test_numbering_restarts_deeper_levels():
    numbering_xml = f"""<w:numbering xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:abstractNum w:abstractNumId="0">
        <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl>
        <w:lvl w:ilvl="1"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1.%2"/></w:lvl>
      </w:abstractNum>
      <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
    </w:numbering>"""
    index = NumberingIndex(etree.fromstring(numbering_xml.encode()))
    assert index.next_label(1, 0) == ("1.", 1)
    assert index.next_label(1, 1) == ("1.1", 1)
    assert index.next_label(1, 1) == ("1.2", 2)
    assert index.next_label(1, 0) == ("2.", 2)
    assert index.next_label(1, 1) == ("2.1", 1)


def test_roman_and_letter_formats():
    assert to_roman(14) == "XIV"
    assert format_number(3, "lowerLetter") == "c"
    assert format_number(1, "upperRoman") == "I"
