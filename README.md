# seekframe

[![tests](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml/badge.svg)](https://github.com/ojasJO/seekframe/actions/workflows/tests.yml)

**Search inside your files, not just their names.**

Point it at a folder, then search. Results are grouped by file, best match first, and tell
you where to look: the page for a PDF, or the line for a text file.

It handles text files, PDFs (scanned ones too), Word, PowerPoint, Excel, notebooks, web pages,
images, videos and recordings. A video result takes you to the right second. One search covers
all of it.

![Searching for "memroy simulaton" fixes the spelling and finds moments in a video, lines in a text file and a page in a PDF](docs/screenshot.jpg)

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

## Word, PowerPoint, Excel and notebooks

These work with the normal install. Results say where to look:

| | |
|---|---|
| .docx | `under "Results", paragraph 3` |
| .pptx | `slide 4`, or `slide 4 notes` for the speaker notes |
| .xlsx | `sheet Marks, row 12` |
| .ipynb | `cell 7, line 2`, counting from the top |
| .html | `line 40` of the file, without scripts and styles |

Word files don't store page numbers, Word works them out when it opens the file. So it's the
heading instead, and which paragraph below it, where the heading is the first. Empty ones don't
count. Numbers that Word adds to lists by itself aren't in the text.

Text inside pictures in these files isn't read, and neither is the output of notebook cells. Files
with a password are skipped, and so are the old .doc, .ppt and .xls. The browser downloads Office
files when you click them. It shows web pages without scripts or anything from the internet.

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
something that's only on screen for a moment can be missed.

## Text in scans and screenshots

The same install also reads the text inside pictures and scanned PDF pages, with
[RapidOCR](https://github.com/RapidAI/RapidOCR). It runs on your computer and downloads its
own model (about 30 MB) the first time. If you synced before installing it, just sync again,
only the files that need it are read.

This is the slow part of a sync, about half a second per scanned page on an RTX 5050 and a
few seconds without a GPU. A PDF page that already has text isn't read, so words inside its
pictures are missed.

## What's said in videos and recordings

```
pip install -e ".[speech]"
seekframe sync path/to/videos
seekframe search "gradient descent"
```

Results show when it was said, and the page plays the video from there. It can start up to
10 seconds early, because short sentences are grouped together.

This uses [faster-whisper](https://github.com/SYSTRAN/faster-whisper) with the small model
(about 480 MB, downloaded the first time). It runs on your computer, on the CPU, and takes
roughly a tenth of the video's length. If you synced videos before installing it, just sync
again. If a video has more than one audio track, only the first is used.

Recordings (.wav, .mp3, .m4a, .flac, .ogg) work the same way and don't need the images install.
Ones under 10 seconds are only found by their name, they're mostly sound effects.

## Asking questions

```
pip install -e ".[meaning]"
seekframe sync path/to/notes
seekframe search "how plants make their own food from sunlight"
```

This finds text that's about the same thing, even if it never uses your words. Those results
say "about this". It uses [bge-small](https://huggingface.co/BAAI/bge-small-en-v1.5)
(134 MB, downloaded the first time) on your computer, and only understands English.

The next sync adds it to what's already indexed without reading the files again. That took
2 minutes for 1,100 files on an RTX 5050. The "Words" option and `--text` leave it out.

## Past exam papers

```
seekframe asked "Explain the role of opposition parties in democracy"
```

Shows the years that question was asked, with the paper, page and question number, and then
the ones like it: the same thing worded differently, or the same sum with other numbers. A
topic works too. On the page it's the "Past papers" option, and "Find similar questions"
goes on from there.

`sync` does the splitting, for files that say "Maximum Marks" or "Time allowed" near the start
and have numbered questions. The year comes from the file name. It uses the install from
"Asking questions", so English only. In a paper with two languages the other one is skipped.

Below the questions it lists your other files on the same thing, like notes, books and videos,
with the page or the second to go to.

### With a photo

```
seekframe asked --photo question.jpg
```

On the page, click "Use a photo", or paste or drop one. If there are several questions in it
you can pick which one you meant. Sideways and upside down is fine. Handwriting isn't tested.
This needs the images install too, and the photo stays on your computer.

### What keeps coming back

```
seekframe report                  # which folders have papers
seekframe report science
seekframe report science --missing
```

Puts questions of the same kind together and lists the ones that came up in more than one year,
with an example from each and where it is. The ones from the most years come first. Sets of the
same exam share questions, so they count once. On the page it's "What repeats".

It also says where your other files are about it, or that nothing close was found. `--missing`
only shows those. It can miss something you do have, so take it as a list of what to check.

This only says what was asked before, not what will be asked. Keep each subject in its own folder.
Questions like "answer any four of these", with a few unrelated ones in them, are left out. In
English papers that's a lot of them.

## Typos

If nothing matches, words that aren't in any of your files are swapped for the closest ones
that are, so `nueral netwrok` finds "neural network". It tells you when it does that. Words
of 4 to 7 letters can have one mistake and longer ones two, but the first letter has to be
right. If a file has the same typo you made, you get that file.

## Copies

Files that are nearly the same, like a Word file and its PDF or an old backup, take up one result.
The others are listed below it. Nearly the same means that 90% of the wording is, counted in
groups of three words. Photos, videos and recordings have to be the exact same file, and so do
books over a million letters.

So two letters where only the name differs count as copies too. The best match is the one on top.

## How the ranking works

Text is ranked by SQLite's BM25, pictures and videos by CLIP. Those scores can't be
compared, so the two lists are merged by position instead (reciprocal rank fusion). A file
in both lists, like a photo of a cat called `cat.jpg`, gets points from both. Pictures that
only vaguely match are moved down a few places, so they don't end up above the exact words.

Text that's only about the same thing starts two places down, and doesn't add to a file that
already has the words. When it did, books that mention a dog came up above photos of dogs.

## How well it works

Measured on the 5,000 photos in COCO val2017, searching for each of their 25,014 captions
and checking where the right photo comes up:

| top 1 | top 5 | top 10 |
|---|---|---|
| 38.8% | 63.9% | 71.9% |

A search takes 24 ms (median, 30 ms p95) and indexing does about 44 photos per second, on
a laptop with an RTX 5050. The time doesn't include loading the model.

Those photos weren't read for text, that makes indexing slower.

This is only for photos, videos aren't measured yet. A lot of COCO photos look
alike, so some of the misses still fit the caption. The model is used as it comes, it
isn't trained on anything here. To run it yourself, see `bench/coco.py`.

For reading text, I turned 38 PDF pages that already have text into pictures and read them
back. It found 99.2% of the 7,205 words, at 0.44s per page. Those are clean pages, so expect
less from a bad scan or handwriting. `bench/ocr.py` does the same with your own PDFs.

For Office files, I compared 23 of mine with the text that Word, PowerPoint and Excel give for
them. All 37,085 words from Word were there. From PowerPoint 36 of 13,040 were missing, nearly all
of them slide numbers, and from Excel 22 of 10,097, which were formulas saved without their result.

For questions, I wrote 50 in everyday words about things in my own files (school papers, CAT
books, course PDFs, videos) and checked if the result has the proper term for it, like
"photosynthesis":

| | first | top 3 | top 10 |
|---|---|---|---|
| exact words only | 3 | 3 | 3 |
| with meaning | 19 | 30 | 40 |

It's a small test, and I picked the settings using the same questions, so expect a bit less.

For exam papers, I used 229 CBSE class 10 papers that say how many questions they have. It
found 7,131 of the 7,285 (98%). That leaves out 12 papers whose PDFs have hardly any spaces
between words. Three of those weren't split at all and three lost most questions. Then I took 50 questions with a match in another year and read
both: 42 were the same kind of question. The wrong ones mostly had the same format, like
"match the columns", about something else.

For the report, 71 random kinds from the same papers were read, with their example from each year.
68 were fair: all 20 from science, all 20 from social science, 17 of 20 from maths and all 11 from
English and IT. That's one opinion from one read. Phrases that lots of questions share, like "choose the
correct option", are taken out before comparing. Without that, social science had big groups that
only had the same format.

For what's in other files, I have maths books but nothing for science or social science. It found
something for 134 of 144 kinds in maths, and wrongly for 3 of 208 in the other two. At least two
of the 10 it missed in maths are in the books. A report takes 3 to 8 seconds on an RTX 5050.

For photos I don't have enough real ones, so I made 120 from questions in those papers: tilted,
blurred, badly lit, often with parts of the questions around it, and a quarter of them sideways
or upside down. The right question came up first for 106 and in the top 3 for 112. Reading one
takes about half a second. Those are clean prints and I fixed the turned ones using the same
pictures, so expect less from real photos.

For copies, I compared every pair of my 1,248 files. Grouping puts them in 1,114 results. The groups
outside my resume folder were read through, and they were all copies. Sets of the same exam are up
to 87% alike and stay apart. It adds 0.1 to 0.2 seconds to a search that brings up many long files.

## Where it's at

- [x] text, markdown and code files
- [x] incremental sync (new, edited, deleted)
- [x] keyword search, grouped by file
- [x] exact line numbers
- [x] PDFs, with page numbers
- [x] text in scanned PDFs and pictures
- [ ] text in pictures on a page that also has normal text
- [x] Word, PowerPoint, Excel, notebooks and web pages
- [ ] text in pictures inside those
- [x] copies of a file in one result
- [x] typo tolerant search
- [x] questions, by meaning instead of exact words
- [x] past exam papers, matched question by question
- [x] a photo of a question instead of typing it
- [x] what keeps coming back in past papers, and what your other files don't have
- [x] images, searched by what's in them
- [x] videos, with timestamps
- [x] what's said in videos and recordings
- [x] one ranking across all of the above
- [x] API and a web page
- [x] accuracy and speed numbers for photos and OCR
- [ ] the same for videos

## Layout

```
seekframe/store.py    sqlite tables and search
seekframe/extract.py  gets the text out of a file
seekframe/office.py   the same for word, powerpoint and excel
seekframe/ocr.py      reads the text in pictures
seekframe/images.py   turns images into vectors and compares them
seekframe/video.py    picks frames out of videos
seekframe/speech.py   writes down what's said in videos and recordings
seekframe/search.py   merges text and picture results
seekframe/copies.py   puts files that are nearly the same together
seekframe/meaning.py  finds text about the same thing
seekframe/papers.py   splits exam papers into questions and matches them
seekframe/report.py   finds the kinds of questions that keep coming back
seekframe/typos.py    finds the closest words when there's no match
seekframe/sync.py     works out what changed in a folder
seekframe/server.py   the api behind the web page
seekframe/web/        the page itself
seekframe/cli.py      the commands
bench/coco.py         measures photo search
bench/ocr.py          measures how well text is read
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
