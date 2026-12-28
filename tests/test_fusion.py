import numpy as np
import pytest
from fake import FakeClip

from seekframe.search import fuse, search
from seekframe.store import MARK, Store


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def picture(store, path, *rgb):
    vector = np.array(rgb, dtype=np.float32)
    store.save(path, 1, 1, path, vectors=[(None, (vector / np.linalg.norm(vector)).tobytes())])


def paths(files):
    return [f["path"] for f in files]


def test_text_and_pictures_in_one_list(store):
    store.save("notes.txt", 1, 1, "x", [(None, 1, "red paint")])
    picture(store, "IMG_1.jpg", 1, 0, 0)
    assert paths(search(store, "red", FakeClip())[0]) == ["notes.txt", "IMG_1.jpg"]
    assert paths(search(store, "red")[0]) == ["notes.txt"]


def test_matching_both_ways_wins(store):
    store.save("notes.txt", 1, 1, "x", [(None, 1, "red red red")])
    picture(store, "IMG_1.jpg", 1, 0, 0)
    picture(store, "red.jpg", 1, 0.1, 0)
    best = search(store, "red", FakeClip())[0][0]
    assert best["path"] == "red.jpg"
    assert "text" in best and "looks" in best


def test_unrelated_pictures_are_left_out(store):
    picture(store, "sky.jpg", 0, 0, 1)
    assert search(store, "red", FakeClip())[0] == []
    # clearly worse than the best one
    picture(store, "rose.jpg", 1, 0, 0)
    picture(store, "brown.jpg", 1, 1, 0)
    assert paths(search(store, "red", FakeClip())[0]) == ["rose.jpg"]


def test_position_counts_not_score():
    text = [{"path": "a"}, {"path": "b"}]
    looks = [{"path": "c", "hits": [(0.35, None)]}, {"path": "b", "hits": [(0.31, None)]}]
    assert paths(fuse(text, looks)) == ["b", "a", "c"]


def test_weak_pictures_dont_beat_the_exact_words():
    text = [{"path": name} for name in "abcdef"]
    assert paths(fuse(text, [{"path": "x", "hits": [(0.31, None)]}])) == list("axbcdef")
    assert paths(fuse(text, [{"path": "x", "hits": [(0.265, None)]}])) == list("abcdxef")
    # still first when nothing else matches
    assert paths(fuse([], [{"path": "x", "hits": [(0.23, None)]}])) == ["x"]


def test_fixed_spelling_goes_below_a_good_picture():
    text, looks = [{"path": "a"}], [{"path": "x", "hits": [(0.31, None)]}]
    assert paths(fuse(text, looks)) == ["a", "x"]
    assert paths(fuse(text, looks, text_penalty=3)) == ["x", "a"]


def test_file_names_are_searchable(store):
    store.save("C:/photos/goa_trip-2025.jpg", 1, 1, "x")
    hit = store.search("goa")[0]["hits"][0]
    assert (hit["page"], hit["line"], hit["preview"]) == (None, None, MARK[0] + "goa" + MARK[1] + "_trip-2025")


def test_limit(store):
    for i in range(4):
        store.save(f"{i}.txt", 1, 1, str(i), [(None, 1, "red")])
    assert len(search(store, "red", limit=2)[0]) == 2
