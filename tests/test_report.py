from pathlib import Path

import pytest
from test_meaning import FakeMeaning
from test_papers import APPLE, LEAF, paper

from seekframe import report
from seekframe.papers import covered, paper_files
from seekframe.store import Store
from seekframe.sync import sync

# the fake model can only tell them apart if they're about one of its topics
REST = [f"What is the name of thing number {word} ?" for word in ("one", "two", "three", "four")]


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def found(store, folder):
    return report.repeats(store, FakeMeaning(), folder)


def years(kind):
    return [e["year"] for e in kind["examples"]]


def test_years_count_and_not_sets(store, tmp_path):
    for name in ("2024 set 1", "2024 set 2", "2024 set 3"):
        paper(tmp_path, f"{name}.txt", LEAF, APPLE, *REST)
    paper(tmp_path, "2026.txt", APPLE, "Where is gravity used ?", *REST)
    sync(store, tmp_path, load_meaning=FakeMeaning)
    kinds = found(store, tmp_path)
    fruit = next(k for k in kinds if "apple" in k["examples"][0]["text"] or "gravity" in k["text"])
    assert years(fruit) == [2026, 2024]
    # three sets had it, but that was one year
    assert not any("leaf" in e["text"] for k in kinds for e in k["examples"])


def test_what_the_notes_dont_have(store, tmp_path):
    papers = tmp_path / "physics"
    papers.mkdir()
    paper(papers, "2024.txt", LEAF, APPLE, *REST)
    paper(papers, "2025.txt", LEAF, APPLE, *REST)
    # says it's a paper but has no questions, so it doesn't count as notes
    (papers / "2023.txt").write_text("Maximum Marks : 80\ngravity gravity")
    (tmp_path / "bio.txt").write_text("photosynthesis happens in a leaf")
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert len(paper_files(store)) == 3
    kinds = {k["text"]: k["file"] for k in found(store, papers)}
    assert kinds[APPLE] is None
    assert kinds[LEAF]["path"].endswith("bio.txt") and kinds[LEAF]["line"] == 1
    assert covered(store, FakeMeaning(), APPLE) == []


def test_format_is_left_out():
    rule = "Match column one with column two and choose the correct option"
    texts = [f"{rule} : {word} rivers" for word in ("a", "b", "c", "d", "e")] + ["Name the rivers"]
    kept = report.without_format(texts, range(6))
    assert kept == [": a rivers", ": b rivers", ": c rivers", ": d rivers", ": e rivers", "Name the rivers"]
    # the same question five times isn't a format
    assert report.without_format(texts, [0, 0, 0, 0, 0, 5]) == texts


@pytest.mark.parametrize("text", [
    "Answer any four of the following five questions in 40 words each : (i) Who is he ?",
    "Complete ANY TEN of twelve of the following tasks, as directed",
    "Answer any 5 out of the given 6 questions.",
    "Long answer type questions carry 5 marks each.",
])
def test_not_one_question(text):
    assert report.SKIP.search(text)
    assert not report.SKIP.search("Read the extracts and answer the questions for any one of the two.")


def test_folders(store, tmp_path):
    for folder, *names in (("sci", "2024", "2025"), ("art", "2024"), ("old/sci", "2020", "2021")):
        (tmp_path / folder).mkdir(parents=True)
        for name in names:
            paper(tmp_path / folder, f"{name}.txt", LEAF, *REST)
    sync(store, tmp_path, load_meaning=FakeMeaning)
    options = report.folders(store)
    assert options == sorted([tmp_path / "sci", tmp_path / "old/sci"])
    # there are two of them
    assert report.pick(options, "sci") is None
    assert report.pick(options, str(tmp_path / "sci").upper()) == tmp_path / "sci"
    assert report.pick(options[:1], " SCI ") == options[0]
    assert found(store, Path(tmp_path, "nothing")) == []
