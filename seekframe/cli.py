import argparse
import sys
from pathlib import Path

from .store import Store
from .sync import sync


def main():
    parser = argparse.ArgumentParser(prog="seekframe")
    parser.add_argument("--db", default=Path.home() / ".seekframe" / "index.db")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("sync", help="index a folder, or update it")
    p.add_argument("folder")

    p = sub.add_parser("search", help="search everything indexed so far")
    p.add_argument("query")
    p.add_argument("-n", type=int, default=10, help="number of results")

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
        else:
            hits = store.search(args.query, args.n)
            for hit in hits:
                where = f" page {hit['page']}" if hit["page"] else f":{hit['line']}"
                print(hit["path"] + where)
                print("    " + " ".join(hit["preview"].split()))
            if not hits:
                print("no matches")
    finally:
        store.close()


if __name__ == "__main__":
    main()
