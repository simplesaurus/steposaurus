"""steposaurus check FILE.md: the check, from a terminal."""

from __future__ import annotations

import argparse
import sys

from .apps import catalogue, load
from .check import check
from .pipeline import read


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="steposaurus")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check", help="check a pipeline file, changing and running nothing")
    c.add_argument("files", nargs="+")
    c.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable); "
                        "built-in actions are always known")
    r = sub.add_parser("run", help="run a pipeline in this terminal")
    r.add_argument("file")
    r.add_argument("--input", "-i", action="append", default=[], metavar="NAME=VALUE",
                   help="an input's value (repeatable); inputs not given use their default")
    c.add_argument("--packs", action="store_true",
                   help="also download the packs the file names and run their Python, to check the steps that use them")
    r.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable)")
    r.add_argument("--out", metavar="FOLDER", help="where results folders go (default: results/ beside the file)")
    r.add_argument("--yes", action="store_true", help="answer yes to every ask: step")
    o = sub.add_parser("open", help="open a pipeline in the browser page, to run it there")
    o.add_argument("file")
    o.add_argument("--apps", action="append", default=[], metavar="FOLDER", help="an apps/ folder (repeatable)")
    o.add_argument("--id", help="the pipeline's id, from its copy line (remembers what was allowed and chosen)")
    o.add_argument("--no-browser", action="store_true", help="print the address instead of opening a browser")
    ls = sub.add_parser("actions", help="list the actions steps can use, with their settings")
    ls.add_argument("--apps", action="append", default=[], metavar="FOLDER", help="an apps/ folder (repeatable)")
    a = ap.parse_args(argv)
    from .actions import load_pack
    for folder in getattr(a, "apps", []):
        load_pack(folder)
    if a.command == "open":
        from pathlib import Path

        from .web.server import serve
        return serve(Path(a.file), a.id, apps=a.apps, browser=not a.no_browser)
    if a.command == "actions":
        return _list_actions(a)
    if a.command == "run":
        return _run(a)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    worst = 0
    for name in a.files:
        p = read(name)
        from .packs import ensure, tokens
        # Loading a pack runs its Python: only when asked to.
        pack_apps, why = ensure(p, tokens(p)) if a.packs else ([], [])
        skipped = bool(p.packs) and not a.packs
        for w in why:
            print(f"{name}: {w}")
        worst = max(worst, 1 if why else 0)
        actions = catalogue(load([*a.apps, *pack_apps]))
        found = [x for x in check(p, actions) if not (skipped and "no action called" in x.message)]
        errors = sum(1 for x in found if x.severity == "error")
        print(f"{name}: {p.title or '(no title)'}")
        for x in found:
            print(f"  {x}")
        if skipped:
            print("  Not checked: its packs' actions (--packs downloads the packs and runs their Python)")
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
    from .packs import ensure, tokens
    pack_apps, why = ensure(p, tokens(p, given))
    if why:
        print("Stopped: " + "\n".join(why))
        return 1
    try:
        result = run_pipeline(p, given, load([*a.apps, *pack_apps]), Path(a.out) if a.out else None, ask=ask, log=print)
    except (RunError, InputError) as e:
        print(f"Stopped: {e}")
        return 1
    print(f"\nDone: {len(result.table.df)} item(s); results in {result.folder}")
    for f in result.record.get("saved", []):
        print(f"  {f}")
    return 0


def _list_actions(a) -> int:
    from .apps import catalogue, load
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for name, spec in sorted(catalogue(load(a.apps)).items()):
        shape = {"result": "  (makes a result: needs as:)", "table": "  (works on rows)"}.get(spec.get("shape"), "")
        print(f"{name}: {spec.get('label', '')}{shape}")
        for key, s in (spec.get("settings") or {}).items():
            s = s or {}
            bits = [str(s.get("type", ""))]
            if "default" in s:
                bits.append(f"default {s['default']}" + (f" {s['unit']}" if s.get("unit") else ""))
            elif s.get("unit"):
                bits.append(f"in {s['unit']}")
            if s.get("symbols"):
                bits.append("one of " + ", ".join(map(str, s["symbols"])))
            if s.get("required"):
                bits.append("needed")
            print(f"    {key}: {s.get('label', '')}  [{'; '.join(b for b in bits if b)}]")
        cols = [c for c in spec.get("columns") or [] if c != "file"]
        if cols:
            print(f"    adds: {', '.join(cols)}")
    return 0
