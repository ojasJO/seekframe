import pytest
from test_meaning import FakeMeaning

from seekframe.papers import asked, split_questions, year_of
from seekframe.store import Store
from seekframe.sync import sync

FRONT = """Roll No.
Time allowed : 3 hours Maximum Marks : 80
Read the following instructions and follow them :
1. This question paper contains 6 questions.
2. All of the questions are compulsory.
3. Section A – questions 1 to 4 are for 1 mark.
"""
PAGE_ONE = """SECTION A
1. What is the use of sunlight in a leaf ?
(a) food (b) water
2. Why does an apple fall to the ground ? 3. Which of the following is a metal ?
12/1/1
4
Page 3 of 9 P.T.O.
"""
PAGE_TWO = """4. Name the gas that is given out by a plant.
Questions number 5 and 6 are long. Write in the space given.
SECTION B
5. (a) Explain how the
Page 4 of 9
"""
PAGE_THREE = """leaf is made. Do it in these steps :
1. the parts
2. the use of each
6. Write a note on gravity.
"""
HINDI = "1. 市可 TRA (a) fas\n2. 3市 shHien\n3. aUS\n4. fah\n5. T3\n6. HRAR"


def test_split():
    questions = split_questions(
        [(1, FRONT), (2, HINDI), (3, PAGE_ONE), (4, HINDI), (5, PAGE_TWO), (6, PAGE_THREE)]
    )
    assert [(page, number) for page, number, _ in questions] == [
        (3, 1), (3, 2), (3, 3), (5, 4), (5, 5), (6, 6),
    ]
    text = [t for _, _, t in questions]
    assert text[0] == "What is the use of sunlight in a leaf ? (a) food (b) water"
    # two on one line, and no page number or instructions at the end
    assert text[1] == "Why does an apple fall to the ground ?"
    assert text[2].startswith("Which") and "12/1/1" not in text[2] and "P.T.O" not in text[2]
    assert text[3] == "Name the gas that is given out by a plant."
    # goes on over the page, and has a list in it
    assert text[4].startswith("(a) Explain how the leaf is made.") and "2. the use" in text[4]


def test_numbers_without_a_dot():
    page = "\n".join(f"{n} What is the name of this one ?\n1" for n in range(1, 7))
    assert [n for _, n, _ in split_questions([(1, page)])] == [1, 2, 3, 4, 5, 6]


def test_one_that_couldnt_be_read():
    page = "\n".join(f"{n}. What is the name of this one ?" for n in (1, 2, 4, 5, 6, 7))
    assert [n for _, n, _ in split_questions([(1, page)])] == [1, 2, 4, 5, 6, 7]


def test_year():
    assert year_of("x/2024_Board__31.pdf") == 2024
    assert year_of("2025-26 sample.pdf") == 2025
    assert year_of("2019/120245.pdf") is None


@pytest.fixture
def store():
    s = Store(":memory:")
    yield s
    s.close()


def paper(folder, name, *questions):
    lines = [f"{n}. {q}" for n, q in enumerate(questions, start=1)]
    (folder / name).write_text("\n".join([FRONT, "SECTION A", *lines]))


LEAF = "What is the use of sunlight in a leaf ?"
APPLE = "Why does an apple fall to the ground ?"
REST = ["What is the name of this ?"] * 4


def test_asked(store, tmp_path):
    paper(tmp_path, "2024.txt", LEAF, APPLE, *REST)
    paper(tmp_path, "2026.txt", APPLE, *REST, LEAF)
    (tmp_path / "notes.txt").write_text("\n".join(f"{n}. the apple is in a list" for n in range(9)))
    sync(store, tmp_path, load_meaning=FakeMeaning)
    (group,) = asked(store, FakeMeaning(), "sunlight")
    assert group["text"] == LEAF
    assert [(p["year"], p["number"]) for p in group["papers"]] == [(2026, 6), (2024, 1)]
    assert asked(store, FakeMeaning(), " ") == []


def test_only_done_once(store, tmp_path):
    paper(tmp_path, "2024.txt", LEAF, *REST)
    sync(store, tmp_path, load_meaning=FakeMeaning)
    before = FakeMeaning.asked
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert (FakeMeaning.asked, len(store.questions())) == (before, 5)
    (tmp_path / "2024.txt").unlink()
    sync(store, tmp_path, load_meaning=FakeMeaning)
    assert not store.has_questions()
