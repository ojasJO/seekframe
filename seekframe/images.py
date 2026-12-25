import io
from importlib.util import find_spec

from .extract import Unreadable

IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
BATCH = 32
APART = 5  # seconds between two results from the same video
MARGIN = 0.05  # how far below its best match a video's other results can be
MODEL = ("laion/CLIP-ViT-B-32-laion2B-s34B-b79K", "open_clip_model.safetensors")


def available():
    return find_spec("open_clip") is not None


def open_image(data, size):
    """Big jpegs are opened smaller, but not smaller than size, because that's a lot faster."""
    from PIL import Image, ImageOps

    try:
        with Image.open(io.BytesIO(data)) as image:
            image.draft("RGB", (size, size))
            # phones store photos sideways and add a "rotate me" tag
            return ImageOps.exif_transpose(image).convert("RGB")
    except Exception as e:
        raise Unreadable(e) from e


class Clip:
    """Turns images and text into vectors that can be compared with each other."""

    def __init__(self):
        # slow to import, so only when it's really needed
        import open_clip
        import torch

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model, self.preprocess = open_clip.create_model_from_pretrained(
            "ViT-B-32", pretrained=self._weights(), device=self.device
        )
        self.model.eval()
        self.tokenizer = open_clip.get_tokenizer("ViT-B-32")

    def _weights(self):
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import LocalEntryNotFoundError

        # it checks for updates online every time otherwise, which made searches slow
        try:
            return hf_hub_download(*MODEL, local_files_only=True)
        except LocalEntryNotFoundError:
            return hf_hub_download(*MODEL)

    def prepare(self, data):
        # clip only sees 224x224, so there's no point in more than this
        return self.preprocess(open_image(data, 448))

    def prepare_frame(self, frame):
        from PIL import Image

        return self.preprocess(Image.fromarray(frame))

    def embed_images(self, prepared):
        with self.torch.inference_mode():
            batch = self.torch.stack(prepared).to(self.device)
            return self._to_numpy(self.model.encode_image(batch))

    def embed_text(self, text):
        with self.torch.inference_mode():
            tokens = self.tokenizer([text]).to(self.device)
            return self._to_numpy(self.model.encode_text(tokens))[0]

    def _to_numpy(self, vectors):
        # length 1, so a dot product is the cosine similarity
        vectors = vectors / vectors.norm(dim=-1, keepdim=True)
        return vectors.float().cpu().numpy()


def search_images(store, clip, query, limit=10, per_file=3):
    """Closest files first. There is always a closest one, even if it's bad.

    Each has a list of (score, second), best first. The second is None for images.
    """
    import numpy as np

    rows = store.vectors()
    if not rows or not query.strip():
        return []
    matrix = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32)
    scores = matrix.reshape(len(rows), -1) @ clip.embed_text(query)

    files = {}
    for i in np.argsort(-scores):
        path, second = rows[i]["path"], rows[i]["second"]
        if path not in files and len(files) == limit:
            continue
        hits = files.setdefault(path, [])
        if hits and scores[i] < hits[0][0] - MARGIN:
            continue
        # neighbouring frames look alike, showing 1:01, 1:02 and 1:03 helps nobody
        if len(hits) < per_file and all(abs(second - s) >= APART for _, s in hits):
            hits.append((float(scores[i]), second))
    return [{"path": path, "hits": hits} for path, hits in files.items()]
