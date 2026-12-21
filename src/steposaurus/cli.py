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
    c.add_argument("--json", action="store_true",
                   help="describe the pipeline as JSON (its problems, inputs, steps, packs and actions), for an editor")
    c.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable); "
                        "built-in actions are always known")
    r = sub.add_parser("run", help="run a pipeline in this terminal")
    r.add_argument("file")
    r.add_argument("--input", "-i", action="append", default=[], metavar="NAME=VALUE",
                   help="an input's value (repeatable); inputs not given use their default")
    r.add_argument("--apps", action="append", default=[], metavar="FOLDER",
                   help="an apps/ folder whose actions steps may use (repeatable)")
    r.add_argument("--out", metavar="FOLDER", help="where results folders go (default: results/ beside the file)")
    r.add_argument("--yes", action="store_true", help="answer yes to every ask: step")
    r.add_argument("--watch", action="store_true",
                   help="run it in the browser page, so a person can watch it (and answer its questions)")
    r.add_argument("--no-browser", action="store_true", help="with --watch: print the page's address instead of opening it")
    r.add_argument("--linger", type=float, default=300, metavar="SECONDS",
                   help="with --watch: how long the page stays up after the run, while its tab is open (default 300; 0 to end at once)")
    r.add_argument("--id", help="with --watch: the pipeline's id, from its copy line")
    r.add_argument("--events", action="store_true",
                   help="for an editor: read {\"inputs\": {...}} as the first line of standard input, write what "
                        "happens as JSON lines, and read each ask: step's answer as a line {\"answer\": true}")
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
    if a.json:
        import json
        from pathlib import Path

        from .describe import describe
        found = []
        for name in a.files:
            try:
                found.append({"file": name, **describe(Path(name), a.apps)})
            except (OSError, ValueError) as e:
                found.append({"file": name, "problems": [{"line": 0, "severity": "error", "message": str(e), "heading": ""}]})
        print(json.dumps(found[0] if len(found) == 1 else found, indent=None, default=str))
        return 1 if any(x["severity"] == "error" for f in found for x in f.get("problems", [])) else 0
    worst = 0
    for name in a.files:
        p = read(name)
        from .packs import ensure, tokens
        pack_apps, why = ensure(p, tokens(p))
        for w in why:
            print(f"{name}: {w}")
        worst = max(worst, 1 if why else 0)
        actions = catalogue(load([*a.apps, *pack_apps]))
        found = check(p, actions)
        errors = sum(1 for x in found if x.severity == "error")
        print(f"{name}: {p.title or '(no title)'}")
        for x in found:
            print(f"  {x}")
        if not found:
            print("  OK: no problems")
        worst = max(worst, 1 if errors else 0)
    return worst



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

    if a.events:
        return _events(a, given)
    if a.watch:
        import getpass

        from .web.server import watch
        out = Path(a.out) if a.out else Path(a.file).resolve().parent / "results"
        return watch(Path(a.file), given, out.resolve(), a.id, apps=a.apps, yes=a.yes, browser=not a.no_browser,
                     linger=a.linger, operator=getpass.getuser())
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


def _events(a, given: dict) -> int:
    """`steposaurus run --events`: a run for an editor, which reads its inputs
    and answers on standard input and what happens as JSON lines on standard
    output. Anything the pipeline's own code prints goes to standard error."""
    import json
    from pathlib import Path

    from .apps import load
    from .inputs import InputError
    from .run import RunError, run_pipeline

    out = sys.stdout
    sys.stdout = sys.stderr

    def emit(**e) -> None:
        out.write(json.dumps(e, default=str) + "\n")
        out.flush()

    first = sys.stdin.readline()
    try:
        sent = json.loads(first) if first.strip() else {}
    except ValueError:
        sent = {}
    given.update({str(k): str(v) for k, v in (sent.get("inputs") or {}).items() if v is not None and str(v) != ""})

    def ask(question, show):
        emit(t="ask", question=question, show=show if isinstance(show, (list, dict, str)) else None)
        line = sys.stdin.readline()
        try:
            return bool(json.loads(line).get("answer")) if line.strip() else False
        except ValueError:
            return False

    p = read(a.file)
    from .packs import ensure, tokens
    pack_apps, why = ensure(p, tokens(p, given))
    if why:
        emit(t="stopped", error="; ".join(why))
        return 1
    try:
        result = run_pipeline(p, given, load([*a.apps, *pack_apps]), Path(a.out) if a.out else None, ask=ask,
                              log=lambda text: emit(t="log", text=str(text)))
    except (RunError, InputError) as e:
        emit(t="stopped", error=str(e))
        return 1

    def preview(name, table):
        df = table.df.drop(columns=["file"], errors="ignore")
        return {"name": name, "columns": [str(c) for c in df.columns], "total": len(df),
                "rows": df.head(50).astype(str).values.tolist()}
    tables = [preview("items", result.table)] + [preview(n, t) for n, t in result.named.items() if hasattr(t, "df")]
    emit(t="done", folder=str(result.folder), saved=result.record.get("saved", []), left_out=len(result.table.left_out),
         tables=tables)
    return 0


if __name__ == "__main__":
    sys.exit(main())
