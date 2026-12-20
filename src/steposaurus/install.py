"""Getting an app ready to run, the way its file says.

conda packages run through pixi (fetched into ~/.steposaurus/bin and checked
against pinned checksums if it isn't installed), pip packages through uvx,
downloads are fetched, checked and unpacked. Installs that change the whole
computer (winget, Homebrew) and guided ones are never done during a run: the
app must already be there (`setup` does them, asking first), or the run
stops before it starts, saying what's needed.
"""

from __future__ import annotations

import hashlib
import os
import platform
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

SYSTEM = {"Windows": "windows", "Darwin": "mac"}.get(platform.system(), "linux")
PIXI_VERSION = "0.87.0"
PIXI_SHA256 = {
    "x86_64-unknown-linux-musl": "8b101f60fcd7a3792e5788f92477f9e5d77ab7aa57f30ab25e244fbf7bac6aa7",
    "aarch64-unknown-linux-musl": "d30d089b12d00802d01cb5c87a5a74b2259feee045b4fef75956249910c08f34",
    "x86_64-apple-darwin": "e1c337222f6f89d53a49ac68c06588c399e83480369689393cf5209f857b1672",
    "aarch64-apple-darwin": "7883851c1e442d13745b3a1c83c18a760869e55519e6e85177c359faf48d29f1",
    "x86_64-pc-windows-msvc": "1228849939ff63824c5747942f3b18afa6d8daca3803eab22e34f7e9a0587420",
    "aarch64-pc-windows-msvc": "ebfac7275d5676497457d01de3726b0563da100b06e42e9019d6864dabe45a40",
}


class InstallNeeded(RuntimeError):
    """An app isn't available and can't be installed during a run."""


@dataclass
class Launcher:
    prefix: list[str]               # goes before the app's command
    folder: Path | None = None      # a download's folder, where the command is found


def home() -> Path:
    return Path(os.environ.get("STEPOSAURUS_HOME") or Path.home() / ".steposaurus")


def for_this_system(way: dict) -> bool:
    systems = way.get("system", ["windows", "mac", "linux"])
    return SYSTEM in ([systems] if isinstance(systems, str) else systems)


def package_version(tool: dict, name: str):
    pkgs = (((tool.get("hints") or {}).get("SoftwareRequirement") or {}).get("packages") or {})
    versions = (pkgs.get(name) or {}).get("version") or []
    return versions[0] if versions else None


def launcher(tool: dict, label: str = "") -> Launcher:
    """How to run this app here; raises InstallNeeded if it can't be."""
    name = label or tool.get("label") or "this app"
    ways = [w for w in tool.get("stego:install") or [] if for_this_system(w)]
    if not ways:
        raise InstallNeeded(f"{name} isn't available on {SYSTEM}")
    way = ways[0]
    if "conda" in way:
        channel, _, pkg = way["conda"].rpartition("::")
        version = package_version(tool, pkg)
        cmd = [pixi(), "exec", "--spec", f"{pkg}=={version}" if version else pkg, "--channel", "conda-forge"]
        if channel and channel != "conda-forge":
            cmd += ["--channel", channel]
        return Launcher(cmd + ["--"])
    if "pip" in way:
        uvx = shutil.which("uvx") or shutil.which("uv")
        if not uvx:
            raise InstallNeeded(f"{name} needs uv, which Steposaurus's copy line sets up")
        return Launcher(([uvx] if uvx.endswith(("uvx", "uvx.exe")) else [uvx, "tool", "run"]) + ["--from", way["pip"]])
    if "download" in way:
        return Launcher([], download(way))
    # winget, Homebrew, guided: only if it's already installed.
    version_cmd = (tool.get("stego:find") or {}).get("version")
    if version_cmd and shutil.which(version_cmd[0]):
        return Launcher([])
    how = way.get("guided") or "run setup to install it"
    raise InstallNeeded(f"{name} isn't installed: {how}")


def pixi() -> str:
    found = shutil.which("pixi")
    if found:
        return found
    exe = home() / "bin" / ("pixi.exe" if SYSTEM == "windows" else "pixi")
    if exe.exists():
        return str(exe)
    arch = "aarch64" if platform.machine().lower() in ("arm64", "aarch64") else "x86_64"
    target = {"linux": f"{arch}-unknown-linux-musl", "mac": f"{arch}-apple-darwin",
              "windows": f"{arch}-pc-windows-msvc"}[SYSTEM]
    ext = "zip" if SYSTEM == "windows" else "tar.gz"
    url = f"https://github.com/prefix-dev/pixi/releases/download/v{PIXI_VERSION}/pixi-{target}.{ext}"
    with urllib.request.urlopen(url) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != PIXI_SHA256[target]:
        raise InstallNeeded(f"the pixi download from {url} doesn't match its checksum, so it wasn't used")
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


def download(way: dict) -> Path:
    url, sha = way["download"], str(way["sha256"]).lower()
    cache = home() / "downloads"
    dest = cache / sha[:16]
    if dest.exists():
        return dest
    cache.mkdir(parents=True, exist_ok=True)
    tmp = cache / (sha[:16] + ".part")
    with urllib.request.urlopen(url) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    if hashlib.sha256(tmp.read_bytes()).hexdigest() != sha:
        tmp.unlink()
        raise InstallNeeded(f"the download from {url} doesn't match its checksum, so it wasn't used")
    unpack = cache / (sha[:16] + ".unpack")
    shutil.rmtree(unpack, ignore_errors=True)
    unpack.mkdir()
    lower = url.lower().split("?")[0]
    if lower.endswith(".zip"):
        zipfile.ZipFile(tmp).extractall(unpack)
    elif lower.endswith((".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar")):
        with tarfile.open(tmp) as t:
            t.extractall(unpack, filter="data")
    else:
        shutil.copy(tmp, unpack / Path(lower).name)
    tmp.unlink()
    unpack.rename(dest)
    return dest


def run(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
