from itertools import pairwise

import cv2
import numpy as np
import pytest
from fake import COLOURS, FakeClip

from seekframe import images, video
from seekframe.cli import clock
from seekframe.images import search_images
from seekframe.store import Store
from seekframe.sync import sync


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def film(path, *scenes, fps=10):
    """scenes are (colour, seconds)"""
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (64, 48))
    assert out.isOpened()
    for colour, seconds in scenes:
        frame = np.full((48, 64, 3), COLOURS[colour][::-1], dtype=np.uint8)
        for _ in range(int(seconds * fps)):
            out.write(frame)
    out.release()


def test_one_frame_per_scene_with_the_right_time(tmp_path):
    film(tmp_path / "a.mp4", ("red", 10), ("green", 7), ("red", 5))
    found = list(video.frames(tmp_path / "a.mp4"))
    assert [round(second) for second, _ in found] == [0, 10, 17]
    # and it's rgb, not opencv's bgr
    assert found[0][1].mean(axis=(0, 1)).argmax() == 0


def test_search_gives_the_moment(store, tmp_path):
    film(tmp_path / "a.mp4", ("red", 10), ("green", 7), ("red", 5))
    film(tmp_path / "b.mp4", ("blue", 5))
    assert sync(store, tmp_path, FakeClip) == {"added": 2}
    best = search_images(store, FakeClip(), "green")[0]
    assert best["path"].endswith("a.mp4")
    assert round(best["hits"][0][1]) == 10
    assert sync(store, tmp_path, lambda: pytest.fail("loaded")) == {"unchanged": 2}


def test_close_moments_are_merged(store):
    vector = np.array([1, 0, 0], dtype=np.float32).tobytes()
    store.save("a.mp4", 1, 1, "x", vectors=[(float(s), vector) for s in range(12)])
    store.save("b.jpg", 1, 1, "x", vectors=[(None, vector)])
    files = {f["path"]: f["hits"] for f in search_images(store, FakeClip(), "red")}
    seconds = sorted(second for _, second in files["a.mp4"])
    assert len(seconds) >= 2
    assert all(b - a >= images.APART for a, b in pairwise(seconds))
    assert len(files["b.jpg"]) == 1


def test_weak_moments_are_left_out(store):
    red, green = (np.array(v, dtype=np.float32).tobytes() for v in ([1, 0, 0], [0, 1, 0]))
    store.save("a.mp4", 1, 1, "x", vectors=[(0.0, red), (20.0, green)])
    assert search_images(store, FakeClip(), "red")[0]["hits"] == [(1.0, 0.0)]


def test_deleting_a_video_removes_every_frame(store, tmp_path):
    film(tmp_path / "a.mp4", ("red", 3), ("green", 3))
    sync(store, tmp_path, FakeClip)
    assert len(store.vectors()) == 2
    (tmp_path / "a.mp4").unlink()
    assert sync(store, tmp_path, FakeClip) == {"removed": 1}
    assert not store.vectors()


def test_broken_video(store, tmp_path):
    (tmp_path / "bad.mp4").write_bytes(b"nope")
    (tmp_path / "ok.txt").write_text("fine")
    assert sync(store, tmp_path, FakeClip) == {"unreadable": 1, "added": 1}


def test_skipped_without_opencv(store, tmp_path, monkeypatch):
    monkeypatch.setattr(video, "available", lambda: False)
    (tmp_path / "a.mp4").write_bytes(b"")
    assert sync(store, tmp_path, FakeClip) == {"videos skipped": 1}


@pytest.mark.parametrize("second, text", [(0, "0:00"), (83.9, "1:23"), (3725, "1:02:05")])
def test_clock(second, text):
    assert clock(second) == text
