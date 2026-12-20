"""The Python a run uses: this one, if it has what the pipeline's actions need,
else one made for that set of optional groups in ~/.steposaurus/envs.

Versions are pinned by constraints.txt (exported from uv.lock), so the same
pipeline installs the same packages next year. Nothing outside the
.steposaurus folder is changed, and no administrator rights are needed.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

from . import __version__
from .actions import NEEDS, built_in
from .install import home

HERE = Path(__file__).resolve().parent
CONSTRAINTS = HERE / "constraints.txt"
# Which distribution each module is, for showing versions.
DISTRIBUTIONS = {"scipy": "scipy", "skimage": "scikit-image", "tifffile": "tifffile", "PIL": "pillow",
                 "rawpy": "rawpy", "exifread": "exifread", "matplotlib": "matplotlib"}
CORE = ("pandas", "pint", "pyyaml", "openpyxl", "numpy")


class EnvError(RuntimeError):
    """The software couldn't be set up, in words for the person."""


def needs(p) -> list[str]:
    """The optional groups this pipeline's actions use."""
    actions = built_in()
    groups = {actions[b.data["action"]].needs for b in p.steps
              if "action" in b.data and b.data["action"] in actions}
    return sorted(g for g in groups if g)


def has_all(groups) -> bool:
    return all(importlib.util.find_spec(m) for g in groups for m in NEEDS.get(g, ()))


def env_dir(groups) -> Path:
    key = f"{__version__}|{sys.version_info[:2]}|{','.join(sorted(groups))}|{_digest(CONSTRAINTS)}"
    return home() / "envs" / hashlib.sha256(key.encode()).hexdigest()[:16]


def python_in(env: Path) -> Path:
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def ready(groups) -> Path | None:
    """The Python to run with, if nothing needs installing."""
    if has_all(groups):
        return Path(sys.executable)
    env = env_dir(groups)
    return python_in(env) if (env / "ready").exists() else None


def software(groups) -> list[dict]:
    """What the run uses, for the page: name, version, source, status."""
    rows = [{"name": "Python", "version": sys.version.split()[0], "source": "python-build-standalone",
             "status": "Installed"},
            {"name": "steposaurus", "version": __version__, "source": "Simplesaurus", "status": "Installed"}]
    for d in CORE:
        rows.append({"name": d, "version": _version(d), "source": "PyPI", "status": "Installed"})
    pinned = _pins()
    installed = ready(groups) is not None
    seen = set()
    for g in groups:
        for m in NEEDS.get(g, ()):
            d = DISTRIBUTIONS.get(m, m)
            if d in seen:
                continue
            seen.add(d)
            rows.append({"name": d, "version": _version(d) or pinned.get(d, ""), "source": "PyPI",
                         "status": "Installed" if installed else "Will be installed"})
    return rows


def make(groups, say: Callable[[str], None] = lambda s: None) -> Path:
    """Make (or reuse) the environment for these groups; its Python."""
    found = ready(groups)
    if found:
        return found
    env = env_dir(groups)
    uv = os.environ.get("UV") or shutil.which("uv") or str(home() / "bin" / ("uv.exe" if os.name == "nt" else "uv"))
    source = package_source()
    shutil.rmtree(env, ignore_errors=True)
    env.parent.mkdir(parents=True, exist_ok=True)
    extras = f"[{','.join(groups)}]" if groups else ""
    if str(source).startswith(("http://", "https://", "git+")):
        spec = f"steposaurus{extras} @ {source}"
    elif Path(source).exists():
        spec = f"steposaurus{extras} @ {Path(source).resolve().as_uri()}"
    else:
        spec = f"steposaurus{extras}=={__version__}"
    steps = ([uv, "venv", "--quiet", "--python", sys.executable, str(env)],
             [uv, "pip", "install", "--python", str(python_in(env)), "--only-binary", ":all:",
              "--constraint", str(CONSTRAINTS), spec])
    for cmd in steps:
        pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              text=True, encoding="utf-8", errors="replace")
        lines = []
        for line in pr.stdout:
            lines.append(line.rstrip())
            if line.strip():
                say(line.strip()[:120])
        if pr.wait():
            raise EnvError("The software couldn't be installed. Is this computer connected to the internet?\n"
                           + "\n".join(lines[-12:]))
    (env / "ready").write_text("")
    return python_in(env)


def package_source() -> str:
    """Where to install steposaurus from: STEPOSAURUS_PACKAGE (a wheel, a
    folder or an address), else the folder this copy was installed from."""
    given = os.environ.get("STEPOSAURUS_PACKAGE")
    if given:
        return given
    folder = HERE.parent.parent
    if (folder / "pyproject.toml").is_file():
        return str(folder)
    try:
        direct = importlib.metadata.distribution("steposaurus").read_text("direct_url.json")
    except importlib.metadata.PackageNotFoundError:
        direct = None
    if direct:
        import json
        url = json.loads(direct).get("url", "")
        if url.startswith("file://"):
            from urllib.parse import unquote, urlparse
            return unquote(urlparse(url).path.lstrip("/") if os.name == "nt" else urlparse(url).path)
        if url:
            return url
    return "steposaurus"


def _version(dist: str) -> str:
    try:
        return importlib.metadata.version(dist)
    except importlib.metadata.PackageNotFoundError:
        return ""


def _pins() -> dict:
    out = {}
    for line in CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith(("#", " ")):
            name, _, version = line.partition("==")
            out[name.strip().lower()] = version.split(";")[0].strip()
    return out


def _digest(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()[:12] if f.exists() else ""
