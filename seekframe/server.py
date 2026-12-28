import io
import threading
from contextlib import closing
from pathlib import Path
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse

from . import images, meaning, ocr, papers, report, speech, video
from .extract import TEXT, WEB, Unreadable
from .search import only_pictures, search
from .store import Store

PAGE = Path(__file__).parent / "web" / "index.html"
THUMB = (640, 640)


def kind_of(path):
    suffix = Path(path).suffix.lower()
    if suffix in images.IMAGES:
        return "image"
    if suffix in video.VIDEOS:
        return "video"
    if suffix in speech.SOUNDS:
        return "sound"
    return "pdf" if suffix == ".pdf" else "text"


def create_app(db, load_clip=None, load_meaning=None, load_reader=None, warm_up=False):
    # fastapi can send monitoring data somewhere if an env var says so, not with private files
    app = FastAPI(title="seekframe", telemetry={"auto_configure": False})
    # stops other websites from reaching this through a fake domain name
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    if load_clip is None and images.available():
        load_clip = images.Clip
    if load_meaning is None and meaning.available():
        load_meaning = meaning.Meaning
    if load_reader is None and ocr.available():
        load_reader = ocr.Reader
    lock = threading.Lock()
    loaded = {}

    def get(load):
        # one at a time, or two quick searches would both load the model
        with lock:
            if load not in loaded:
                loaded[load] = load()
            return loaded[load]

    def needed(store):
        return (
            load_clip if load_clip and store.has_vectors() else None,
            load_meaning if load_meaning and store.has_meaning() else None,
        )

    if warm_up:
        with closing(Store(db)) as store:
            models = [load for load in needed(store) if load]
        # so the first search doesn't have to wait for them
        threading.Thread(target=lambda: [get(load) for load in models], daemon=True).start()

    def find(file_id):
        # only files that were synced can be opened, never a path from the url
        with closing(Store(db)) as store:
            path = store.path_of(file_id)
        if path is None or not Path(path).is_file():
            raise HTTPException(404, "not in the index, or deleted since the last sync")
        return Path(path)

    @app.get("/", include_in_schema=False)
    def page():
        return FileResponse(PAGE)

    @app.get("/api/search")
    def api_search(
        q: str,
        only: Literal["all", "text", "images"] = "all",
        n: int = Query(20, ge=1, le=100),
    ):
        start = perf_counter()
        with closing(Store(db)) as store:
            clip = model = fixed = None
            if only != "text" and q.strip():
                need_clip, need_meaning = needed(store)
                clip = need_clip and get(need_clip)
                if only == "all":
                    model = need_meaning and get(need_meaning)
            if only == "images":
                files = only_pictures(store, clip, q, n) if clip else []
            else:
                files, fixed = search(store, q, clip, n, model)
            results = [describe(store, f) for f in files]
            empty = store.is_empty()
        return {
            "results": results,
            "fixed": fixed,
            "empty_index": empty,
            "ms": round(1000 * (perf_counter() - start)),
        }

    @app.get("/api/asked")
    def api_asked(q: str, n: int = Query(20, ge=1, le=100)):
        start = perf_counter()
        with closing(Store(db)) as store:
            model = get(load_meaning) if load_meaning and store.has_meaning() else None
            groups = papers.asked(store, model, q, n) if model else []
            files = papers.covered(store, model, q) if model and q.strip() else []
            files = [describe(store, {"path": f["path"], "means": f}) for f in files]
            no_papers = not (model and store.has_questions())
            for group in groups:
                for paper in group["papers"]:
                    link(store, paper)
        return {
            "results": groups,
            "covered": files,
            "no_papers": no_papers,
            "ms": round(1000 * (perf_counter() - start)),
        }

    @app.get("/api/report")
    def api_report(q: str = ""):
        """What came up in more than one year. Give it the name or path of a folder of papers."""
        start = perf_counter()
        with closing(Store(db)) as store:
            options = report.folders(store) if load_meaning else []
            folder = report.pick(options, q)
            kinds = report.repeats(store, get(load_meaning), folder) if folder else []
            for kind in kinds:
                for place in [*kind["examples"], kind["file"]]:
                    if place:
                        link(store, place)
        return {
            "folder": folder and str(folder),
            "folders": [{"name": f.name, "path": str(f)} for f in options],
            "results": kinds,
            "ms": round(1000 * (perf_counter() - start)),
        }

    @app.post("/api/photo")
    async def api_photo(request: Request):
        """Send the bytes of a picture, get back the questions in it."""
        if not load_reader:
            raise HTTPException(501, "reading photos needs the images install, see the README")
        data = await request.body()
        try:
            found = await run_in_threadpool(lambda: papers.read_photo(get(load_reader), data))
        except Unreadable as e:
            raise HTTPException(400, "couldn't open that picture, try a jpg or png") from e
        return {"questions": found}

    @app.get("/file/{file_id}")
    def file(file_id: int):
        path = find(file_id)
        # code and notes should show up as text, not run or download
        suffix = path.suffix.lower()
        media = "text/plain; charset=utf-8" if suffix in TEXT | {".ipynb"} else None
        headers = {"X-Content-Type-Options": "nosniff"}
        if suffix in WEB:
            # a saved page could search your files and send them somewhere, so no scripts, and
            # nothing from the internet
            headers["Content-Security-Policy"] = (
                "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"
            )
        return FileResponse(
            path,
            media_type=media,
            filename=path.name,
            content_disposition_type="inline",
            headers=headers,
        )

    @app.get("/thumb/{file_id}")
    def thumb(file_id: int, t: float = Query(0, ge=0)):
        from PIL import Image, ImageOps

        path = find(file_id)
        try:
            if kind_of(path) == "video":
                image = Image.fromarray(video.frame_at(path, t))
            elif kind_of(path) == "image":
                image = Image.open(path)
                image.draft("RGB", THUMB)
                image = ImageOps.exif_transpose(image).convert("RGB")
            else:
                raise HTTPException(404, "no picture for this kind of file")
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(404, "couldn't read it") from e
        image.thumbnail(THUMB)
        out = io.BytesIO()
        image.save(out, "JPEG", quality=80)
        return Response(out.getvalue(), media_type="image/jpeg")

    return app


def link(store, place):
    path = place.pop("path")
    place.update(id=store.id_of(path), name=Path(path).name, kind=kind_of(path))


def describe(store, file):
    path = Path(file["path"])
    text = file.get("text", {"hits": [], "total": 0})
    place = ("page", "line", "second", "preview")
    return {
        "id": store.id_of(file["path"]),
        "name": path.name,
        "folder": str(path.parent),
        "kind": kind_of(path),
        "text": [{k: h[k] for k in place} for h in text["hits"]],
        "means": [{k: h[k] for k in place} for h in file.get("means", {"hits": []})["hits"]],
        "copies": [
            {"id": store.id_of(p), "name": Path(p).name, "folder": str(Path(p).parent)}
            for p in file.get("copies", [])
        ],
        "more": text["total"] - len(text["hits"]),
        "looks": [
            {"score": round(score, 3), "second": second}
            for score, second in file.get("looks", {"hits": []})["hits"]
        ],
    }
