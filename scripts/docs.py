"""Make the generated parts of the documentation, then build it with MkDocs.

    uv run --all-extras python scripts/docs.py           # generate only
    uv run --all-extras --with mkdocs-material python scripts/docs.py --build

Generated (not in git): docs/reference/actions.md, from the actions
themselves; docs/examples/<name>.md, the example pipelines as they are;
and docs/examples/files/elisa-example.zip, the first tutorial's files.
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
EXAMPLES = [ROOT / "tests" / "pipelines", ROOT / "tests" / "more"]
RAW = ROOT / "build" / "docs-files"
sys.path.insert(0, str(ROOT))


def actions() -> None:
    from steposaurus.apps import catalogue, load
    cat = catalogue(load([ROOT / "apps"]))
    used: dict[str, list[str]] = {}
    for folder in EXAMPLES:
        for f in sorted(folder.glob("*.md")):
            for name in set(re.findall(r"^action:\s*([\w-]+)", f.read_text(encoding="utf-8"), re.M)):
                used.setdefault(name, []).append(f.stem)
    out = ["# Actions", "",
           "An action is a step someone has already written: counting colonies, fitting",
           "a curve, resizing photos. A step uses one with `action:`, and gives its",
           "settings beside it. Settings with a default can be left out.", "",
           "```step", "action: count-colonies", "smallest: 0.3 mm", "```", "",
           "This page is made from the actions themselves, so it's always up to date.", ""]
    for name, spec in sorted(cat.items()):
        shape = {"result": "It makes a result, so the step needs `as:` to name it.",
                 "table": "It works on the whole table.", "each": "It works on each item in turn."}.get(spec.get("shape"), "")
        out += [f"## {name}", "", f"**{spec.get('label', '')}.** {shape}", ""]
        settings = spec.get("settings") or {}
        if settings:
            out += ["| Setting | What it is | Kind | Default |", "|---|---|---|---|"]
            for key, s in settings.items():
                s = s or {}
                kind = str(s.get("type", ""))
                if s.get("symbols"):
                    kind += ": " + ", ".join(f"`{x}`" for x in s["symbols"])
                default = s.get("default", "*needed*" if s.get("required") else "")
                if default not in ("", None) and s.get("unit"):
                    default = f"{default} {s['unit']}"
                elif s.get("unit") and default in ("", None):
                    kind += f", in {s['unit']}"
                if isinstance(default, bool):
                    default = "yes" if default else "no"
                out.append(f"| `{key}` | {s.get('label', '')} | {kind} | {default} |")
            out.append("")
        cols = [c for c in spec.get("columns") or [] if c != "file"]
        if cols:
            out += ["Adds: " + ", ".join(f"`{c}`" for c in cols) + ".", ""]
        if name in used:
            out += ["Used in: " + ", ".join(f"[{x}](../examples/{x}.md)" for x in sorted(used[name])) + ".", ""]
    (DOCS / "reference" / "actions.md").write_text("\n".join(out), encoding="utf-8")
    # One line each, for the quick reference page (docs/reference/quick.md).
    short = ["| Action | Does | Settings |", "|---|---|---|"]
    for name, spec in sorted(cat.items()):
        keys = ", ".join(f"`{k}`" for k in (spec.get("settings") or {}))
        short.append(f"| [`{name}`](actions.md#{name}) | {spec.get('label', '')} | {keys} |")
    snippets = ROOT / "build" / "docs-snippets"
    snippets.mkdir(parents=True, exist_ok=True)
    (snippets / "actions-list.md").write_text("\n".join(short) + "\n", encoding="utf-8")


def examples() -> None:
    rows = []
    for folder in EXAMPLES:
        for f in sorted(folder.glob("*.md")):
            text = f.read_text(encoding="utf-8")
            title = re.search(r"^# (.+)$", text, re.M).group(1)
            about = _first_paragraph(text)
            note = (f"!!! info \"This is the pipeline file itself\"\n"
                    f"    <a href=\"files/{f.name}\" download>Download {f.name}</a>, save it, and paste the line\n"
                    f"    for your computer from below to run it.\n\n")
            body = re.sub(r"^(# .+\n)", lambda m: m.group(1) + "\n" + note, text, count=1)
            (DOCS / "examples" / f"{f.stem}.md").write_text(body, encoding="utf-8")
            RAW.mkdir(parents=True, exist_ok=True)       # copied in after the build: MkDocs would make pages of them
            (RAW / f.name).write_text(text, encoding="utf-8")
            rows.append(f"| [{title}]({f.stem}.md) | {about} |")
    index = ["# Examples", "",
             "Real pipelines, each a complete file you can run. The quickest way to",
             "write a pipeline is to copy the one closest to your work and change it.", "",
             "| Pipeline | What it does |", "|---|---|", *rows, ""]
    (DOCS / "examples" / "index.md").write_text("\n".join(index), encoding="utf-8")


def _first_paragraph(text: str) -> str:
    for block in re.split(r"\n\s*\n", text):
        b = block.strip()
        if b and not b.startswith(("#", ">", "```", "<")):
            return " ".join(b.split())
    return ""


def elisa_zip() -> None:
    from tests.test_actions import Elisa
    tmp = Path(tempfile.mkdtemp())
    e = Elisa("test_concentrations")
    e.tmp, e.rng = tmp, None
    values = e.make_plate()
    (DOCS / "examples" / "files").mkdir(exist_ok=True)
    out = DOCS / "examples" / "files" / "elisa-example.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(ROOT / "tests" / "pipelines" / "elisa.md", "elisa-example/elisa.md")
        z.write(values["reading"], "elisa-example/reading.xlsx")
        z.write(values["plate_map"], "elisa-example/plate-map.csv")


if __name__ == "__main__":
    actions()
    examples()
    elisa_zip()
    if "--build" in sys.argv:
        code = subprocess.call([sys.executable, "-m", "mkdocs", "build", "--strict", "-f", str(ROOT / "mkdocs.yml")])
        if code == 0:
            import shutil
            for f in RAW.glob("*.md"):
                shutil.copy(f, ROOT / "site" / "docs" / "examples" / "files" / f.name)
        sys.exit(code)
