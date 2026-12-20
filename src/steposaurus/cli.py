"""steposaurus check FILE.md: the check, from a terminal."""

from __future__ import annotations

import argparse
import sys

from .apps import declared, load
from .check import check
from .pipeline import read


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="steposaurus")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check a pipeline file, changing and running nothing")
    c.add_argument("files", nargs="+")
    c.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable); "
                        "without it, actions aren't checked")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    actions = declared(load(a.apps)) if a.apps else None
    worst = 0
    for name in a.files:
        p = read(name)
        found = check(p, actions)
        errors = sum(1 for x in found if x.severity == "error")
        print(f"{name}: {p.title or '(no title)'}")
        for x in found:
            print(f"  {x}")
        if not found:
            print("  OK: no problems")
        worst = max(worst, 1 if errors else 0)
    return worst


if __name__ == "__main__":
    sys.exit(main())
