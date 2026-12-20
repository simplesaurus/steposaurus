# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Installs every app a pack's files describe, for someone working on the pack.

    uv run tools/setup.py [PACK_FOLDER] [--yes] [--dry-run]

Reads apps/*.cwl and, for this computer:
- conda and pip packages go in one environment, written as pixi.toml (and
  pixi.lock) in the pack folder, pinned to the versions the app files give.
  `pixi shell` then opens a terminal with all of them, and editors can use its
  Python. pixi itself is downloaded into ~/.steposaurus/bin if it isn't
  installed, and checked against the checksums below;
- downloads are fetched, checked against their sha256 and unpacked into
  ~/.steposaurus/downloads;
- winget and Homebrew installs change the whole computer, so each is asked
  about first (or done without asking with --yes);
- guided installs are listed with their instructions, for a person to do.
Then it checks each app runs, with its stego:find version command.
Run it again after the app files change: it brings the environment up to date.

    uv run tools/setup.py [PACK_FOLDER] --check [--deep]

Checks a computer is set up as the app files say, changing nothing: the
environment matches the app files, each app is installed, and at the version
pinned; with --deep, each app's own stego:test runs and makes its outputs.
Exits with 1 if anything is wrong, so it can run in CI or at login.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_apps import SYSTEM, download, for_this_system, package_version, test_app  # noqa: E402

HOME = Path(os.environ.get("STEPOSAURUS_HOME", Path.home() / ".steposaurus"))
PIXI_VERSION = "0.87.0"
PIXI_SHA256 = {
    "x86_64-unknown-linux-musl": "8b101f60fcd7a3792e5788f92477f9e5d77ab7aa57f30ab25e244fbf7bac6aa7",
    "aarch64-unknown-linux-musl": "d30d089b12d00802d01cb5c87a5a74b2259feee045b4fef75956249910c08f34",
    "x86_64-apple-darwin": "e1c337222f6f89d53a49ac68c06588c399e83480369689393cf5209f857b1672",
    "aarch64-apple-darwin": "7883851c1e442d13745b3a1c83c18a760869e55519e6e85177c359faf48d29f1",
    "x86_64-pc-windows-msvc": "1228849939ff63824c5747942f3b18afa6d8daca3803eab22e34f7e9a0587420",
    "aarch64-pc-windows-msvc": "ebfac7275d5676497457d01de3726b0563da100b06e42e9019d6864dabe45a40",
}
# conda platforms for each system, in pixi.toml
PLATFORMS = {"linux": ["linux-64", "linux-aarch64"], "mac": ["osx-64", "osx-arm64"], "windows": ["win-64"]}


def pixi_exe() -> str:
    found = shutil.which("pixi")
    if found:
        return found
    exe = HOME / "bin" / ("pixi.exe" if SYSTEM == "windows" else "pixi")
    if exe.exists():
        return str(exe)
    arch = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    target = {"linux": f"{arch}-unknown-linux-musl", "mac": f"{arch}-apple-darwin",
              "windows": f"{arch}-pc-windows-msvc"}[SYSTEM]
    ext = "zip" if SYSTEM == "windows" else "tar.gz"
    url = f"https://github.com/prefix-dev/pixi/releases/download/v{PIXI_VERSION}/pixi-{target}.{ext}"
    print(f"Getting pixi {PIXI_VERSION} (installs conda packages; no admin rights needed)...", flush=True)
    with urllib.request.urlopen(url) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != PIXI_SHA256[target]:
        raise SystemExit(f"pixi download from {url} doesn't match its checksum: not using it")
    exe.parent.mkdir(parents=True, exist_ok=True)
    archive = exe.parent / f"pixi.{ext}"
    archive.write_bytes(data)
    if ext == "zip":
        zipfile.ZipFile(archive).extract("pixi.exe", exe.parent)
    else:
        with tarfile.open(archive) as t:
            t.extract("pixi", exe.parent, filter="data")
    archive.unlink()
    exe.chmod(0o755)
    return str(exe)


def plan(pack: Path):
    """What to install: the pixi manifest's parts, and everything else."""
    conda, pypi, channels = {}, {}, ["conda-forge"]
    other, notes, checks = [], [], []
    for f in sorted((pack / "apps").glob("*.cwl")):
        tool = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        name = tool.get("label") or f.stem
        ways = [w for w in tool.get("stego:install") or []]
        here = [w for w in ways if for_this_system(w)]
        if not here:
            notes.append(f"{f.stem}: not available on {SYSTEM}")
            continue
        version_cmd = (tool.get("stego:find") or {}).get("version")
        if version_cmd:
            checks.append((f.stem, version_cmd))
        # conda entries go in the environment for every system they list, so the
        # pixi.lock written here works for colleagues on other systems too.
        for w in ways:
            if "conda" in w:
                channel, _, pkg = w["conda"].rpartition("::")
                if channel and channel not in channels:
                    channels.append(channel)
                version = package_version(tool, pkg)
                systems = w.get("system", list(PLATFORMS))
                systems = [systems] if isinstance(systems, str) else systems
                spec = f"=={version}" if version else "*"
                for s in systems:
                    for p in PLATFORMS[s]:
                        conda.setdefault(p, {})[pkg] = spec
            elif "pip" in w and w is here[0]:
                req = w["pip"]
                for op in ("==", ">=", "<=", "~=", "!="):
                    if op in req:
                        pkg, _, ver = req.partition(op)
                        pypi[pkg.strip()] = op + ver.strip()
                        break
                else:
                    pypi[req.strip()] = "*"
        first = here[0]
        if "conda" not in first and "pip" not in first:
            other.append((f.stem, name, first))
    return conda, pypi, channels, other, notes, checks


def manifest(pack: Path, conda, pypi, channels) -> str:
    platforms = sorted(conda) or PLATFORMS[SYSTEM]
    lines = [
        "# Made by Steposaurus's tools/setup.py from apps/*.cwl. Don't edit:",
        "# change the app files and run setup again.",
        "[workspace]",
        f'name = "{pack.resolve().name}"',
        "channels = [" + ", ".join(f'"{c}"' for c in channels) + "]",
        "platforms = [" + ", ".join(f'"{p}"' for p in platforms) + "]",
        "",
        "[dependencies]",
    ]
    if pypi:
        lines.append('python = "3.12.*"')
    for p in platforms:
        deps = conda.get(p) or {}
        if deps:
            lines += ["", f"[target.{p}.dependencies]"] + [f'{k} = "{v}"' for k, v in sorted(deps.items())]
    if pypi:
        lines += ["", "[pypi-dependencies]"] + [f'{k} = "{v}"' for k, v in sorted(pypi.items())]
    return "\n".join(lines) + "\n"


def pinned_version(tool, way):
    if "conda" in way:
        return package_version(tool, way["conda"].rpartition("::")[2])
    if "pip" in way and "==" in way["pip"]:
        return way["pip"].split("==", 1)[1].strip()
    return way.get("version")


def check(pack: Path, deep: bool) -> int:
    """Report whether this computer is set up as the app files say."""
    conda, pypi, channels, other, notes, checks = plan(pack)
    bad = 0
    print(f"Checking {pack.resolve().name} on {SYSTEM}\n")
    env = conda or pypi
    manifest_path = pack / "pixi.toml"
    if env:
        want = manifest(pack, conda, pypi, channels)
        if not manifest_path.exists():
            print("  FAIL environment: not set up (run setup)")
            return 1
        if manifest_path.read_text(encoding="utf-8") != want:
            print("  FAIL environment: older than the app files (run setup again)")
            bad += 1
        else:
            print("  OK   environment: matches the app files")
    pixi = None
    if env:
        pixi = shutil.which("pixi") or str(HOME / "bin" / ("pixi.exe" if SYSTEM == "windows" else "pixi"))
    for f in sorted((pack / "apps").glob("*.cwl")):
        tool = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
        here = [w for w in tool.get("stego:install") or [] if for_this_system(w)]
        if not here:
            print(f"  --   {f.stem}: not available on {SYSTEM}")
            continue
        way = here[0]
        cmd = (tool.get("stego:find") or {}).get("version")
        if not cmd:
            print(f"  ??   {f.stem}: its file gives no stego:find version command, so it can't be checked")
            continue
        in_env = "conda" in way or "pip" in way
        run = ([pixi, "run", "--manifest-path", str(manifest_path)] if in_env else []) + list(cmd)
        try:
            r = subprocess.run(run, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            r = None
        if r is None or r.returncode != 0:
            print(f"  FAIL {f.stem}: not installed" + (f" ({way['guided']})" if "guided" in way else ""))
            bad += 1
            continue
        said = (r.stdout + r.stderr).strip()
        want_v = pinned_version(tool, way)
        if want_v and want_v not in said:
            print(f"  FAIL {f.stem}: says {said.splitlines()[0]!r}, the files pin {want_v}")
            bad += 1
            continue
        status = "OK  "
        detail = said.splitlines()[0] if said else "runs"
        if deep:
            if in_env:
                os.environ["PATH"] = str(Path(pixi).parent) + os.pathsep + os.environ["PATH"]
            result, msg = test_app(f, system_installs=False, dry_run=False, env_prefix=[pixi, "run", "--manifest-path", str(manifest_path.resolve())] if in_env else [])
            if result != "ok":
                status, detail = "FAIL", f"its test: {msg}"
                bad += 1
        print(f"  {status} {f.stem}: {detail}")
    print("\nAll set up." if not bad else f"\n{bad} problem(s): run setup to fix them.")
    return 1 if bad else 0


def ask(question: str, yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        print(f"  {question} (skipped: run with --yes to allow it without asking)")
        return False
    return input(f"  {question} [y/N] ").strip().lower() in ("y", "yes")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pack", nargs="?", type=Path, default=Path("."))
    ap.add_argument("--yes", action="store_true", help="install system-wide apps without asking")
    ap.add_argument("--dry-run", action="store_true", help="show what would be installed, change nothing")
    ap.add_argument("--check", action="store_true", help="check this computer is set up; change nothing")
    ap.add_argument("--deep", action="store_true", help="with --check: also run each app's test")
    a = ap.parse_args()
    pack = a.pack
    if a.check:
        return check(pack, a.deep)

    conda, pypi, channels, other, notes, checks = plan(pack)
    text = manifest(pack, conda, pypi, channels)
    print(f"Setting up {pack.resolve().name} on {SYSTEM}\n")
    for n in notes:
        print(f"  - {n}")
    if a.dry_run:
        print("\npixi.toml would be:\n\n" + text)
        for stem, name, way in other:
            print(f"{stem}: {way}")
        return 0

    problems = 0
    if conda or pypi:
        (pack / "pixi.toml").write_text(text, encoding="utf-8")
        pixi = pixi_exe()
        print("Installing the conda and pip packages (pixi install)...", flush=True)
        if subprocess.run([pixi, "install", "--manifest-path", str(pack / "pixi.toml")]).returncode != 0:
            print("  pixi couldn't install the environment (see above).")
            problems += 1

    guided = []
    for stem, name, way in other:
        if "download" in way:
            folder = download(way)
            print(f"{stem}: downloaded into {folder}")
        elif "winget" in way or "brew" in way or "brew-cask" in way:
            if "winget" in way:
                cmd = ["winget", "install", "--id", way["winget"], "--exact", "--silent",
                       "--accept-package-agreements", "--accept-source-agreements"]
            else:
                cmd = ["brew", "install"] + (["--cask"] if "brew-cask" in way else []) + [way.get("brew") or way["brew-cask"]]
            if ask(f"{name}: install it for the whole computer ({' '.join(cmd)})?", a.yes):
                problems += subprocess.run(cmd).returncode != 0
        elif "guided" in way:
            guided.append((name, way))

    if checks:
        print("\nChecking each app runs:")
        pixi = pixi_exe() if (conda or pypi) else None
        for stem, cmd in checks:
            run = ([pixi, "run", "--manifest-path", str(pack / "pixi.toml")] if pixi else []) + list(cmd)
            r = subprocess.run(run, capture_output=True, text=True)
            first = ((r.stdout or r.stderr).strip().splitlines() or [""])[0]
            print(f"  {'OK  ' if r.returncode == 0 else 'FAIL'} {stem}: {first}")
            problems += r.returncode != 0

    if guided:
        print("\nTo do by hand (these need a licence or admin rights):")
        for name, way in guided:
            print(f"  - {name}: {way['guided']}" + (f" ({way['url']})" if way.get("url") else ""))

    if conda or pypi:
        print("\nDone. `pixi shell` in this folder opens a terminal with everything;"
              " in an editor, use the Python in .pixi/envs/default.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
