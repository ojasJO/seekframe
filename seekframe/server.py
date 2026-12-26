import io
import threading
from contextlib import closing
from pathlib import Path
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse

from . import images, video
from .extract import TEXT
from .search import search
from .store import Store

PAGE = Path(__file__).parent / "web" / "index.html"
THUMB = (640, 640)


def kind_of(path):
    suffix = Path(path).suffix.lower()
    if suffix in images.IMAGES:
        return "image"
    if suffix in video.VIDEOS:
        return "video"
    return "pdf" if suffix == ".pdf" else "text"


def create_app(db, load_clip=None, warm_up=False):
    # fastapi can send monitoring data somewhere if an env var says so, not with private files
    app = FastAPI(title="seekframe", telemetry={"auto_configure": False})
    # stops other websites from reaching this through a fake domain name
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    if load_clip is None and images.available():
        load_clip = images.Clip
    lock = threading.Lock()
    loaded = []

    def get_clip():
        # one at a time, or two quick searches would both load the model
        with lock:
            if not loaded:
                loaded.append(load_clip())
            return loaded[0]

    if warm_up and load_clip:
        with closing(Store(db)) as store:
            needed = store.has_vectors()
        if needed:
            # so the first search doesn't have to wait for it
            threading.Thread(target=get_clip, daemon=True).start()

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
            clip = fixed = None
            if only != "text" and load_clip and q.strip() and store.has_vectors():
                clip = get_clip()
            if only == "images":
                found = images.search_images(store, clip, q, n) if clip else []
                files = [{"path": f["path"], "looks": f} for f in found]
            else:
                files, fixed = search(store, q, clip, n)
            results = [describe(store, f) for f in files]
            empty = store.is_empty()
        return {
            "results": results,
            "fixed": fixed,
            "empty_index": empty,
            "ms": round(1000 * (perf_counter() - start)),
        }

    @app.get("/file/{file_id}")
    def file(file_id: int):
        path = find(file_id)
        # code and notes should show up as text, not run or download
        media = "text/plain; charset=utf-8" if path.suffix.lower() in TEXT else None
        return FileResponse(
            path,
            media_type=media,
            filename=path.name,
            content_disposition_type="inline",
            headers={"X-Content-Type-Options": "nosniff"},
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


def describe(store, file):
    path = Path(file["path"])
    text = file.get("text", {"hits": [], "total": 0})
    return {
        "id": store.id_of(file["path"]),
        "name": path.name,
        "folder": str(path.parent),
        "kind": kind_of(path),
        "text": [{k: h[k] for k in ("page", "line", "second", "preview")} for h in text["hits"]],
        "more": text["total"] - len(text["hits"]),
        "looks": [
            {"score": round(score, 3), "second": second}
            for score, second in file.get("looks", {"hits": []})["hits"]
        ],
    }
