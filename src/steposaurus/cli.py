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
    r = sub.add_parser("run", help="run a pipeline in this terminal")
    r.add_argument("file")
    r.add_argument("--input", "-i", action="append", default=[], metavar="NAME=VALUE",
                   help="an input's value (repeatable); inputs not given use their default")
    r.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable)")
    r.add_argument("--out", metavar="FOLDER", help="where results folders go (default: results/ beside the file)")
    r.add_argument("--yes", action="store_true", help="answer yes to every ask: step")
    a = ap.parse_args(argv)
    if a.command == "run":
        return _run(a)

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


def _run(a) -> int:
    from pathlib import Path

    from .apps import load
    from .inputs import InputError
    from .run import RunError, run_pipeline

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    given = {}
    for item in a.input:
        name, sep, value = item.partition("=")
        if not sep:
            print(f"--input {item!r}: write it as name=value")
            return 2
        given[name.strip()] = value

    def ask(question, show):
        if a.yes:
            print(f"{question} yes (--yes)")
            return True
        if not sys.stdin.isatty():
            print(f"{question} (no one to answer: run with --yes to go on)")
            return False
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")

    p = read(a.file)
    try:
        result = run_pipeline(p, given, load(a.apps), Path(a.out) if a.out else None, ask=ask, log=print)
    except (RunError, InputError) as e:
        print(f"Stopped: {e}")
        return 1
    print(f"\nDone: {len(result.table.df)} item(s); results in {result.folder}")
    for f in result.record.get("saved", []):
        print(f"  {f}")
    return 0
