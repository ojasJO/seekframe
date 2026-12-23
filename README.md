# seekframe

[![tests](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml/badge.svg)](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml)

**Search inside your files, not just their names.**

Point it at a folder, then search. Results are grouped by file, best match first, and tell
you roughly where to look: the page for a PDF, or the start of the matching 20 line
block for a text file.

It handles text files, PDFs, images and videos. A video result takes you to the right
second. One search covers all of it.

![Searching for neural network finds pages in a PDF and moments in a video](docs/screenshot.jpg)

## Run it

Needs Python 3.11+.

```
pip install -e .
seekframe sync path/to/folder
seekframe search "gradient descent"
```

If Windows says it can't find `seekframe`, use `py -m seekframe.cli` instead.

There's also a page with thumbnails, where videos play from the matching second:

```
pip install -e ".[web]"
seekframe serve
```

It only runs on your computer. Other programs can use `/api/search?q=...`, the details are
at `/docs`.

Run `sync` again whenever the folder changes. It only re-reads files that changed,
and drops the ones you deleted.

## Searching images and videos

You describe what you're looking for, the filename doesn't matter. This uses
[CLIP](https://github.com/mlfoundations/open_clip), so it's a separate, much bigger
install. For an NVIDIA GPU get PyTorch first, otherwise skip the first line:

```
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130
pip install -e ".[images]"
seekframe sync path/to/photos/and/videos
seekframe search "a dog on a beach"
```

The first sync downloads the model (about 600 MB). The number next to a picture is how
close the match is. Weak ones are left out, use `--images` to see the closest ones anyway.
`--text` skips pictures and starts faster.

Videos get one frame per second, minus the ones that barely differ from the last. So
something that's only on screen for a moment can be missed. Sound isn't used yet.

## How the ranking works

Text is ranked by SQLite's BM25, pictures and videos by CLIP. Those scores can't be
compared, so the two lists are merged by position instead (reciprocal rank fusion). A file
in both lists, like a photo of a cat called `cat.jpg`, gets points from both.

## How well it works

Measured on the 5,000 photos in COCO val2017, searching for each of their 25,014 captions
and checking where the right photo comes up:

| top 1 | top 5 | top 10 |
|---|---|---|
| 38.8% | 63.9% | 71.9% |

A search takes 24 ms (median, 30 ms p95) and indexing does about 44 photos per second, on
a laptop with an RTX 5050. The time doesn't include loading the model.

This is only for photos, PDFs and videos aren't measured yet. A lot of COCO photos look
alike, so some of the misses still fit the caption. The model is used as it comes, it
isn't trained on anything here. To run it yourself, see `bench/coco.py`.

## Where it's at

- [x] text, markdown and code files
- [x] incremental sync (new, edited, deleted)
- [x] keyword search, grouped by file
- [ ] exact line numbers, not just the block
- [x] PDFs, with page numbers
- [ ] scanned PDFs (these have no text in them, so they need OCR)
- [ ] typo tolerant search
- [x] images, searched by what's in them
- [x] videos, with timestamps
- [ ] what's said in videos
- [x] one ranking across all of the above
- [x] API and a web page
- [x] accuracy and speed numbers for photos
- [ ] the same for PDFs and videos

## Layout

```
seekframe/store.py    sqlite tables and search
seekframe/extract.py  gets the text out of a file
seekframe/images.py   turns images into vectors and compares them
seekframe/video.py    picks frames out of videos
seekframe/search.py   merges text and picture results
seekframe/sync.py     works out what changed in a folder
seekframe/server.py   the api behind the web page
seekframe/web/        the page itself
seekframe/cli.py      the commands
bench/coco.py         measures photo search
```

The index is a single SQLite file at `~/.seekframe/index.db`. Use `--db` to put it
somewhere else.

## Tests

```
pip install -e ".[dev]"
pytest
```

## License

MIT
