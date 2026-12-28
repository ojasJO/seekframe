from contextlib import closing

import pytest
from fake import FakeClip
from fastapi.testclient import TestClient
from PIL import Image
from test_meaning import FakeMeaning
from test_ocr import FakeReader
from test_office import NOTEBOOK
from test_papers import APPLE, REST, paper
from test_speech import FakeListener
from test_video import film

from seekframe.server import create_app
from seekframe.store import Store
from seekframe.sync import sync


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "notes.txt").write_text("red paint")
    (folder / "app.js").write_text("alert('blue')")
    Image.new("RGB", (900, 600), (255, 0, 0)).save(folder / "IMG_1.png")
    film(folder / "clip.mp4", ("blue", 4), ("green", 4))
    return folder


@pytest.fixture
def client(tmp_path, folder):
    db = tmp_path / "index.db"
    with closing(Store(db)) as store:
        sync(store, folder, FakeClip)
    return TestClient(create_app(db, FakeClip), base_url="http://localhost")


def find(client, q, **params):
    return client.get("/api/search", params={"q": q, **params}).json()["results"]


def test_page(client):
    assert "seekframe" in client.get("/").text


def test_search(client):
    notes, photo = find(client, "red")
    assert (notes["name"], notes["kind"], notes["text"][0]["line"]) == ("notes.txt", "text", 1)
    assert (photo["name"], photo["kind"]) == ("IMG_1.png", "image")
    assert [f["name"] for f in find(client, "red", only="text")] == ["notes.txt"]
    assert "notes.txt" not in [f["name"] for f in find(client, "red", only="images")]


def test_video_moment_and_thumbnail(client):
    clip = next(f for f in find(client, "green") if f["kind"] == "video")
    second = clip["looks"][0]["second"]
    assert round(second) == 4
    thumb = client.get(f"/thumb/{clip['id']}", params={"t": second})
    assert thumb.headers["content-type"] == "image/jpeg"


def test_video_can_be_skipped_through(client):
    clip = next(f for f in find(client, "green") if f["kind"] == "video")
    part = client.get(f"/file/{clip['id']}", headers={"Range": "bytes=0-9"})
    assert (part.status_code, len(part.content)) == (206, 10)


def test_code_is_shown_not_run(client):
    app = next(f for f in find(client, "app", only="text") if f["name"] == "app.js")
    headers = client.get(f"/file/{app['id']}").headers
    assert headers["content-type"].startswith("text/plain")
    assert headers["x-content-type-options"] == "nosniff"


def test_only_indexed_files(client, folder):
    notes = find(client, "red")[0]
    assert client.get("/file/9999").status_code == 404
    assert client.get("/file/..%2F..%2Fsecret").status_code in (404, 422)
    assert client.get(f"/thumb/{notes['id']}").status_code == 404
    (folder / "notes.txt").unlink()
    assert client.get(f"/file/{notes['id']}").status_code == 404


def test_other_hosts_are_refused(client):
    assert client.get("/", headers={"Host": "evil.example"}).status_code == 400


def test_empty_index(tmp_path):
    client = TestClient(create_app(tmp_path / "new.db", FakeClip), base_url="http://localhost")
    assert client.get("/api/search", params={"q": "x"}).json()["empty_index"]


def test_typo(client):
    answer = client.get("/api/search", params={"q": "piant", "only": "text"}).json()
    assert (answer["results"][0]["name"], answer["fixed"]) == ("notes.txt", "paint")
    assert client.get("/api/search", params={"q": "paint", "only": "text"}).json()["fixed"] is None


def test_question(tmp_path):
    db = tmp_path / "index.db"
    (tmp_path / "bio.txt").write_text("photosynthesis")
    with closing(Store(db)) as store:
        sync(store, tmp_path, load_meaning=FakeMeaning)
    client = TestClient(create_app(db, load_meaning=FakeMeaning), base_url="http://localhost")
    (file,) = find(client, "what does sunlight do")
    assert (file["text"], file["means"][0]["line"]) == ([], 1)
    assert find(client, "what does sunlight do", only="text") == []


def test_asked(tmp_path, folder):
    assert TestClient(create_app(tmp_path / "x.db"), base_url="http://localhost").get(
        "/api/asked", params={"q": "gravity"}
    ).json()["no_papers"]
    paper(folder, "2024.txt", APPLE, *REST)
    db = tmp_path / "index.db"
    with closing(Store(db)) as store:
        sync(store, folder, FakeClip, load_meaning=FakeMeaning)
    client = TestClient(create_app(db, FakeClip, FakeMeaning), base_url="http://localhost")
    (group,) = client.get("/api/asked", params={"q": "gravity"}).json()["results"]
    (found,) = group["papers"]
    assert (group["text"], found["name"], found["number"]) == (APPLE, "2024.txt", 1)
    assert client.get(f"/file/{found['id']}").status_code == 200


def test_photo(tmp_path, folder):
    app = create_app(tmp_path / "x.db", load_reader=lambda: FakeReader("7. " + APPLE))
    client = TestClient(app, base_url="http://localhost")
    picture = (folder / "IMG_1.png").read_bytes()
    assert client.post("/api/photo", content=picture).json() == {"questions": [APPLE]}
    assert client.post("/api/photo", content=b"hello").status_code == 400
    without = TestClient(create_app(tmp_path / "x.db"), base_url="http://localhost")
    assert without.post("/api/photo", content=picture).status_code == 501


def test_office_files_and_recordings(tmp_path, folder):
    (folder / "plan.ipynb").write_bytes(NOTEBOOK)
    (folder / "talk.mp3").write_bytes(b"sound")
    page = "<p>saved page</p><script>fetch('/api/search?q=secret')</script>"
    (folder / "page.html").write_text(page)
    db = tmp_path / "index.db"
    with closing(Store(db)) as store:
        sync(store, folder, FakeClip, load_listener=FakeListener)
    client = TestClient(create_app(db, FakeClip), base_url="http://localhost")

    (notebook,) = find(client, "heapify", only="text")
    assert (notebook["text"][0]["page"], notebook["text"][0]["line"]) == ("cell 2, line", 2)
    assert client.get(f"/file/{notebook['id']}").headers["content-type"].startswith("text/plain")
    talk = next(f for f in find(client, "gradient", only="text") if f["name"] == "talk.mp3")
    assert (talk["kind"], talk["text"][0]["second"]) == ("sound", 83.9)
    # it's shown, but can't run anything
    (saved,) = find(client, "saved page", only="text")
    headers = client.get(f"/file/{saved['id']}").headers
    assert headers["content-type"].startswith("text/html")
    assert headers["content-security-policy"].startswith("sandbox; default-src 'none'")


def test_report(tmp_path, folder):
    paper(folder, "2024.txt", APPLE, *REST)
    paper(folder, "2026.txt", APPLE, *REST)
    db = tmp_path / "index.db"
    with closing(Store(db)) as store:
        sync(store, folder, FakeClip, load_meaning=FakeMeaning)
    client = TestClient(create_app(db, FakeClip, FakeMeaning), base_url="http://localhost")

    data = client.get("/api/report").json()
    assert (data["folder"], [f["name"] for f in data["folders"]]) == (None, ["files"])
    data = client.get("/api/report", params={"q": "files"}).json()
    kind = next(k for k in data["results"] if k["text"] == APPLE)
    example = kind["examples"][0]
    assert (example["year"], example["number"], example["name"]) == (2026, 1, "2026.txt")
    assert client.get(f"/file/{example['id']}").status_code == 200


def test_copies_can_be_opened(tmp_path, folder):
    (folder / "old").mkdir()
    (folder / "old" / "notes.txt").write_text("red paint")
    db = tmp_path / "copies.db"
    with closing(Store(db)) as store:
        sync(store, folder, FakeClip)
    client = TestClient(create_app(db, FakeClip), base_url="http://localhost")
    [file] = find(client, "red", only="text")
    [copy] = file["copies"]
    assert {file["folder"], copy["folder"]} == {str(folder), str(folder / "old")}
    assert client.get(f"/file/{copy['id']}").text == "red paint"
