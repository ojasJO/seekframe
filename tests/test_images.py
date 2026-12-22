import io

import numpy as np
import pytest
from PIL import Image

from seekframe import images
from seekframe.extract import Unreadable
from seekframe.images import search_images
from seekframe.store import Store
from seekframe.sync import sync

COLOURS = {"red": (255, 0, 0), "green": (0, 255, 0), "blue": (0, 0, 255)}


class FakeClip:
    """The real model is too big for tests. This one only understands colours."""

    def __init__(self):
        self.batches = []

    def prepare(self, data):
        try:
            return np.asarray(Image.open(io.BytesIO(data)).convert("RGB")).mean(axis=(0, 1))
        except OSError as e:
            raise Unreadable(e) from e

    def embed_images(self, prepared):
        self.batches.append(len(prepared))
        vectors = np.stack(prepared).astype(np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    def embed_text(self, text):
        return np.array(COLOURS[text], dtype=np.float32) / 255


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


@pytest.fixture
def clip():
    return FakeClip()


def draw(path, colour):
    Image.new("RGB", (8, 8), COLOURS[colour]).save(path)


def test_closest_image_first(store, clip, tmp_path):
    for colour in COLOURS:
        draw(tmp_path / f"{colour}.png", colour)
    assert sync(store, tmp_path, lambda: clip) == {"added": 3}
    path, score = search_images(store, clip, "green")[0]
    assert path.endswith("green.png")
    assert score == pytest.approx(1)
    assert len(search_images(store, clip, "green", limit=2)) == 2


def test_edit_and_delete(store, clip, tmp_path):
    photo = tmp_path / "photo.png"
    draw(photo, "red")
    sync(store, tmp_path, lambda: clip)
    draw(photo, "blue")
    # both files are the same size, so make sure the time differs
    photo.touch()
    assert sync(store, tmp_path, lambda: clip) == {"updated": 1}
    assert search_images(store, clip, "blue")[0][1] == pytest.approx(1)
    assert len(store.vectors()) == 1

    photo.unlink()
    assert sync(store, tmp_path, lambda: clip) == {"removed": 1}
    assert not store.vectors()


def test_batches(store, clip, tmp_path):
    for i in range(images.BATCH + 1):
        draw(tmp_path / f"{i}.png", "red")
    assert sync(store, tmp_path, lambda: clip) == {"added": images.BATCH + 1}
    assert clip.batches == [images.BATCH, 1]


def test_broken_image(store, clip, tmp_path):
    (tmp_path / "bad.jpg").write_bytes(b"nope")
    draw(tmp_path / "ok.png", "red")
    assert sync(store, tmp_path, lambda: clip) == {"unreadable": 1, "added": 1}


def test_model_isnt_loaded_without_new_images(store, clip, tmp_path):
    draw(tmp_path / "a.png", "red")
    sync(store, tmp_path, lambda: clip)
    (tmp_path / "a.txt").write_text("hello")
    assert sync(store, tmp_path, lambda: pytest.fail("loaded")) == {"unchanged": 1, "added": 1}


def test_skipped_when_not_installed_then_picked_up(store, clip, tmp_path, monkeypatch):
    monkeypatch.setattr(images, "available", lambda: False)
    draw(tmp_path / "a.png", "red")
    assert sync(store, tmp_path) == {"images skipped": 1}
    assert sync(store, tmp_path, lambda: clip) == {"added": 1}


def test_no_images(store, clip):
    assert search_images(store, clip, "red") == []
