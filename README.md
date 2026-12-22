# seekframe

[![tests](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml/badge.svg)](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml)

**Search inside your files, not just their names.**

Point it at a folder, then search. Results are grouped by file, best match first, and tell
you roughly where to look: the page for a PDF, or the start of the matching 20 line
block for a text file.

Right now it handles text files and PDFs. The plan is one search box over documents,
images and videos, where a video result takes you to the right second.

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

## Where it's at

- [x] text, markdown and code files
- [x] incremental sync (new, edited, deleted)
- [x] keyword search, grouped by file
- [ ] exact line numbers, not just the block
- [x] PDFs, with page numbers
- [ ] scanned PDFs (these have no text in them, so they need OCR)
- [ ] typo tolerant search
- [ ] images, searched by what's in them
- [ ] videos, with timestamps
- [ ] one ranking across all of the above
- [ ] API and a web page
- [ ] accuracy and speed numbers

## Layout

```
seekframe/store.py    sqlite tables and search
seekframe/extract.py  gets the text out of a file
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
