"""The Python a run uses: this one, if it has what the pipeline's actions need,
else one made for that set of optional groups in ~/.steposaurus/envs.

Versions are pinned by constraints.txt (exported from uv.lock), so the same
pipeline installs the same packages next year. Nothing outside the
.steposaurus folder is changed, and no administrator rights are needed.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import importlib.util
import os
import re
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
    """What this pipeline needs installed: the optional groups its actions
    use, then the packages its Python blocks name (`# packages:`)."""
    from .pyblock import read_block
    actions = built_in()
    groups = {actions[b.data["action"]].needs for b in p.steps
              if "action" in b.data and b.data["action"] in actions}
    packages = {pkg for b in p.steps if "python" in b.data for pkg in read_block(str(b.data["python"])).packages}
    return sorted(g for g in groups if g) + sorted(packages)


def split(wanted) -> tuple[list[str], list[str]]:
    """(optional groups, other packages)."""
    groups = [g for g in wanted if g in NEEDS]
    return groups, [w for w in wanted if w not in NEEDS]


def _dist(spec: str) -> str:
    return re.split(r"[\[<>=!~ ]", spec, 1)[0]


def _have(spec: str) -> bool:
    try:
        installed = importlib.metadata.version(_dist(spec))
    except importlib.metadata.PackageNotFoundError:
        return False
    pinned = re.search(r"==\s*([^,\s]+)", spec)
    return not pinned or pinned.group(1) == installed


def has_all(wanted) -> bool:
    groups, packages = split(wanted)
    return all(importlib.util.find_spec(m) for g in groups for m in NEEDS.get(g, ())) and all(map(_have, packages))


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
    if (env / "ready").exists() and python_in(env).exists():   # the marker alone isn't enough
        from .tidy import used
        used(env)
        return python_in(env)
    return None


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
    groups, packages = split(groups)
    for spec in packages:
        rows.append({"name": _dist(spec), "version": _version(_dist(spec)) or spec[len(_dist(spec)):].strip(" =") or "latest",
                     "source": "PyPI (named in the pipeline)", "status": "Installed" if installed else "Will be installed"})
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
    final = env_dir(groups)
    env = final.with_name(final.name + ".making")    # made aside, then moved into place whole
    uv = os.environ.get("UV") or shutil.which("uv") or str(home() / "bin" / ("uv.exe" if os.name == "nt" else "uv"))
    source = package_source()
    shutil.rmtree(env, ignore_errors=True)
    shutil.rmtree(final, ignore_errors=True)
    env.parent.mkdir(parents=True, exist_ok=True)
    groups, packages = split(groups)
    extras = f"[{','.join(groups)}]" if groups else ""
    if str(source).startswith(("http://", "https://", "git+")):
        spec = f"steposaurus{extras} @ {source}"
    elif Path(source).exists():
        spec = f"steposaurus{extras} @ {Path(source).resolve().as_uri()}"
    else:
        spec = f"steposaurus{extras}=={__version__}"
    # The real Python, not a virtual environment's (the runner's is deleted when a new version comes).
    base = getattr(sys, "_base_executable", None) or sys.executable
    steps = ([uv, "venv", "--quiet", "--relocatable", "--python", base, str(env)],
             [uv, "pip", "install", "--python", str(python_in(env)), "--only-binary", ":all:",
              "--constraint", str(CONSTRAINTS), spec, *packages])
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
    (env / "about.json").write_text(json.dumps({"version": __version__, "wants": sorted(groups) + packages}))
    (env / "ready").write_text("")
    env.rename(final)
    from .tidy import tidy_envs, used
    used(final)
    tidy_envs(current=final)
    return python_in(final)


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
