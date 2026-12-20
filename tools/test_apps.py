"""Installs each app the way its file says, runs its stego:test, checks the results.

    python tools/test_apps.py apps/*.cwl [--system-installs] [--dry-run]

Runs on Windows, macOS and Linux. Needs PyYAML; conda apps need pixi on the
PATH, pip apps need uv. winget and Homebrew installs change the computer, so
they only run with --system-installs (CI passes it; its machines are thrown
away). An app with no install entry for this system is reported as skipped,
not failed: its file says it doesn't run here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
from stego_cwl import CWLError, collect_outputs, command_line  # noqa: E402

SYSTEM = {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")
CACHE = Path(os.environ.get("STEPOSAURUS_HOME", Path.home() / ".steposaurus")) / "downloads"


def for_this_system(way):
    systems = way.get("system", ["windows", "mac", "linux"])
    return SYSTEM in ([systems] if isinstance(systems, str) else systems)


def package_version(tool, name):
    pkgs = (((tool.get("hints") or {}).get("SoftwareRequirement") or {}).get("packages") or {})
    versions = (pkgs.get(name) or {}).get("version") or []
    return versions[0] if versions else None


def download(way):
    """Fetch, check and unpack a download; the folder it was unpacked into."""
    url, sha = way["download"], way["sha256"].lower()
    dest = CACHE / sha[:16]
    if dest.exists():
        return dest
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = CACHE / (sha[:16] + ".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    got = hashlib.sha256(tmp.read_bytes()).hexdigest()
    if got != sha:
        tmp.unlink()
        raise RuntimeError(f"{url}: sha256 is {got}, the file says {sha}")
    unpack = CACHE / (sha[:16] + ".unpack")
    shutil.rmtree(unpack, ignore_errors=True)
    unpack.mkdir()
    name = url.lower().split("?")[0]
    if name.endswith(".zip"):
        zipfile.ZipFile(tmp).extractall(unpack)
    elif name.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar")):
        tarfile.open(tmp).extractall(unpack, filter="data")
    else:
        (unpack / Path(name).name).write_bytes(tmp.read_bytes())
    tmp.unlink()
    unpack.rename(dest)
    return dest


def prefix_for(tool, way, system_installs):
    """What goes before the app's command to run it installed this way, or a skip reason."""
    if "conda" in way:
        spec = way["conda"]
        channel, _, name = spec.rpartition("::")
        version = package_version(tool, name)
        cmd = ["pixi", "exec", "--spec", f"{name}=={version}" if version else name,
               "--channel", "conda-forge"]
        if channel and channel != "conda-forge":
            cmd += ["--channel", channel]
        return cmd + ["--"], None
    if "pip" in way:
        return ["uvx", "--from", way["pip"]], None
    if "download" in way:
        folder = download(way)
        return [], folder  # command is found inside the folder
    if "winget" in way or "brew" in way or "brew-cask" in way:
        if not system_installs:
            return None, "installs system-wide: run with --system-installs (CI does)"
        if "winget" in way:
            subprocess.run(["winget", "install", "--id", way["winget"], "--exact", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"], check=True)
        else:
            cask = ["--cask"] if "brew-cask" in way else []
            subprocess.run(["brew", "install", *cask, way.get("brew") or way["brew-cask"]], check=True)
        return [], None
    if "guided" in way:
        return None, "installed by a person (guided): can't be tested automatically"
    return None, "no install method this tester knows"


def test_app(path: Path, system_installs: bool, dry_run: bool, env_prefix: list | None = None):
    tool = yaml.safe_load(path.read_text(encoding="utf-8"))
    test = tool.get("stego:test")
    if not test:
        return "fail", "no stego:test"
    ways = [w for w in tool.get("stego:install") or [] if for_this_system(w)]
    if not ways:
        return "skip", f"not available on {SYSTEM} (no install entry for it)"
    way = ways[0]

    with tempfile.TemporaryDirectory(prefix="stego-test-") as out:
        out = Path(out)
        try:
            cmd = command_line(tool, test["job"], str(out), tempfile.gettempdir(), path.parent)
        except CWLError as e:
            return "fail", f"can't build the command: {e}"
        if dry_run:
            return "ok", "would run: " + " ".join(cmd)
        if env_prefix is not None:  # already installed (setup.py --check --deep)
            prefix, extra = env_prefix, None
        else:
            prefix, extra = prefix_for(tool, way, system_installs)
        if prefix is None:
            return "skip", extra
        if isinstance(extra, Path):  # a download: run the command from inside it
            exe = way.get("command", cmd[0])
            found = list(extra.rglob(exe)) + list(extra.rglob(exe + ".exe"))
            if not found:
                return "fail", f"{exe} not found in the download"
            cmd = [str(found[0])] + cmd[1:]
        full = prefix + cmd
        print("  $ " + " ".join(full), flush=True)
        r = subprocess.run(full, cwd=out, capture_output=True, text=True)
        if r.returncode != 0:
            tail = (r.stderr or r.stdout).strip().splitlines()[-15:]
            return "fail", f"exited with {r.returncode}:\n    " + "\n    ".join(tail)
        outputs = collect_outputs(tool, test["job"], out)
        missing = [n for n in test.get("expect", []) if not any(Path(f).stat().st_size for f in outputs.get(n, []))]
        if missing:
            return "fail", "made no (or empty) " + ", ".join(missing)
        return "ok", ", ".join(f"{n}: {Path(outputs[n][0]).name}" for n in test.get("expect", []))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("apps", nargs="*", type=Path)
    ap.add_argument("--apps-json", help="the apps as a JSON list (as CI's planner gives them)")
    ap.add_argument("--system-installs", action="store_true", help="allow winget and Homebrew installs")
    ap.add_argument("--dry-run", action="store_true", help="only build each command line")
    a = ap.parse_args()
    if a.apps_json:
        a.apps += [Path(p) for p in json.loads(a.apps_json)]
    failed = 0
    for p in a.apps:
        print(f"{p} ({SYSTEM})", flush=True)
        try:
            status, msg = test_app(p, a.system_installs, a.dry_run)
        except Exception as e:  # an install that broke is a failure of this app, not of the tester
            status, msg = "fail", f"{type(e).__name__}: {e}"
        print(f"  {status.upper()}: {msg}", flush=True)
        failed += status == "fail"
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
