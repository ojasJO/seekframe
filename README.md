# seekframe

**Search inside your files, not just their names.**

Point it at a folder, then search. Results give you the file and roughly where to look
(the start of the matching 20 line block), so you
don't have to open the whole thing and look again.

Right now it handles text files. The plan is one search box over documents, PDFs,
images and videos, where a video result takes you to the right second.

## Run it

Needs Python 3.11+.

```
pip install -e .
seekframe sync path/to/folder
seekframe search "gradient descent"
```

Run `sync` again whenever the folder changes. It only re-reads files that changed,
and drops the ones you deleted.

## Where it's at

- [x] text, markdown and code files
- [x] incremental sync (new, edited, deleted)
- [x] keyword search
- [ ] exact line numbers, not just the block
- [ ] PDFs, with page numbers
- [ ] typo tolerant search
- [ ] images, searched by what's in them
- [ ] videos, with timestamps
- [ ] one ranking across all of the above
- [ ] API and a web page
- [ ] accuracy and speed numbers

## Layout

```
seekframe/store.py   sqlite tables and search
seekframe/sync.py    works out what changed in a folder
seekframe/cli.py     the commands
```

The index is a single SQLite file at `~/.seekframe/index.db`. Use `--db` to put it
somewhere else.

## Tests

```
pip install -e ".[dev]"
pytest
```
