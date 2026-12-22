# seekframe

[![tests](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml/badge.svg)](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml)

**Search inside your files, not just their names.**

Point it at a folder, then search. Results are grouped by file, best match first, and tell
you roughly where to look: the page for a PDF, or the start of the matching 20 line
block for a text file.

It handles text files, PDFs, images and videos. A video result takes you to the right
second. Next up is one ranking over all of them, right now pictures and videos have
their own search.

## Run it

Needs Python 3.11+.

```
pip install -e .
seekframe sync path/to/folder
seekframe search "gradient descent"
```

If Windows says it can't find `seekframe`, use `py -m seekframe.cli` instead.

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
seekframe search --images "a dog on a beach"
```

The first sync downloads the model (about 600 MB). The number next to each result is how
close the match is. There's always a closest one, so a low number means it probably
isn't there.

Videos get one frame per second, minus the ones that barely differ from the last. So
something that's only on screen for a moment can be missed. Sound isn't used yet.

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
- [ ] one ranking across all of the above
- [ ] API and a web page
- [ ] accuracy and speed numbers

## Layout

```
seekframe/store.py    sqlite tables and search
seekframe/extract.py  gets the text out of a file
seekframe/images.py   turns images into vectors and compares them
seekframe/video.py    picks frames out of videos
seekframe/sync.py     works out what changed in a folder
seekframe/cli.py      the commands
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
