"""steposaurus runner: finds the pipeline file a copy line came from, and runs it.

Started by run.sh / run.ps1 as `runner.py <pipeline-id>`. The pipeline's .md
file has its id in its copy line, so the file holding the id is the one the
person copied from. Finding it asks nothing: likely folders first, then the
rest of the home folder, then other drives.

Only the standard library: this runs on a fresh uv-managed Python.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import stat
import string
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "0.2.0"
BASE = os.environ.get("STEPOSAURUS_BASE", "https://simplesaurus.github.io/steposaurus").rstrip("/")
HOME = Path(os.environ.get("STEPOSAURUS_HOME") or Path.home() / ".steposaurus")

ID_RE = re.compile(r"^[a-z0-9]{6,32}$")
MAX_MD_BYTES = 5 * 1024 * 1024

# Folders never worth looking in: program files, caches, other tools' data.
SKIP_DIRS = {
    "node_modules", "__pycache__", "site-packages", "venv", "env",
    "AppData", "Library", "Applications", "Application Data",
    "Program Files", "Program Files (x86)", "ProgramData", "Windows",
    "$Recycle.Bin", "System Volume Information", "Recovery",
    "proc", "sys", "dev",
}

# Windows: cloud placeholders (OneDrive "online-only") would be downloaded by
# reading them, so they are left alone.
_CLOUD_ONLY = 0x1000 | 0x400000 | 0x40000  # OFFLINE | RECALL_ON_DATA_ACCESS | RECALL_ON_OPEN


def say(msg: str = "") -> None:
    print(msg, flush=True)


@dataclass
class Search:
    needle: bytes
    found: list[Path] = field(default_factory=list)
    done_dirs: set[str] = field(default_factory=set)   # whole subtree searched
    files_dirs: set[str] = field(default_factory=set)  # own .md files checked
    files_checked: int = 0
    started: float = field(default_factory=time.monotonic)
    last_note: float = field(default_factory=time.monotonic)

    def note_progress(self, where: Path) -> None:
        now = time.monotonic()
        if now - self.last_note > 5:
            self.last_note = now
            say(f"  still looking... ({self.files_checked} .md files checked, now in {where})")

    def walk(self, root: Path, max_depth: int | None = None) -> None:
        """Every .md under root (to max_depth), skipping hidden and tool folders."""
        try:
            root = root.resolve()
        except OSError:
            return
        if not root.is_dir():
            return
        if os.path.normcase(root) in self.done_dirs:
            return
        base_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            key = os.path.normcase(dirpath)
            depth = len(Path(dirpath).parts) - base_depth
            if max_depth is not None and depth >= max_depth:
                dirnames[:] = []
            else:
                dirnames[:] = [
                    d for d in dirnames
                    if not d.startswith(".") and d not in SKIP_DIRS
                    and os.path.normcase(os.path.join(dirpath, d)) not in self.done_dirs
                ]
            # Only a walk with no depth limit sees a folder's whole subtree.
            if max_depth is None:
                self.done_dirs.add(key)
            if key not in self.files_dirs:
                self.files_dirs.add(key)
                for name in filenames:
                    if name.lower().endswith((".md", ".markdown")):
                        self.check(Path(dirpath, name))
            self.note_progress(Path(dirpath))

    def check(self, path: Path) -> None:
        try:
            st = path.stat()
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_MD_BYTES:
                return
            if getattr(st, "st_file_attributes", 0) & _CLOUD_ONLY:
                return
            self.files_checked += 1
            with open(path, "rb") as f:
                if self.needle in f.read():
                    self.found.append(path)
        except OSError:
            pass


def search_roots() -> list[tuple[str, list[tuple[Path, int | None]]]]:
    """Where to look, in order: (label, [(folder, max depth)])."""
    home = Path.home()
    likely: list[tuple[Path, int | None]] = [(Path.cwd(), 3)]
    for name in ("Downloads", "Desktop", "Documents"):
        likely.append((home / name, None))
    # Windows: OneDrive moves Desktop and Documents into itself.
    for od in sorted(home.glob("OneDrive*")):
        for name in ("Desktop", "Documents", "Downloads"):
            likely.append((od / name, None))

    others: list[tuple[Path, int | None]] = []
    if os.name == "nt":
        system = os.environ.get("SystemDrive", "C:").upper()
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:\\")
            if f"{letter}:" != system and drive.exists():
                others.append((drive, 6))
    else:
        for mount in ("/Volumes", "/media", "/run/media", "/mnt"):
            if os.path.isdir(mount):
                others.append((Path(mount), 7))

    return [
        ("the usual folders (Downloads, Desktop, Documents)", likely),
        ("the rest of your home folder", [(home, None)]),
        ("other drives (USB sticks, network drives)", others),
    ]


def find_pipeline(pipeline_id: str) -> Path | None:
    search = Search(needle=pipeline_id.encode())
    for label, roots in search_roots():
        if not roots:
            continue
        say(f"Looking in {label}...")
        for root, depth in roots:
            search.walk(root, depth)
        if search.found:
            break
    if not search.found:
        return None
    # Copies of the same pipeline: one in the folder the line was pasted in
    # (or under it) first, then the one changed last.
    here = Path.cwd().resolve()
    found = sorted(set(search.found), key=lambda p: (here in p.resolve().parents, p.stat().st_mtime), reverse=True)
    if len(found) > 1:
        which = "the one in this folder" if here in found[0].resolve().parents else "the newest"
        say(f"Found {len(found)} copies of this pipeline; using {which}. The others:")
        for p in found[1:]:
            say(f"  {p}")
    return found[0]


@dataclass
class Pipeline:
    path: Path
    text: str
    title: str
    sections: list[str]
    code_blocks: int


def read_pipeline(path: Path) -> Pipeline:
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    title = path.stem
    sections: list[str] = []
    code_blocks = 0
    fence: str | None = None
    for line in text.split("\n"):
        stripped = line.lstrip()
        m = re.match(r"(`{3,}|~{3,})", stripped)
        if m:
            if fence is None:
                fence = m.group(1)
                code_blocks += 1
            elif stripped.startswith(fence) and not stripped[len(fence):].strip():
                fence = None
            continue
        if fence is not None:
            continue
        h = re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", line)
        if h:
            if len(h.group(1)) == 1 and title == path.stem:
                title = h.group(2)
            elif len(h.group(1)) == 2:
                sections.append(h.group(2))
    return Pipeline(path, text, title, sections, code_blocks)


def main(argv: list[str]) -> int:
    # Windows consoles may not be UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass

    if len(argv) < 2 or not ID_RE.match(argv[1]):
        say("steposaurus: this needs the pipeline's id. Copy the whole line from the top of the pipeline file.")
        return 2
    pipeline_id = argv[1]

    say(f"steposaurus {VERSION}: finding pipeline {pipeline_id}")
    started = time.monotonic()
    path = find_pipeline(pipeline_id)
    if path is None:
        say("")
        say("Couldn't find the pipeline file on this computer.")
        say("Save the .md file (into Downloads or Documents, say), then run the line again.")
        return 1

    pipeline = read_pipeline(path)
    say(f"Found it in {time.monotonic() - started:.1f}s: {path}")
    say(f"Pipeline: {pipeline.title}")
    return start(path, pipeline_id)


def get(url: str) -> bytes:
    if not url.startswith(("http://", "https://")):     # a local folder as the base, for testing
        return Path(url.removeprefix("file://")).read_bytes()
    with urllib.request.urlopen(url, timeout=30) as r:
        return r.read()


def package() -> dict | None:
    """What the site publishes: the steposaurus package, its pinned versions and
    its apps, saved here so a run works offline once it has worked online."""
    saved = HOME / "package"
    try:
        info = json.loads(get(f"{BASE}/package.json"))
        if (saved / "package.json").exists() and json.loads((saved / "package.json").read_text()) == info:
            return info | {"here": str(saved)}
        new = HOME / "package.new"
        shutil.rmtree(new, ignore_errors=True)
        (new / "apps").mkdir(parents=True)
        (new / "constraints.txt").write_bytes(get(f"{BASE}/{info['constraints']}"))
        for app in info.get("apps", []):
            (new / "apps" / Path(app).name).write_bytes(get(f"{BASE}/{app}"))
        (new / "package.json").write_text(json.dumps(info))
        shutil.rmtree(saved, ignore_errors=True)
        new.rename(saved)
    except (OSError, ValueError, KeyError) as e:
        if not (saved / "package.json").exists():
            say(f"steposaurus: couldn't download the program from {BASE} ({e}). Are you connected to the internet?")
            return None
        say("(Offline: using the program from last time.)")
        info = json.loads((saved / "package.json").read_text())
    return info | {"here": str(saved)}


def start(path: Path, pipeline_id: str) -> int:
    """Open the pipeline's page in the browser, with the published package."""
    info = package()
    if info is None:
        return 1
    here = Path(info["here"])
    wheel = info["wheel"] if "://" in info["wheel"] else f"{BASE}/{info['wheel']}"
    uv = os.environ.get("UV") or str(HOME / "bin" / ("uv.exe" if os.name == "nt" else "uv"))
    # Its own environment, made once for each published package, with the pinned versions.
    venv = HOME / "envs" / ("app-" + Path(info["wheel"]).parent.name)
    exe = venv / ("Scripts/steposaurus.exe" if os.name == "nt" else "bin/steposaurus")
    if not exe.exists():
        say("Getting the program ready (once for each new version)...")
        shutil.rmtree(venv, ignore_errors=True)
        for step in ([uv, "venv", "--quiet", "--managed-python", "--python", "3.12", str(venv)],
                     [uv, "pip", "install", "--quiet", "--python", str(venv), wheel,
                      "--constraint", str(here / "constraints.txt")]):
            if subprocess.call(step) != 0:
                shutil.rmtree(venv, ignore_errors=True)
                say("steposaurus: getting the program ready failed (see above).")
                return 1
        for old in (HOME / "envs").glob("app-*"):   # earlier versions
            if old != venv:
                shutil.rmtree(old, ignore_errors=True)
    cmd = [str(exe)]
    if os.environ.get("STEPOSAURUS_CHECK_ONLY"):     # for testing the copy line: no server
        cmd += ["check", str(path), "--apps", str(here / "apps")]
    else:
        cmd += ["open", str(path), "--id", pipeline_id, "--apps", str(here / "apps")]
        say("Opening it in your browser (this window must stay open while it runs)...")
    env = dict(os.environ, STEPOSAURUS_PACKAGE=wheel)
    try:
        return subprocess.call(cmd, env=env)
    except KeyboardInterrupt:
        return 130

if __name__ == "__main__":
    sys.exit(main(sys.argv))
