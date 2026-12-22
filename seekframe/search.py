from .images import MARGIN, search_images

# measured on a small set of photos: things that were there scored 0.22 and up,
# things that weren't stayed under 0.20
LOWEST = 0.22

# the usual constant for reciprocal rank fusion, stops first place from counting for too much
K = 60


def search(store, query, clip=None, limit=10):
    """One ranked list over everything. Without clip it's just the text part."""
    # look further than limit, a file that's 12th in both lists can still end up on top
    depth = max(limit, 50)
    text = store.search(query, depth)
    looks = visual(store, query, clip, depth) if clip else []
    return fuse(text, looks)[:limit]


def visual(store, query, clip, depth):
    files = search_images(store, clip, query, depth)
    if not files:
        return []
    cutoff = max(LOWEST, files[0]["hits"][0][0] - MARGIN)
    return [f for f in files if f["hits"][0][0] >= cutoff]


def fuse(text, looks):
    """Merges by position, because bm25 and clip scores aren't on the same scale."""
    files = {}
    for kind, results in (("text", text), ("looks", looks)):
        for rank, result in enumerate(results, start=1):
            file = files.setdefault(result["path"], {"path": result["path"], "score": 0})
            file["score"] += 1 / (K + rank)
            file[kind] = result
    # sort is stable, so on a tie the exact words win over the picture
    return sorted(files.values(), key=lambda f: -f["score"])
