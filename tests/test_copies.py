import pytest
from fake import FakeClip
from test_fusion import paths, picture

from seekframe.search import only_pictures, search
from seekframe.store import Store

LETTER = " ".join(f"word{n}" for n in range(100)) + " red "


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def add(store, path, text, digest=None):
    store.save(path, 1, 1, digest or path, [(None, 1, text)])


def test_nearly_the_same_is_one_result(store):
    add(store, "a.docx", LETTER + "monday")
    add(store, "a.pdf", LETTER + "tuesday")
    add(store, "other.txt", LETTER + " ".join(f"new{n}" for n in range(15)))
    files = search(store, "red")[0]
    assert sorted(paths(files) + files[0]["copies"] + files[1]["copies"]) == [
        "a.docx", "a.pdf", "other.txt"
    ]
    assert {len(f["copies"]) for f in files} == {0, 1}
    assert next(f for f in files if f["path"] == "other.txt")["copies"] == []


def test_short_files_have_to_be_identical(store):
    add(store, "a.txt", "red paint for the door")
    add(store, "b.txt", "red paint for the door!")
    assert len(search(store, "red")[0]) == 2
    add(store, "c.txt", "red paint for the door", "a.txt")
    files = search(store, "red")[0]
    assert len(files) == 2
    assert sum(len(f["copies"]) for f in files) == 1


def test_photos_with_the_same_words_stay_apart(store):
    add(store, "a.png", LETTER)
    add(store, "b.png", LETTER)
    assert len(search(store, "red")[0]) == 2


def test_only_pictures(store):
    picture(store, "a.jpg", 1, 0, 0)
    picture(store, "b.jpg", 1, 0.1, 0)
    assert [f["copies"] for f in only_pictures(store, FakeClip(), "red", 10)] == [[], []]


def test_many_copies_dont_hide_the_rest(store):
    for n in range(70):
        add(store, f"{n}.txt", "red red red " + LETTER)
    add(store, "last.txt", "one red thing in a much longer text " + "about something else " * 200)
    files = search(store, "red")[0]
    assert len(files) == 2
    assert len(files[0]["copies"]) == 69
    assert files[1]["path"] == "last.txt"
