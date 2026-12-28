import io
import json
import zipfile

import pytest

from seekframe import office
from seekframe.cli import where
from seekframe.extract import Unreadable, extract
from seekframe.store import Store
from seekframe.sync import sync

W = 'xmlns:w="w"'


def zipped(**files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(name.replace("__", "/"), text)
    return out.getvalue()


def rels(**targets):
    links = "".join(f'<Relationship Id="{i}" Target="{t}"/>' for i, t in targets.items())
    return f'<Relationships xmlns="p">{links}</Relationships>'


def word(*paragraphs):
    body = "".join(
        f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>'
        for style, text in paragraphs
    )
    return zipped(**{
        "word/document.xml": f"<w:document {W}><w:body>{body}</w:body></w:document>",
        "word/styles.xml": f'<w:styles {W}><w:style w:styleId="berschrift1">'
        '<w:name w:val="heading 1"/></w:style></w:styles>',
    })


def slides():
    def slide(*text):
        lines = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in text)
        return f'<p:sld xmlns:p="p" xmlns:a="a">{lines}<a:p><a:fld><a:t>99</a:t></a:fld></a:p></p:sld>'

    return zipped(**{
        "ppt/presentation.xml": '<p:presentation xmlns:p="p" xmlns:r="r"><p:sldIdLst>'
        '<p:sldId id="256" r:id="b"/><p:sldId id="257" r:id="a"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(a="slides/slide1.xml", b="/ppt/slides/slide2.xml"),
        "ppt/slides/slide1.xml": slide("shown last"),
        "ppt/slides/slide2.xml": slide("shown first", "gradient descent"),
        "ppt/slides/_rels/slide2.xml.rels": rels(x="../notesSlides/notesSlide1.xml"),
        "ppt/notesSlides/notesSlide1.xml": slide("tell the joke"),
    })


def sheets():
    return zipped(**{
        "xl/workbook.xml": '<workbook xmlns="s" xmlns:r="r"><sheets>'
        '<sheet name="Marks" sheetId="1" r:id="a"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": rels(a="worksheets/sheet1.xml"),
        "xl/sharedStrings.xml": '<sst xmlns="s"><si><t>maths</t></si>'
        "<si><r><t>phy</t></r><r><t>sics</t></r></si></sst>",
        "xl/styles.xml": '<styleSheet xmlns="s"><numFmts>'
        '<numFmt numFmtId="170" formatCode="dd/mm/yy"/>'
        '<numFmt numFmtId="171" formatCode="[Red]0 &quot;days&quot;"/></numFmts>'
        '<cellXfs><xf numFmtId="0"/><xf numFmtId="170"/><xf numFmtId="171"/></cellXfs></styleSheet>',
        "xl/worksheets/sheet1.xml": '<worksheet xmlns="s"><sheetData>'
        '<row r="2"><c t="s"><v>0</v></c><c><v>85.50</v></c><c s="1"><v>46000</v></c></row>'
        '<row r="5"><c t="s"><v>1</v></c><c s="2"><v>40</v></c>'
        '<c t="inlineStr"><is><t>two\nlines</t></is></c></row>'
        '<row r="900000"><c t="b"><v>1</v></c></row></sheetData></worksheet>',
    })


NOTEBOOK = json.dumps({
    "cells": [
        {"cell_type": "markdown", "source": ["# Sorting\n", "\n", "quick sort"]},
        {"cell_type": "code", "source": "import heapq\nheapq.heapify(a)", "outputs": ["long"]},
    ]
}).encode()


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def test_word():
    chunks, _ = extract(".docx", word(("", "intro"), ("berschrift1", "Results"), ("", ""), ("", "it works")))
    assert chunks == [("paragraph", 1, "intro"), ('under "Results", paragraph', 1, "Results\nit works")]


def test_word_text_box_is_read_once():
    box = "<w:p><w:r><w:t>boxed</w:t></w:r></w:p>"
    body = (
        f'<w:document {W} xmlns:m="m"><w:body><w:p><w:r><w:t>be</w:t></w:r><w:r><w:t>fore</w:t>'
        f"<m:AlternateContent><m:Choice>{box}</m:Choice><m:Fallback>{box}</m:Fallback>"
        "</m:AlternateContent><w:tab/><w:t>after</w:t></w:r></w:p></w:body></w:document>"
    )
    chunks, _ = extract(".docx", zipped(**{"word/document.xml": body}))
    assert chunks == [("paragraph", 1, "before after\nboxed")]


def test_slides():
    assert extract(".pptx", slides())[0] == [
        ("slide 1", None, "shown first\ngradient descent"),
        ("slide 1 notes", None, "tell the joke"),
        ("slide 2", None, "shown last"),
    ]


def test_sheets():
    assert extract(".xlsx", sheets())[0] == [
        ("sheet Marks, row", 2, "maths | 85.5 | 2025-12-09\n\n\nphysics | 40 | two lines"),
        ("sheet Marks, row", 900000, "TRUE"),
    ]


def test_long_sheets_keep_their_row_numbers():
    chunks = office.group("row", [(n, f"r{n}") for n in range(1, 100) if n % 7])
    rows = [(at + i, text) for _, at, chunk in chunks for i, text in enumerate(chunk.split("\n")) if text]
    assert rows == [(n, f"r{n}") for n in range(1, 100) if n % 7]


def test_notebook():
    assert extract(".ipynb", NOTEBOOK)[0] == [
        ("cell 1, line", 1, "# Sorting\n\nquick sort"),
        ("cell 2, line", 1, "import heapq\nheapq.heapify(a)"),
    ]


def test_web_page_keeps_its_lines(store, tmp_path):
    page = (
        "<title>Trees</title>\r\n<style>\r\np {color: red}</style><script>\r\nlet red = '<b>';\r\n"
        "</script>\r\n<p\r\n class=x>an ap<b>ple</b><br>tree &amp; leaf</p><p>falls"
    )
    (tmp_path / "a.html").write_bytes(page.encode())
    sync(store, tmp_path)
    assert not store.search("red")
    hit = store.search("apple tree leaf falls")[0]["hits"][0]
    assert (hit["page"], hit["line"]) == (None, 7)


def test_where_it_is(store, tmp_path):
    (tmp_path / "a.pptx").write_bytes(slides())
    (tmp_path / "b.xlsx").write_bytes(sheets())
    (tmp_path / "c.ipynb").write_bytes(NOTEBOOK)
    (tmp_path / "~$b.xlsx").write_bytes(b"excel has it open")
    assert sync(store, tmp_path) == {"added": 3}

    def find(word):
        file = store.search(word)[0]
        return where(file, file["hits"][0])

    assert find("gradient") == "slide 1"
    assert find("physics") == "sheet Marks, row 5"
    assert find("heapify") == "cell 2, line 2"


LAUGHS = '<!DOCTYPE a [<!ENTITY a "ha">' + "".join(
    f'<!ENTITY {b} "{f"&{a};" * 50}">' for a, b in zip("abcdefg", "bcdefgh", strict=True)
) + "]>"


@pytest.mark.parametrize("data", [
    b"",
    b"\xd0\xcf\x11\xe0 what office makes when there's a password",
    word(("", "hello"))[:200],
    zipped(**{"hello.txt": "just a zip"}),
    zipped(**{"word/document.xml": "<w:p>"}),
    zipped(**{"word/document.xml": f"{LAUGHS}<p><t>&h;</t></p>"}),
    zipped(**{"word/document.xml": "<p>" * 100_000 + "</p>" * 100_000}),
])
def test_broken(store, tmp_path, data):
    with pytest.raises(Unreadable):
        extract(".docx", data)
    (tmp_path / "a.docx").write_bytes(data)
    (tmp_path / "b.txt").write_text("fine")
    assert sync(store, tmp_path) == {"unreadable": 1, "added": 1}


def test_too_big(monkeypatch):
    monkeypatch.setattr(office, "MOST_XML", 1000)
    assert extract(".docx", word(("", "hello")))
    with pytest.raises(Unreadable):
        extract(".docx", word(("", "a" * 1000)))


def test_broken_notebook():
    for data in (b"{", b"[]", b'{"cells": [{}]}'):
        with pytest.raises(Unreadable):
            extract(".ipynb", data)
