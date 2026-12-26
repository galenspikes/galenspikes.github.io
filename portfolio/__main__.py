import argparse
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser(prog="portfolio")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("refresh")
    sub.add_parser("linkedin").add_argument("zip", type=Path)
    sub.add_parser("build")
    sub.add_parser("check")
    sub.add_parser("preview")
    args = p.parse_args()

    if args.command == "check":
        from .check import main as check
        raise SystemExit(check())

    from .config import load
    if args.command == "preview":
        from .preview import draw
        print(draw(load()))
        return
    from .db import connect
    con = connect()
    if args.command == "refresh":
        from .fetch import refresh
        refresh(con, load())
    elif args.command == "linkedin":
        from .linkedin import import_export
        for name, n in import_export(con, args.zip.expanduser()).items():
            print(f"{name:20} {n}")
    else:
        from .build import build
        for path in build(con, load()):
            print(path)


main()
