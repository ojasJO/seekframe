import pytest

from seekframe.store import MARK, Store


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def add(store, path, *pages):
    store.save(path, 1, 1, path, [(i, None, text) for i, text in enumerate(pages, start=1)])


def test_big_file_doesnt_bury_the_rest(store):
    add(store, "big.pdf", *["cats"] * 50)
    add(store, "small.pdf", "a much longer page that only mentions cats once in passing")
    big, small = store.search("cats", limit=2)
    assert (big["path"], big["total"], len(big["hits"])) == ("big.pdf", 50, 3)
    assert (small["path"], small["total"]) == ("small.pdf", 1)


def test_best_file_and_page_first(store):
    long = "filler " * 50
    add(store, "weak.pdf", long + "cats")
    add(store, "strong.pdf", long + "cats", "cats")
    results = store.search("cats")
    assert [f["path"] for f in results] == ["strong.pdf", "weak.pdf"]
    assert [h["page"] for h in results[0]["hits"]] == [2, 1]
    assert results[0]["hits"][0]["preview"] == MARK[0] + "cats" + MARK[1]


def test_limit_counts_files(store):
    for name in "abc":
        add(store, name, "cats", "cats")
    assert len(store.search("cats", limit=2)) == 2
