"""Checks Steposaurus app integrations (apps/*.cwl) beyond what cwltool checks.

    python tools/check_apps.py apps/*.cwl

Needs PyYAML. Run cwltool --validate on the same files as well: that checks the
CWL; this checks the stego: fields and the subset of CWL the runner supports.
"""

import re
import sys
from pathlib import Path

import yaml

INSTALL_KEYS = {"conda", "pip", "winget", "brew", "brew-cask", "download", "guided"}
SYSTEMS = {"windows", "mac", "linux"}
# CWL features the runner doesn't support: it runs on a bare PC, with no
# JavaScript engine or container runtime.
UNSUPPORTED = {"InlineJavascriptRequirement", "DockerRequirement", "ShellCommandRequirement"}


def problems(path, doc, seen_actions):
    out = []
    say = out.append
    if doc.get("class") != "CommandLineTool":
        say("class must be CommandLineTool")
    if not doc.get("label"):
        say("needs a label: the app's name and what it does")

    if "stego:phrases" in doc:
        say("stego:phrases is now stego:actions: action names like trim-reads, not sentences")
    actions = doc.get("stego:actions")
    if not isinstance(actions, list) or not actions:
        say("stego:actions must list the action names pipelines use, like [trim-reads]")
    else:
        for a in actions:
            if not isinstance(a, str) or not re.match(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$", a):
                say(f"action {a!r}: lowercase words joined by -, naming the lab work, like trim-reads")
                continue
            if a in seen_actions:
                say(f'action {a} is already used by {seen_actions[a]}')
            seen_actions[a] = path.name

    install = doc.get("stego:install")
    if not isinstance(install, list) or not install:
        say("stego:install must list at least one way to get the app")
    else:
        for i, way in enumerate(install, 1):
            if not isinstance(way, dict):
                say(f"stego:install entry {i} must be a mapping")
                continue
            kinds = set(way) & INSTALL_KEYS
            if len(kinds) != 1:
                say(f"stego:install entry {i} needs exactly one of: {', '.join(sorted(INSTALL_KEYS))}")
            if "download" in way and not way.get("sha256"):
                say(f"stego:install entry {i}: a download needs its sha256")
            systems = way.get("system", sorted(SYSTEMS))
            systems = [systems] if isinstance(systems, str) else systems
            if not set(systems) <= SYSTEMS:
                say(f"stego:install entry {i}: system must be among {', '.join(sorted(SYSTEMS))}")

    test = doc.get("stego:test")
    if not isinstance(test, dict) or not isinstance(test.get("job"), dict):
        say("needs a stego:test with a job (its inputs), so CI can install and run it")
    else:
        outs = doc.get("outputs") or {}
        names = set(outs) if isinstance(outs, dict) else {o.get("id") for o in outs}
        for name in test.get("expect") or []:
            if name not in names:
                say(f"stego:test expects {name!r}, which isn't one of the outputs")
        if not test.get("expect"):
            say("stego:test needs expect: the outputs a working run makes")

    cols = doc.get("stego:columns")
    if cols is not None:
        outs = doc.get("outputs") or {}
        out_names = set(outs) if isinstance(outs, dict) else {o.get("id") for o in outs}
        if not isinstance(cols, dict):
            say("stego:columns should map each column's name to {output, path, label}")
        else:
            for col, spec in cols.items():
                if not isinstance(spec, dict) or spec.get("output") not in out_names or not spec.get("path"):
                    say(f"stego:columns {col}: needs output (one of the outputs) and path (keys joined by .)")

    for section in ("requirements",):
        reqs = doc.get(section) or {}
        names = set(reqs) if isinstance(reqs, dict) else {r.get("class") for r in reqs}
        for bad in sorted(names & UNSUPPORTED):
            say(f"{bad} isn't supported: the runner has no JavaScript engine or containers")

    for kind in ("inputs", "outputs"):
        items = doc.get(kind) or {}
        if isinstance(items, list):
            items = {i.get("id"): i for i in items}
        for name, spec in items.items():
            if not isinstance(spec, dict) or not spec.get("label"):
                say(f"{kind[:-1]} {name} needs a label: it's what the form and the results page show")
    return out


def main(paths):
    seen, failed = {}, 0
    for p in map(Path, paths):
        doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        found = problems(p, doc, seen)
        for msg in found:
            print(f"{p}: {msg}")
        failed += bool(found)
        if not found:
            print(f"{p}: OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
