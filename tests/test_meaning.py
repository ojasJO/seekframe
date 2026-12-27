import numpy as np
import pytest

from seekframe.meaning import SIZE, add_meaning, cut, whole_words
from seekframe.search import fuse, search
from seekframe.store import Store
from seekframe.sync import sync

TOPICS = (("photosynthesis", "sunlight", "leaf"), ("gravity", "fall", "apple"))


class FakeMeaning:
    """Knows two topics, and which words belong to them."""

    asked = 0

    def embed(self, texts):
        FakeMeaning.asked += len(texts)
        rows = [[sum(t.lower().count(w) for w in words) for words in TOPICS] + [0.01] for t in texts]
        rows = np.array(rows, dtype=np.float32)
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)

    def embed_question(self, text):
        return self.embed([text])[0]


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def ask(store, question):
    return search(store, question, meaning=FakeMeaning())[0]


def test_finds_it_without_the_words(store, tmp_path):
    (tmp_path / "bio.txt").write_text("notes\n\nphotosynthesis happens here\n")
    (tmp_path / "physics.txt").write_text("gravity pulls")
    sync(store, tmp_path, load_meaning=FakeMeaning)
    (file,) = ask(store, "why does sunlight matter")
    assert file["path"].endswith("bio.txt") and "text" not in file
    (hit,) = file["means"]["hits"]
    assert (hit["line"], hit["page"], hit["preview"][:5]) == (1, None, "notes")
    assert ask(store, "something else entirely") == []


def test_preview_and_line_are_the_part_that_fits(store):
    text = "filler words here\n" * 30 + "the apple fell down\n" + "more filler\n" * 5
    store.save("a.txt", 1, 1, "x", [(None, 21, text)])
    add_meaning(store, FakeMeaning)
    hit = ask(store, "why things fall")[0]["means"]["hits"][0]
    assert "apple" in hit["preview"] and len(hit["preview"]) <= 210
    # it's the line the preview starts on
    first = hit["preview"].strip(".").split("\n")[0]
    assert text.split("\n")[hit["line"] - 21].endswith(first)


def test_exact_words_come_first(store):
    store.save("about.txt", 1, 1, "x", [(None, 1, "gravity and the apple")])
    store.save("exact.txt", 1, 1, "y", [(None, 1, "they fall")])
    add_meaning(store, FakeMeaning)
    exact, about = ask(store, "fall")
    assert (exact["path"], about["path"]) == ("exact.txt", "about.txt")
    # the same block isn't shown twice
    assert exact["means"]["hits"] == []


def test_same_text_doesnt_count_twice():
    looks = [{"path": "dog.jpg", "hits": [(0.31, None)]}]
    book = [{"path": "book.pdf"}]
    both = {f["path"]: f["score"] for f in fuse(book, looks, 0, book)}
    assert both["book.pdf"] == both["dog.jpg"]


def test_only_done_once(store, tmp_path):
    note = tmp_path / "a.txt"
    note.write_text("gravity")
    sync(store, tmp_path, load_meaning=FakeMeaning)
    before = FakeMeaning.asked
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert FakeMeaning.asked == before
    note.write_text("photosynthesis")
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert (FakeMeaning.asked, len(store.meaning())) == (before + 1, 1)
    note.unlink()
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert not store.has_meaning()


def test_old_index_gets_it_without_reading_the_files(tmp_path):
    db = tmp_path / "index.db"
    old = Store(db)
    old.save("gone.txt", 1, 1, "x", [(None, 1, "gravity")])
    old.db.execute("DROP TABLE passages")
    old.close()
    store = Store(db)
    add_meaning(store, FakeMeaning)
    assert ask(store, "why things fall")[0]["path"] == "gone.txt"
    store.close()


def test_cut():
    assert cut("short") == [0]
    text = "x" * 2000
    starts = cut(text)
    assert starts[0] == 0 and starts[-1] + SIZE >= len(text)
    assert len(cut("x" * 10**6)) == 20


def test_whole_words():
    text = "one two three four"
    assert whole_words(text, 0, text) == text
    assert whole_words(text, 1, text[1:10]) == "two"
