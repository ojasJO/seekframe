import os
from pathlib import Path

import pytest

from seekframe.store import MARK, Store
from seekframe.sync import sync


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def test_add_edit_delete(store, tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("the cat sat")
    assert sync(store, tmp_path) == {"added": 1}
    assert len(store.search("cat")) == 1

    note.write_text("a dog was barking")
    assert sync(store, tmp_path) == {"updated": 1}
    assert not store.search("cat")
    assert len(store.search("dog")) == 1

    note.unlink()
    assert sync(store, tmp_path) == {"removed": 1}
    assert not store.search("dog")


def test_same_content_new_mtime(store, tmp_path):
    note = tmp_path / "note.txt"
    note.write_text("hello")
    sync(store, tmp_path)
    os.utime(note, (1, 1))
    assert sync(store, tmp_path) == {"unchanged": 1}


def test_line_numbers(store, tmp_path):
    (tmp_path / "long.txt").write_text("filler\n" * 45 + "needle\n")
    sync(store, tmp_path)
    assert store.search("needle")[0]["hits"][0]["line"] == 46


def test_line_is_the_one_in_the_preview(store, tmp_path):
    (tmp_path / "a.md").write_text("cats\n" + "\n" * 5 + "filler " * 40 + "\n\nblack cats\r\ncats")
    sync(store, tmp_path)
    hit = store.search("black cats")[0]["hits"][0]
    assert (hit["line"], hit["preview"].count(MARK[0])) == (9, 3)


def test_lines_are_counted_like_an_editor(store, tmp_path):
    # python also splits on these, editors don't
    (tmp_path / "a.txt").write_bytes("one\ftwo\u2028three\x85four\r\nneedle".encode())
    sync(store, tmp_path)
    assert store.search("needle")[0]["hits"][0]["line"] == 2


def test_missing_folder_keeps_index(store, tmp_path):
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.txt").write_text("keep me")
    sync(store, folder)
    folder.rename(tmp_path / "moved")
    with pytest.raises(NotADirectoryError):
        sync(store, folder)
    assert store.search("keep")


def test_syncing_one_folder_leaves_others(store, tmp_path):
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.txt").write_text(name)
        sync(store, tmp_path / name)
    (tmp_path / "one" / "a.txt").unlink()
    sync(store, tmp_path / "two")
    assert store.search("one")


def test_locked_file_is_retried(store, tmp_path, monkeypatch):
    (tmp_path / "a.txt").write_text("hello")

    def locked(self):
        raise PermissionError

    with monkeypatch.context() as m:
        m.setattr(Path, "read_bytes", locked)
        assert sync(store, tmp_path) == {"failed": 1}
    assert sync(store, tmp_path) == {"added": 1}


@pytest.mark.parametrize("query", ['"', "c++", "a AND", "", "foo:bar", "*"])
def test_odd_queries_dont_crash(store, query):
    assert store.search(query) == []


def test_installed_packages_are_skipped(store, tmp_path):
    libs = tmp_path / "libs"
    (libs / "numpy").mkdir(parents=True)
    (libs / "numpy" / "core.py").write_text("needle")
    assert sync(store, tmp_path) == {"added": 1}

    # already indexed ones go away too
    (libs / "numpy-2.0.dist-info").mkdir()
    assert sync(store, tmp_path) == {"removed": 1}
