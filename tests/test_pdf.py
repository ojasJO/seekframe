import io
import sqlite3

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from seekframe.store import Store
from seekframe.sync import sync


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def make_pdf(*pages, password=None, owner=None):
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for text in pages:
        page = writer.add_blank_page(300, 300)
        if text:
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            stream = DecodedStreamObject()
            stream.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode())
            page[NameObject("/Contents")] = writer._add_object(stream)
    if password is not None:
        writer.encrypt(password, owner, algorithm="AES-256")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_finds_the_right_page(store, tmp_path):
    (tmp_path / "notes.PDF").write_bytes(make_pdf("intro", "", "gradient descent"))
    assert sync(store, tmp_path) == {"added": 1}
    hits = store.search("gradient")[0]["hits"]
    assert [(h["page"], h["line"]) for h in hits] == [(3, None)]


def test_word_split_across_lines(store, tmp_path):
    # closes the first string and starts a second one a line lower
    (tmp_path / "a.pdf").write_bytes(make_pdf("some regu-) Tj 0 -14 Td (larization here"))
    sync(store, tmp_path)
    assert store.search("regularization")


def test_scan_is_reported_once(store, tmp_path):
    (tmp_path / "scan.pdf").write_bytes(make_pdf(""))
    assert sync(store, tmp_path) == {"added": 1, "without text": 1}
    assert sync(store, tmp_path) == {"unchanged": 1}


@pytest.mark.parametrize("data", [b"", b"not a pdf", make_pdf("secret", password="x")])
def test_bad_pdf_doesnt_stop_the_sync(store, tmp_path, data):
    (tmp_path / "bad.pdf").write_bytes(data)
    (tmp_path / "good.txt").write_text("fine")
    assert sync(store, tmp_path) == {"unreadable": 1, "added": 1}
    assert store.search("fine")


def test_pdf_that_only_restricts_printing(store, tmp_path):
    # encrypted, but opens without a password
    (tmp_path / "a.pdf").write_bytes(make_pdf("hello", password="", owner="x"))
    sync(store, tmp_path)
    assert store.search("hello")


def test_pdf_that_breaks_leaves_the_index(store, tmp_path):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(make_pdf("hello"))
    sync(store, tmp_path)
    pdf.write_bytes(b"half written")
    assert sync(store, tmp_path) == {"unreadable": 1}
    assert not store.search("hello")


def test_old_index_is_rebuilt(tmp_path):
    path = tmp_path / "index.db"
    db = sqlite3.connect(path)
    db.executescript(
        "CREATE TABLE files (id INTEGER PRIMARY KEY, path, mtime, size, hash);"
        "CREATE VIRTUAL TABLE chunks USING fts5(text, file_id UNINDEXED, line UNINDEXED);"
        "INSERT INTO files VALUES (1, 'old.txt', 1, 1, 'x');"
    )
    db.close()

    store = Store(path)
    assert not store.files()
    store.save("a.pdf", 1, 1, "x", [(2, None, "hello")])
    store.close()

    # and only once
    store = Store(path)
    assert store.search("hello")[0]["hits"][0]["page"] == 2
    store.close()
