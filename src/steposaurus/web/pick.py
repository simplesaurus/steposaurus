"""Choosing a file or folder with this computer's own Open dialog, the one
every other program uses: GNOME's or KDE's on Linux, Finder's on a Mac,
Windows' own on Windows.

The dialog runs in a separate process, so the server's thread just waits for
it. None means the person cancelled; NoDialog means no dialog could be shown
(no desktop, say), and the page falls back to its own folder browser.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


class NoDialog(RuntimeError):
    pass


def choose(kind: str, title: str, start: str | None = None, formats: list[str] | None = None) -> str | None:
    """kind: "file", "folder" or "save-folder" (a folder for results)."""
    folder = kind != "file"
    start = _start(start)
    formats = [str(f).lower().lstrip(".") for f in formats or [] if str(f).strip()]
    if sys.platform == "darwin":
        return _mac(folder, title, start, formats)
    if os.name == "nt":
        return _tk(folder, title, start, formats)
    for tool in (_zenity, _kdialog):
        try:
            return tool(folder, title, start, formats)
        except NoDialog:
            continue
    return _tk(folder, title, start, formats)


def _start(start: str | None) -> str:
    p = Path(start).expanduser() if start else Path.home()
    while not p.is_dir() and p != p.parent:
        p = p.parent
    return str(p if p.is_dir() else Path.home())


def _run(cmd: list[str]) -> str | None:
    """The chosen path, None when cancelled."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NoDialog(str(e)) from None
    path = r.stdout.strip()
    if r.returncode == 0 and path:
        return path
    if r.returncode == 1 or (r.returncode == 0 and not path):
        return None                       # cancelled
    raise NoDialog(r.stderr.strip() or f"exit {r.returncode}")


def _zenity(folder, title, start, formats):
    if not shutil.which("zenity") or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise NoDialog("no zenity")
    cmd = ["zenity", "--file-selection", f"--title={title}", f"--filename={start.rstrip('/')}/"]
    if folder:
        cmd.append("--directory")
    elif formats:
        cmd.append("--file-filter=" + " ".join(f"*.{f} *.{f.upper()}" for f in formats))
        cmd.append("--file-filter=All files | *")
    return _run(cmd)


def _kdialog(folder, title, start, formats):
    if not shutil.which("kdialog") or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise NoDialog("no kdialog")
    if folder:
        return _run(["kdialog", "--title", title, "--getexistingdirectory", start])
    pattern = " ".join(f"*.{f}" for f in formats) or "*"
    return _run(["kdialog", "--title", title, "--getopenfilename", start, pattern])


def _mac(folder, title, start, formats):
    def q(s: str) -> str:
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if folder:
        what = f"choose folder with prompt {q(title)} default location POSIX file {q(start)}"
    else:
        kinds = f" of type {{{', '.join(q(f) for f in formats)}}}" if formats else ""
        what = f"choose file with prompt {q(title)}{kinds} default location POSIX file {q(start)}"
    script = f"try\nPOSIX path of ({what})\non error number -128\nreturn \"\"\nend try"
    return _run(["osascript", "-e", 'tell application "System Events" to activate', "-e", script])


_TK = r"""
import sys, tkinter as tk
from tkinter import filedialog
folder, title, start = sys.argv[1] == "1", sys.argv[2], sys.argv[3]
formats = [f for f in sys.argv[4].split(",") if f]
try:
    root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True); root.update()
except Exception as e:           # no display: not the same as cancelling
    print(e, file=sys.stderr); sys.exit(3)
if folder:
    path = filedialog.askdirectory(parent=root, title=title, initialdir=start, mustexist=True)
else:
    types = [("Files", " ".join("*." + f for f in formats))] if formats else []
    path = filedialog.askopenfilename(parent=root, title=title, initialdir=start,
                                      filetypes=types + [("All files", "*.*")])
print(path or "")
"""


def _tk(folder, title, start, formats):
    try:
        import tkinter  # noqa: F401  (is there a Tk at all?)
    except ImportError:
        raise NoDialog("no tkinter") from None
    return _run([sys.executable, "-c", _TK, "1" if folder else "0", title, start, ",".join(formats)])
