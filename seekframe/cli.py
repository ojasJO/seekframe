import argparse
import sys
from pathlib import Path

from . import images, meaning, ocr, papers, report
from .extract import Unreadable
from .search import only_pictures, search
from .store import MARK, Store
from .sync import sync


def clock(second):
    minutes, seconds = divmod(int(second), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def where(file, hit):
    if isinstance(hit["page"], str):
        return f"{hit['page']} {hit['line'] or ''}".strip()
    if hit["page"]:
        return f"page {hit['page']}"
    if hit["second"] is not None:
        return f"said at {clock(hit['second'])}"
    if hit["line"]:
        picture = Path(file["path"]).suffix.lower() in images.IMAGES
        return "in the picture" if picture else f"line {hit['line']}"
    return "name"


def show_text(file):
    for hit in file["hits"]:
        preview = hit["preview"].replace(MARK[0], "[").replace(MARK[1], "]")
        print(f"    {where(file, hit)}: " + " ".join(preview.split()))
    more = file["total"] - len(file["hits"])
    if more:
        print(f"    and {more} more")


def show_means(file):
    for hit in file["hits"]:
        print(f"    about this, {where(file, hit)}: " + " ".join(hit["preview"].split()))


def show_looks(file):
    for score, second in file["hits"]:
        at = "" if second is None else f" at {clock(second)}"
        print(f"    looks like it{at} ({score:.2f})")


def show_copies(paths):
    for path in paths[:3]:
        print(f"    nearly the same: {path}")
    if len(paths) > 3:
        print(f"    and {len(paths) - 3} more like that")


def show_progress(n, path):
    # only the start of a long name, so the line doesn't wrap
    print(f"\r{n} {path.name[:50]:<50}", end="", file=sys.stderr, flush=True)


def run_sync(store, folder):
    # not when the output goes to a file
    watching = sys.stderr.isatty()
    try:
        count = sync(store, folder, progress=show_progress if watching else None)
    except NotADirectoryError as e:
        sys.exit(f"not a folder: {e}")
    if watching:
        print("\r" + " " * 70 + "\r", end="", file=sys.stderr)
    print(", ".join(f"{n} {what}" for what, n in count.items()) or "nothing to index")
    if count["images skipped"] or count["videos skipped"]:
        print("image search isn't installed, see the README")


def run_search(store, args):
    if args.images and not images.available():
        sys.exit("image search isn't installed, see the README")

    # loading clip takes a few seconds, so skip it when there's nothing for it to do
    clip = fixed = None
    if not args.text and images.available() and store.has_vectors():
        clip = images.Clip()
    model = None
    if not args.text and not args.images and meaning.available() and store.has_meaning():
        model = meaning.Meaning()

    if args.images:
        files = only_pictures(store, clip, args.query, args.n) if clip else []
    else:
        files, fixed = search(store, args.query, clip, args.n, model)

    if fixed:
        print(f"nothing says {args.query!r}, searched for {fixed!r}")
    for file in files:
        print(file["path"])
        if "text" in file:
            show_text(file["text"])
        if "means" in file:
            show_means(file["means"])
        if "looks" in file:
            show_looks(file["looks"])
        show_copies(file["copies"])
    if not files:
        print("no matches")


def run_asked(store, args):
    if not meaning.available():
        sys.exit("this needs the meaning install, see the README")
    question = args.question
    if args.photo:
        if not ocr.available():
            sys.exit("reading photos needs the images install, see the README")
        try:
            found = papers.read_photo(ocr.Reader(), Path(args.photo).read_bytes())
        except (OSError, Unreadable):
            sys.exit(f"couldn't open {args.photo}, it has to be a jpg or png")
        if not found:
            sys.exit("couldn't read any text in it")
        question = found[0]
        print(f"read: {question}\n")
    if not question:
        sys.exit("give it a question or --photo")

    model = meaning.Meaning()
    groups = papers.asked(store, model, question, args.n)
    for group in groups:
        print(group["text"][:200])
        years = sorted({p["year"] for p in group["papers"] if p["year"]})
        if years:
            print("    asked in " + ", ".join(map(str, years)))
        for paper in group["papers"][:5]:
            at = where(paper, {**paper, "second": None})
            print(f"    {paper['path']}: question {paper['number']}, {at}")
        if len(group["papers"]) > 5:
            print(f"    and {len(group['papers']) - 5} more")
    if not groups:
        print("no questions like that in a past paper")
    files = papers.covered(store, model, question)
    if files:
        print("\nin your other files:")
    for file in files:
        print(file["path"])
        show_means(file)


def run_report(store, args):
    if not meaning.available():
        sys.exit("this needs the meaning install, see the README")
    options = report.folders(store)
    folder = report.pick(options, args.folder or "")
    if not folder:
        if not options:
            sys.exit("no folder with exam papers from more than one year, sync one first")
        print("pick a folder of papers, by its name or the whole path:")
        return print("\n".join(f"    {f}" for f in options))

    kinds = report.repeats(store, meaning.Meaning(), folder)
    missing = [kind for kind in kinds if not kind["file"]]
    print(f"{len(kinds)} kinds of questions came up in more than one year")
    print(f"for {len(missing)} of them nothing close was found in your other files")
    for kind in (missing if args.missing else kinds)[: args.n]:
        years = ", ".join(str(e["year"]) for e in kind["examples"])
        print(f"\n{years} ({kind['questions']} different questions)")
        for example in kind["examples"]:
            print(f"    {example['year']}: {example['text'][:150]}")
            at = where(example, {**example, "second": None})
            print(f"          {Path(example['path']).name}, question {example['number']}, {at}")
        file = kind["file"]
        print(f"    see {file['path']}, {where(file, file)}" if file else "    nothing close in your other files")


def run_server(args):
    try:
        import uvicorn

        from .server import create_app
    except ImportError:
        sys.exit("the web page isn't installed, see the README")
    print(f"open http://127.0.0.1:{args.port} (ctrl+c to stop)")
    # 127.0.0.1 so nobody else on the wifi can search your files
    app = create_app(args.db, warm_up=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")


def main():
    parser = argparse.ArgumentParser(prog="seekframe")
    parser.add_argument("--db", default=Path.home() / ".seekframe" / "index.db")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync", help="index a folder, or update it")
    p.add_argument("folder")

    p = sub.add_parser("search", help="search everything indexed so far")
    p.add_argument("query")
    p.add_argument("-n", type=int, default=10, help="number of files to show")
    only = p.add_mutually_exclusive_group()
    only.add_argument("--text", action="store_true", help="only words, starts faster")
    only.add_argument("--images", action="store_true", help="only pictures and videos")

    p = sub.add_parser("asked", help="find a question in past exam papers")
    p.add_argument("question", nargs="?", help="a whole question, or just the topic")
    p.add_argument("--photo", help="a picture of the question")
    p.add_argument("-n", type=int, default=10, help="number of questions to show")

    p = sub.add_parser("report", help="what keeps coming back in a folder of exam papers")
    p.add_argument("folder", nargs="?", help="its name, leave it out to see which ones there are")
    p.add_argument("--missing", action="store_true", help="only if your other files don't have it")
    p.add_argument("-n", type=int, default=20, help="number of kinds to show")

    p = sub.add_parser("serve", help="open the search page on this computer")
    p.add_argument("--port", type=int, default=8000)

    args = parser.parse_args()
    if args.command == "serve":
        return run_server(args)
    # windows consoles still choke on some characters
    sys.stdout.reconfigure(errors="replace")
    store = Store(args.db)
    try:
        if args.command == "sync":
            run_sync(store, args.folder)
        elif args.command == "asked":
            run_asked(store, args)
        elif args.command == "report":
            run_report(store, args)
        else:
            run_search(store, args)
    finally:
        store.close()


if __name__ == "__main__":
    main()
