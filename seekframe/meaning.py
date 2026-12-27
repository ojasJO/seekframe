from importlib.util import find_spec

MODEL = "BAAI/bge-small-en-v1.5"  # english only
# the model was trained with this in front of questions
QUESTION = "Represent this sentence for searching relevant passages: "

# in letters. a page is often about several things, so it's cut into overlapping pieces.
# 400 was worse, 23 of my 50 test questions had the right page first with 800 and 15 with 400
SIZE = 800
STEP = 600
MOST = 20  # pieces per page, for huge json files

# there's always a closest passage. unrelated searches mostly stay under this
LOWEST = 0.66
MARGIN = 0.05  # how far below its best passage a file's other ones can be
PREVIEW = 200


def available():
    return find_spec("transformers") is not None and find_spec("torch") is not None


class Meaning:
    """Turns text into vectors that are close if they're about the same thing."""

    def __init__(self):
        import torch
        import transformers

        transformers.logging.disable_progress_bar()
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        try:
            self._load(transformers, local_files_only=True)
        except OSError:
            self._load(transformers)  # first time, 134 MB
        self.model.to(self.device).eval()
        if self.device == "cuda":
            self.model.half()

    def _load(self, transformers, **options):
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(MODEL, **options)
        self.model = transformers.AutoModel.from_pretrained(MODEL, **options)

    def embed(self, texts):
        import numpy as np

        vectors = np.zeros((len(texts), self.model.config.hidden_size), dtype=np.float32)
        # similar lengths together, short ones get padded to the longest in the batch
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        with self.torch.inference_mode():
            for i in range(0, len(order), 64):
                batch = order[i : i + 64]
                tokens = self.tokenizer(
                    [texts[n] for n in batch],
                    padding=True, truncation=True, max_length=256, return_tensors="pt",
                ).to(self.device)
                out = self.model(**tokens).last_hidden_state[:, 0].float()
                vectors[batch] = (out / out.norm(dim=-1, keepdim=True)).cpu().numpy()
        return vectors

    def embed_question(self, text):
        return self.embed([QUESTION + text])[0]


def cut(text):
    """Where each piece starts."""
    return list(range(0, max(1, len(text) - SIZE + STEP), STEP))[:MOST]


def add_meaning(store, load_model=None, progress=None):
    """For everything that has text but no vectors for it yet."""
    if load_model is None:
        if not available():
            return
        load_model = Meaning
    model = None
    for n, (path, chunks) in enumerate(store.without_meaning(), start=1):
        if progress:
            progress(n, path)
        model = model or load_model()
        pieces = [(chunk_id, at, text[at : at + SIZE]) for chunk_id, text in chunks for at in cut(text)]
        vectors = model.embed([" ".join(piece.split()) for _, _, piece in pieces])
        # half precision takes half the space and finds the same things
        store.save_meaning(
            (chunk_id, at, vector.astype("float16").tobytes())
            for (chunk_id, at, _), vector in zip(pieces, vectors, strict=True)
        )


def search_meaning(store, model, query, limit=10, per_file=2):
    """Files with a passage about the same thing, closest first."""
    import numpy as np

    rows = store.meaning()
    if not rows or not query.strip():
        return []
    question = model.embed_question(query)
    matrix = np.frombuffer(b"".join(r[2] for r in rows), dtype=np.float16)
    scores = matrix.reshape(len(rows), -1).astype(np.float32) @ question

    files = {}
    for i in np.argsort(-scores):
        score = float(scores[i])
        if score < LOWEST:
            break
        chunk_id, at, _ = rows[i]
        file_id = chunk_id >> 32
        if file_id not in files and len(files) == limit:
            continue
        hits = files.setdefault(file_id, [])
        if hits and score < hits[0]["score"] - MARGIN:
            continue
        if len(hits) < per_file and all(chunk_id != h["id"] for h in hits):
            hits.append({"id": chunk_id, "at": at, "score": score})
    return [{"path": store.path_of(file_id), "hits": hits} for file_id, hits in files.items()]


def add_previews(store, model, query, files):
    """Finds the part of each passage that fits best, 800 letters is too much to show."""
    parts = []
    for file in files:
        for hit in file["hits"]:
            row = store.chunk(hit["id"])
            hit.update(page=row["page"], line=row["line"], second=row["second"])
            for at in range(hit["at"], min(hit["at"] + SIZE, len(row["text"])), PREVIEW):
                part = row["text"][at : at + PREVIEW]
                if part.strip():
                    parts.append((hit, at, part, row))
    if not parts:
        return
    scores = model.embed([" ".join(p.split()) for _, _, p, _ in parts]) @ model.embed_question(query)
    best = {}
    for score, (hit, at, part, row) in zip(scores, parts, strict=True):
        if score > best.get(hit["id"], -1):
            best[hit["id"]] = score
            text = row["text"]
            part = whole_words(text, at, part)
            start = text.index(part, at)
            more = start + len(part) < len(text)
            hit["preview"] = ("..." if start else "") + part + ("..." if more else "")
            if hit["line"]:
                hit["line"] = row["line"] + text[:start].count("\n")


def whole_words(text, start, part):
    end = start + len(part)
    if start and not text[start - 1].isspace():
        part = part.split(None, 1)[-1]
    if end < len(text) and not text[end].isspace():
        part = part.rsplit(None, 1)[0]
    return part.strip()
