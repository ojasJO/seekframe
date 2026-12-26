import pytest

from seekframe.search import search
from seekframe.store import Store
from seekframe.typos import close_words, distance, fix


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def add(store, path, text):
    store.save(path, 1, 1, path, [(None, 1, text)])


@pytest.mark.parametrize(
    "a, b, d",
    [
        ("neural", "neural", 0),
        ("neural", "nueral", 1),
        ("neural", "neurl", 1),
        ("neural", "neurral", 1),
        ("neural", "neutal", 1),
        ("network", "netwrk", 1),
        ("kitten", "sitting", 3),
        ("", "abc", 3),
    ],
)
def test_distance(a, b, d):
    assert distance(a, b) == distance(b, a) == d


def test_finds_it_anyway(store):
    add(store, "ml.txt", "a neural network learns")
    files, fixed = search(store, "Nueral netwrok")
    assert (files[0]["path"], fixed) == ("ml.txt", "neural network")


def test_exact_words_are_left_alone(store):
    add(store, "a.txt", "recieve")
    add(store, "b.txt", "receive")
    files, fixed = search(store, "recieve")
    assert ([f["path"] for f in files], fixed) == (["a.txt"], None)
    # both words exist, just not in the same place
    assert search(store, "recieve receive") == ([], None)


def test_tries_the_next_word_if_they_dont_go_together(store):
    add(store, "a.txt", "form")
    add(store, "b.txt", "form")
    add(store, "c.txt", "fort walls")
    assert close_words(store, "forn") == ["form", "fort"]  # form is in more files
    assert fix(store, "forn")[0] == "form"
    assert fix(store, "forn walls")[0] == "fort walls"


def test_short_words_numbers_and_nonsense(store):
    add(store, "a.txt", "cat 2024 report")
    for query in ("cta", "2025", "zzzzzz", "???", "", '"', "one two three four"):
        assert search(store, query) == ([], None)


def test_punctuation_survives(store):
    add(store, "a.txt", "gradient-descent, explained")
    assert fix(store, 'gradeint-descent, "explained"')[0] == 'gradient-descent, "explained"'


def test_deleted_words_are_forgotten(store):
    add(store, "a.txt", "gradient")
    store.remove("a.txt")
    assert search(store, "gradeint") == ([], None)
