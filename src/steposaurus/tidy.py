"""Keeping what Steposaurus leaves on the computer to a fixed size.

Results grow with the runs (they're what a run is for); nothing else does:

- A run's work folder (every step's in-between files) is deleted when the
  run finishes, after the pictures it made are kept, shrunk, in the run's
  pictures/ folder. A failed or stopped run keeps its work folder for
  finding out what went wrong, but only the latest one anywhere: the one
  before is deleted.
- Installed environments (envs.py) are kept for this version only, the few
  most recently used; uv's download cache is cleared past a size.
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
LONGEST = 1600          # a kept picture's longest side, in pixels
KEEP_ENVS = 4           # environments kept, most recently used first
CACHE_LIMIT = 2 * 1024 ** 3


def home() -> Path:
    from .install import home as steposaurus_home
    return steposaurus_home()


def _testing_real_home() -> bool:
    """Under a test runner with no test home set: never delete anything real."""
    import os
    import sys
    return "unittest" in sys.modules and not os.environ.get("STEPOSAURUS_HOME")


# --- a run's work folder ---------------------------------------------------------

def keep_pictures(folder: Path, tables: list) -> dict[str, str]:
    """Copy the pictures in work/ that these tables name into pictures/, and
    point the tables at the copies. {old path: new path}."""
    work = (folder / "work").resolve()
    moved: dict[str, str] = {}
    for t in tables:
        df = t.df
        for col in df.columns:
            if df[col].dtype != object:
                continue
            for idx, v in df[col].items():
                if not isinstance(v, str) or not v.lower().endswith(PICTURES):
                    continue
                if v not in moved:
                    src = Path(v)
                    try:
                        rel = src.resolve().relative_to(work)
                    except (ValueError, OSError):
                        continue           # not a work file: an input, or already kept
                    if not src.is_file():
                        continue
                    dest = folder / "pictures" / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    _shrunk_copy(src, dest)
                    moved[v] = str(dest)
                df.at[idx, col] = moved[v]
    return moved


def _shrunk_copy(src: Path, dest: Path) -> None:
    try:
        from PIL import Image
        with Image.open(src) as im:
            if max(im.size) > LONGEST:
                im.thumbnail((LONGEST, LONGEST))
                im.save(dest, **({"quality": 85} if dest.suffix.lower() in (".jpg", ".jpeg") else {}))
                return
    except Exception:
        pass   # no Pillow, or not a picture it reads: copied as it is
    shutil.copy2(src, dest)


def finish_work(folder: Path, kept: bool) -> None:
    """Delete the run's work folder; or, for a failed or stopped run, keep it
    and delete the one kept before (so there's only ever one)."""
    work = folder / "work"
    record = home() / "kept-work.json"
    if _testing_real_home():
        kept = True             # leave the record alone; the test's folder is deleted with the test
    if not kept:
        shutil.rmtree(work, ignore_errors=True)
        return
    try:
        before = Path(json.loads(record.read_text(encoding="utf-8"))["work"])
    except (OSError, ValueError, KeyError):
        before = None
    if before and before.resolve() != work.resolve() and before.name == "work":
        shutil.rmtree(before, ignore_errors=True)
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text(json.dumps({"work": str(work)}), encoding="utf-8")


# --- installed environments --------------------------------------------------------

def used(env: Path) -> None:
    """Note that an environment was just used."""
    try:
        (env / "used").write_text(str(time.time()))
    except OSError:
        pass


def tidy_envs(current: Path | None = None, keep: int = KEEP_ENVS) -> list[Path]:
    """Delete environments for other versions of Steposaurus and all but the
    `keep` most recently used; clear uv's cache past CACHE_LIMIT."""
    root = home() / "envs"
    removed = []
    if _testing_real_home():
        return removed
    if root.is_dir():
        from . import __version__
        envs = [e for e in root.iterdir() if e.is_dir() and not e.name.startswith("app-")]
        mine, other = [], []
        for e in envs:
            try:
                version = json.loads((e / "about.json").read_text(encoding="utf-8")).get("version")
            except (OSError, ValueError):
                version = None
            (mine if version == __version__ else other).append(e)
        mine.sort(key=_last_used, reverse=True)
        for e in other + mine[keep:]:
            if current and e.resolve() == current.resolve():
                continue
            shutil.rmtree(e, ignore_errors=True)
            removed.append(e)
    _cap_cache()
    return removed


def _last_used(env: Path) -> float:
    try:
        return float((env / "used").read_text())
    except (OSError, ValueError):
        return env.stat().st_mtime


def _cap_cache() -> None:
    import os
    import subprocess
    cache = Path(os.environ.get("UV_CACHE_DIR") or home() / "cache")
    if not cache.is_dir() or _size(cache, CACHE_LIMIT) <= CACHE_LIMIT:
        return
    uv = os.environ.get("UV") or shutil.which("uv")
    if uv:
        subprocess.run([uv, "cache", "clean", "--cache-dir", str(cache)], capture_output=True, timeout=600)


def _size(path: Path, stop_after: int) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            continue
        if total > stop_after:
            break
    return total
