import sys
from types import SimpleNamespace

import pytest
from fake import FakeClip
from test_video import film

from seekframe.speech import Listener, join
from seekframe.store import Store
from seekframe.sync import sync


class FakeListener:
    def listen(self, path):
        return [(0.0, "welcome back"), (83.9, "this is called gradient descent")]


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def test_finds_when_it_was_said(store, tmp_path):
    film(tmp_path / "lecture.mp4", ("red", 3))
    assert sync(store, tmp_path, FakeClip, load_listener=FakeListener) == {"added": 1}
    hits = store.search("gradient")[0]["hits"]
    assert [(h["second"], h["page"], h["line"]) for h in hits] == [(83.9, None, None)]
    # the start of a video is second 0, not "no time"
    assert store.search("welcome")[0]["hits"][0]["second"] == 0
    assert store.search("lecture")[0]["hits"][0]["second"] is None
    assert store.has_vectors()


def test_installing_speech_later(store, tmp_path):
    film(tmp_path / "a.mp4", ("red", 3))
    sync(store, tmp_path, FakeClip)
    # having ocr doesn't help with a video
    assert sync(store, tmp_path, FakeClip, lambda: None) == {"unchanged": 1}
    assert sync(store, tmp_path, FakeClip, load_listener=FakeListener) == {"updated": 1}
    assert store.search("gradient")
    assert sync(store, tmp_path, FakeClip, load_listener=FakeListener) == {"unchanged": 1}


def test_recordings(store, tmp_path):
    (tmp_path / "lecture.mp3").write_bytes(b"sound")
    # no need for clip, and the name works without speech
    assert sync(store, tmp_path) == {"added": 1}
    assert store.search("lecture") and not store.search("gradient")
    assert sync(store, tmp_path, load_listener=FakeListener) == {"updated": 1}
    assert store.search("gradient")[0]["hits"][0]["second"] == 83.9
    assert not store.has_vectors()
    assert sync(store, tmp_path, load_listener=FakeListener) == {"unchanged": 1}


def test_sound_effects_arent_listened_to(monkeypatch):
    part = SimpleNamespace(start=0, end=1, text="hi")
    listener = Listener.__new__(Listener)
    listener.model = SimpleNamespace(transcribe=lambda *a, **k: ([part], None))
    monkeypatch.setitem(sys.modules, "av", SimpleNamespace(FFmpegError=OSError))
    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace())
    audio = SimpleNamespace(decode_audio=lambda path: [0] * 5 * 16000)
    monkeypatch.setitem(sys.modules, "faster_whisper.audio", audio)
    assert listener.listen("ping.wav") == []
    # a short video is still a video
    assert listener.listen("clip.mp4") == [(0, "hi")]


def test_short_sentences_are_joined():
    parts = [(0, 4, " So the slope"), (4, 8, " goes down."), (8, 12, " Next,"), (12, 13, " trees.")]
    assert join(parts) == [(0, "So the slope goes down. Next,"), (12, "trees.")]


def test_not_across_a_pause():
    assert join([(0, 2, "one"), (6, 7, "two")]) == [(0, "one"), (6, "two")]
    assert join([]) == []
