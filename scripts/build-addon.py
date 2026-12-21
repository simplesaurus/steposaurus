"""Build the Simplesaurus add-on (addon/) into build/addon/: a folder to
install with Settings → Add-ons → Install from a folder…, and its .zip for a
release.

    uv run python scripts/build-addon.py

The add-on runs Steposaurus's own Python, compiled to WebAssembly by
Pyodide, in Simplesaurus's sandbox with no network. So everything it needs
goes in the folder: Pyodide, the Pyodide builds of numpy, pandas and the
rest, the pure-Python packages at the versions uv.lock pins, Steposaurus
itself, and the app files. Every download is checked against a hash: the
npm registry's for Pyodide, pyodide-lock.json's for its packages, and
uv.lock's for the others.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tomllib
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "addon"
FOLDER = OUT / "steposaurus"
CACHE = ROOT / "build" / "addon-downloads"

PYODIDE = "314.0.8"
PYODIDE_TARBALL = f"https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz"
PYODIDE_SHA512 = "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ=="
PYODIDE_CDN = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/"
# What Pyodide itself must run, from its npm package.
PYODIDE_FILES = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "package.json", "README.md"]
# Built for WebAssembly by Pyodide (main.mjs loads these), with what they need.
PYODIDE_PACKAGES = ["micropip", "numpy", "pandas", "pyyaml", "pillow"]
# Pure Python, from PyPI at uv.lock's versions.
PURE = ["pint", "flexcache", "flexparser", "platformdirs", "typing-extensions", "openpyxl", "et-xmlfile", "segno"]
ADDON_FILES = ["addon.json", "main.mjs", "panel.html", "skill.md", "sdk.mjs", "bin/steposaurus"]


def fetch(url: str, check) -> bytes:
    """The bytes at url (kept in build/addon-downloads), once `check` passes."""
    CACHE.mkdir(parents=True, exist_ok=True)
    kept = CACHE / hashlib.sha256(url.encode()).hexdigest()[:24]
    data = kept.read_bytes() if kept.exists() else urllib.request.urlopen(url, timeout=120).read()
    if not check(data):
        kept.unlink(missing_ok=True)
        raise SystemExit(f"{url}: its hash isn't the one expected")
    kept.write_bytes(data)
    return data


def sha256(want: str):
    return lambda data: hashlib.sha256(data).hexdigest() == want


def pyodide(dest: Path) -> None:
    data = fetch(PYODIDE_TARBALL, lambda d: base64.b64encode(hashlib.sha512(d).digest()).decode() == PYODIDE_SHA512)
    dest.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        for name in PYODIDE_FILES:
            (dest / name).write_bytes(tar.extractfile(f"package/{name}").read())
    lock = json.loads((dest / "pyodide-lock.json").read_text())["packages"]
    wanted, todo = set(), list(PYODIDE_PACKAGES)
    while todo:
        name = todo.pop()
        if name in wanted:
            continue
        wanted.add(name)
        todo += lock[name].get("depends", [])
    for name in sorted(wanted):
        p = lock[name]
        (dest / p["file_name"]).write_bytes(fetch(PYODIDE_CDN + p["file_name"], sha256(p["sha256"])))
    (dest / "NOTICE.txt").write_text(
        f"Pyodide {PYODIDE}, under the Mozilla Public License 2.0: its source is at\n"
        "https://github.com/pyodide/pyodide. Each package's wheel here holds its own licence.\n")
    print(f"Pyodide {PYODIDE} with {', '.join(sorted(wanted))}")


def pure_wheels(dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    lock = {p["name"]: p for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}
    for name in PURE:
        wheel = next(w for w in lock[name]["wheels"] if w["url"].endswith("-none-any.whl"))
        (dest / wheel["url"].rsplit("/", 1)[1]).write_bytes(fetch(wheel["url"], sha256(wheel["hash"].removeprefix("sha256:"))))
    print("packages:", ", ".join(f"{n} {lock[n]['version']}" for n in PURE))


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    for f in ADDON_FILES:
        (FOLDER / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "addon" / f, FOLDER / f)
    shutil.copy2(ROOT / "LICENSE", FOLDER / "LICENSE")
    (FOLDER / "apps").mkdir()
    for f in (ROOT / "apps").glob("*.cwl"):
        shutil.copy2(f, FOLDER / "apps" / f.name)
    pyodide(FOLDER / "pyodide")
    pure_wheels(FOLDER / "wheels")
    subprocess.run(["uv", "build", "-q", "--wheel", "-o", str(FOLDER / "wheels")], cwd=ROOT, check=True)

    version = json.loads((FOLDER / "addon.json").read_text())["version"]
    zipped = OUT / f"steposaurus-addon-{version}.zip"
    with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(FOLDER.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(OUT).as_posix())
    size = sum(f.stat().st_size for f in FOLDER.rglob("*") if f.is_file())
    print(f"{FOLDER} ({size / 1e6:.0f} MB)")
    print(f"{zipped} ({zipped.stat().st_size / 1e6:.0f} MB), sha256 {hashlib.sha256(zipped.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
