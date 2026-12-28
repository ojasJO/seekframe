import io

import pytest
from fake import FakeClip
from PIL import Image
from test_pdf import make_pdf

from seekframe.store import Store
from seekframe.sync import sync


class FakeReader:
    def __init__(self, text="fuse box"):
        self.text = text
        self.sizes = []

    def read(self, image):
        self.sizes.append(image.size)
        return self.text

    def look(self, image):
        return self.read(image), False


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def picture():
    out = io.BytesIO()
    Image.new("RGB", (40, 20), "red").save(out, "PNG")
    return out.getvalue()


def test_only_pages_without_text_are_read(store, tmp_path):
    (tmp_path / "a.pdf").write_bytes(make_pdf("typed", "", "typed too"))
    reader = FakeReader()
    assert sync(store, tmp_path, FakeClip, lambda: reader) == {"added": 1}
    assert len(reader.sizes) == 1
    assert store.search("fuse")[0]["hits"][0]["page"] == 2
    assert store.search("typed")


def test_text_in_a_picture(store, tmp_path):
    (tmp_path / "a.png").write_bytes(picture())
    sync(store, tmp_path, FakeClip, FakeReader)
    assert store.search("fuse")[0]["hits"][0]["line"] == 1
    assert store.has_vectors()


def test_model_isnt_loaded_for_nothing(store, tmp_path):
    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "a.pdf").write_bytes(make_pdf("typed"))

    def load():
        raise AssertionError

    assert sync(store, tmp_path, load, load) == {"added": 2}


def test_installing_ocr_later(store, tmp_path):
    (tmp_path / "scan.pdf").write_bytes(make_pdf(""))
    (tmp_path / "typed.pdf").write_bytes(make_pdf("typed"))
    (tmp_path / "a.png").write_bytes(picture())
    sync(store, tmp_path, FakeClip)
    assert not store.search("fuse")

    assert sync(store, tmp_path, FakeClip, FakeReader) == {"updated": 2, "unchanged": 1}
    assert len(store.search("fuse")) == 2
    assert sync(store, tmp_path, FakeClip, FakeReader) == {"unchanged": 3}


def test_scan_with_nothing_on_it(store, tmp_path):
    (tmp_path / "scan.pdf").write_bytes(make_pdf(""))
    assert sync(store, tmp_path, FakeClip, lambda: FakeReader("")) == {
        "added": 1,
        "without text": 1,
    }
    assert sync(store, tmp_path, FakeClip, FakeReader) == {"unchanged": 1}
