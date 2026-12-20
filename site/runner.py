"""steposaurus runner: finds the pipeline file a copy line came from, and runs it.

Started by run.sh / run.ps1 as `runner.py <pipeline-id>`. The pipeline's .md
file has its id in its copy line, so the file holding the id is the one the
person copied from. Finding it asks nothing: likely folders first, then the
rest of the home folder, then other drives.

Only the standard library: this runs on a fresh uv-managed Python.
"""

from __future__ import annotations

import os
import re
import stat
import string
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

VERSION = "0.1.0"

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
    # Copies of the same pipeline: the one changed last.
    found = sorted(set(search.found), key=lambda p: p.stat().st_mtime, reverse=True)
    if len(found) > 1:
        say(f"Found {len(found)} copies of this pipeline; using the newest. The others:")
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
    say("")
    say(f"Pipeline: {pipeline.title}")
    say(f"Sections: {len(pipeline.sections)}, code blocks: {pipeline.code_blocks}")
    for s in pipeline.sections:
        say(f"  - {s}")
    say("")
    say("(Running steps isn't written yet: this version only finds and reads the file.)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
