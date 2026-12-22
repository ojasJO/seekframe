import argparse
import sys
from pathlib import Path

from . import images
from .store import Store
from .sync import sync


def clock(second):
    minutes, seconds = divmod(int(second), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def main():
    parser = argparse.ArgumentParser(prog="seekframe")
    parser.add_argument("--db", default=Path.home() / ".seekframe" / "index.db")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync", help="index a folder, or update it")
    p.add_argument("folder")

    p = sub.add_parser("search", help="search everything indexed so far")
    p.add_argument("query")
    p.add_argument("-n", type=int, default=10, help="number of files to show")
    p.add_argument("--images", action="store_true", help="search pictures and videos by what's in them")

    args = parser.parse_args()
    # windows consoles still choke on some characters
    sys.stdout.reconfigure(errors="replace")
    store = Store(args.db)
    try:
        if args.command == "sync":
            try:
                count = sync(store, args.folder)
            except NotADirectoryError as e:
                sys.exit(f"not a folder: {e}")
            print(", ".join(f"{n} {what}" for what, n in count.items()) or "nothing to index")
            if count["images skipped"] or count["videos skipped"]:
                print("image search isn't installed, see the README")
        elif args.images:
            if not images.available():
                sys.exit("image search isn't installed, see the README")
            files = images.search_images(store, images.Clip(), args.query, args.n)
            for file in files:
                print(file["path"])
                for score, second in file["hits"]:
                    print(f"    {score:.2f}" + (f" at {clock(second)}" if second is not None else ""))
            if not files:
                print("no images or videos indexed yet")
        else:
            files = store.search(args.query, args.n)
            for file in files:
                print(file["path"])
                for hit in file["hits"]:
                    where = f"page {hit['page']}" if hit["page"] else f"line {hit['line']}"
                    print(f"    {where}: " + " ".join(hit["preview"].split()))
                more = file["total"] - len(file["hits"])
                if more:
                    print(f"    and {more} more")
            if not files:
                print("no matches")
    finally:
        store.close()


if __name__ == "__main__":
    main()
