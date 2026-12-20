"""Decides what a CI run tests, so it only spends minutes where something changed.

    python tools/plan_tests.py --pack DIR --systems linux,windows,mac [--base SHA] [--all]

Prints JSON for GitHub Actions: {"apps": [...], "matrix": [{"system", "os"}...]}.
An app is tested when its .cwl file or its test folder (apps/tests/<name>/)
changed since --base, or with --all (weekly, manual runs, or no base). Each
app runs only on the systems its file installs on, and only on those the
pack asked for.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import yaml

RUNNER = {"linux": "ubuntu-latest", "windows": "windows-latest", "mac": "macos-latest"}
ALL_SYSTEMS = ["linux", "windows", "mac"]


def changed_files(pack: Path, base: str | None):
    if not base or set(base) == {"0"}:
        return None  # no base (a new branch, a weekly run): everything counts as changed
    r = subprocess.run(["git", "diff", "--name-only", base, "HEAD", "--", "."],
                       cwd=pack, capture_output=True, text=True)
    if r.returncode != 0:
        return None
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=pack,
                          capture_output=True, text=True).stdout.strip()
    return {(Path(root) / f).resolve() for f in r.stdout.split()}


def systems_of(tool):
    found = set()
    for way in tool.get("stego:install") or []:
        s = way.get("system", ALL_SYSTEMS)
        found |= set([s] if isinstance(s, str) else s)
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, default=Path("."))
    ap.add_argument("--systems", default="linux")
    ap.add_argument("--base")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()

    wanted = [s.strip() for s in a.systems.split(",") if s.strip() in RUNNER]
    changed = None if a.all else changed_files(a.pack, a.base)
    # In Steposaurus's own repository, a change to the testing tools or the CWL
    # code can affect any app: test them all.
    if changed is not None and any(
            c.is_relative_to((a.pack / "tools").resolve()) or c.name == "stego_cwl.py" for c in changed):
        changed = None
    apps, needed = [], set()
    for f in sorted((a.pack / "apps").glob("*.cwl")):
        test_dir = (f.parent / "tests" / f.stem).resolve()
        if changed is not None and f.resolve() not in changed and not any(
                test_dir in c.parents for c in changed):
            continue
        tool = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        on = systems_of(tool) & set(wanted)
        if on:
            apps.append(f.relative_to(a.pack).as_posix())
            needed |= on
    matrix = [{"system": s, "os": RUNNER[s]} for s in ALL_SYSTEMS if s in needed]
    print(json.dumps({"apps": apps, "matrix": matrix}))


if __name__ == "__main__":
    main()
