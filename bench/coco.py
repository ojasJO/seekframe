"""Searches 5,000 photos by their captions and counts how often the right one comes up.

Needs val2017.zip and annotations_trainval2017.zip from https://cocodataset.org,
both unpacked into one folder:

    python bench/coco.py path/to/coco
"""

import json
import random
import statistics
import sys
import time
from pathlib import Path

import numpy as np

from seekframe import ocr
from seekframe.images import MARGIN, Clip
from seekframe.search import LOWEST, search
from seekframe.store import Store
from seekframe.sync import sync

# only testing the picture part, and reading 5,000 photos for text takes a while
ocr.available = lambda: False

root = Path(sys.argv[1]).resolve()
db = root / "bench.db"
db.unlink(missing_ok=True)
store = Store(db)
clip = Clip()

start = time.perf_counter()
count = sync(store, root / "val2017", lambda: clip)
took = time.perf_counter() - start
print(f"indexed {count['added']} photos in {took:.0f}s ({count['added'] / took:.0f} per second)")

rows = store.vectors()
position = {Path(r["path"]).name: i for i, r in enumerate(rows)}
photos = np.stack([np.frombuffer(r["vector"], dtype=np.float32) for r in rows])

info = json.loads((root / "annotations/captions_val2017.json").read_text(encoding="utf-8"))
names = {i["id"]: i["file_name"] for i in info["images"]}
captions = [(a["caption"].strip(), position[names[a["image_id"]]]) for a in info["annotations"]]

# all the captions at once, one at a time takes ages
ranks = []
shown = []
for i in range(0, len(captions), 256):
    texts, right = zip(*captions[i : i + 256], strict=True)
    with clip.torch.inference_mode():
        tokens = clip.tokenizer(list(texts)).to(clip.device)
        queries = clip._to_numpy(clip.model.encode_text(tokens))
    scores = queries @ photos.T
    score = scores[np.arange(len(right)), right]
    ranks.extend((scores > score[:, None]).sum(axis=1) + 1)
    # search leaves out weak matches, even when they're right
    shown.extend(score >= np.maximum(LOWEST, scores.max(axis=1) - MARGIN))
ranks = np.array(ranks)
shown = np.array(shown)

print(f"{len(captions)} captions, right photo in the")
for n in (1, 5, 10):
    print(f"  top {n}: {(ranks <= n).mean():.1%}, {((ranks <= n) & shown).mean():.1%} after the cutoff")

# the same thing through the real search, for the timing and to check the numbers above
times = []
agree = 0
sample = random.Random(0).sample(range(len(captions)), 300)
for i in sample:
    text, right = captions[i]
    start = time.perf_counter()
    found, _ = search(store, text, clip, 10)
    times.append((time.perf_counter() - start) * 1000)
    hit = any(f["path"] == rows[right]["path"] for f in found)
    agree += hit == (ranks[i] <= 10 and shown[i])
print(f"search: {statistics.median(times):.0f} ms median, {np.percentile(times, 95):.0f} ms p95")
print(f"real search agrees on {agree} of {len(sample)}")
store.close()
