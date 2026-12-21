"""Packs a pipeline names: app files and Python actions kept in a git
repository, fetched the first time a pipeline needs them.

    ```packs
    - git: https://github.com/example/lab-pack
      ref: v1.2
    - git: https://git.example.com/me/private-pack
      ref: 3f2c1a9
      token: pack_token        # a secret input, for a private repository
    ```

Each pack is pinned to a `ref` (a tag or commit), so the pipeline runs the
same code next year. A pack is downloaded as an archive over HTTPS, so the
computer needs no git: from GitHub (public, or with a token), or from a
GitLab server's API. If that fails and git is installed, git fetches it,
with the person's own credentials (an SSH key or a credential helper).

Packs are kept in ~/.steposaurus/packs/<host>/<path>/<ref>, so once fetched
they work offline. A pack's actions are in its `apps/` folder (or at its
top, when it has no `apps/`).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .secrets_store import home

MARK = ".steposaurus-pack.json"
REF = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")
PART = re.compile(r"^[A-Za-z0-9._~-]+$")      # one part of a repository's path


class PackError(Exception):
    """Why a pack couldn't be had, in words for the person running the pipeline."""


@dataclass
class Pack:
    git: str
    ref: str
    token: str = ""        # the name of a secret input, for a private repository

    @property
    def host(self) -> str:
        return urllib.parse.urlsplit(self.git).hostname or ""

    @property
    def repo(self) -> str:
        """owner/name (or group/subgroup/name), without .git."""
        return urllib.parse.urlsplit(self.git).path.strip("/").removesuffix(".git")

    @property
    def folder(self) -> Path:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", self.ref)
        parts = [self.host, *self.repo.split("/"), safe]
        # The folder is replaced when a pack is fetched, so it must never be
        # one outside the packs folder (`problems` says so first).
        if not all(PART.match(x) and x.strip(".") for x in parts):
            raise PackError(f"{self.git} at {self.ref} isn't a pack's address")
        return (home() / "packs").joinpath(*parts)

    @property
    def kept(self) -> dict:
        """What was fetched into its folder, if that was this pack ({} if not)."""
        try:
            info = json.loads((self.folder / MARK).read_text())
        except (OSError, ValueError):
            return {}
        return info if isinstance(info, dict) and (info.get("git"), info.get("ref")) == (self.git, self.ref) else {}

    @property
    def apps(self) -> Path:
        return self.folder / "apps" if (self.folder / "apps").is_dir() else self.folder

    def __str__(self) -> str:
        return f"{self.git} at {self.ref}"


def problems(entries) -> list[str]:
    """What's wrong with a packs block's entries, for the check."""
    if not isinstance(entries, list):
        return ["packs: a list, with a - before each pack's git: line"]
    out = []
    for n, e in enumerate(entries, 1):
        if not isinstance(e, dict) or "git" not in e:
            out.append(f"packs: pack {n} needs git: (the repository's https address)")
            continue
        for key in set(e) - {"git", "ref", "token"}:
            out.append(f"packs: pack {n}: {key!r} isn't a pack setting (git, ref, token)")
        u = urllib.parse.urlsplit(str(e["git"]))
        if u.scheme != "https" or not u.hostname or not u.path.strip("/"):
            out.append(f"packs: pack {n}: git should be an https address, like https://github.com/lab/pack")
        elif "@" in u.netloc or not all(PART.match(x) and x.strip(".") for x in [u.hostname, *Pack(str(e["git"]), "").repo.split("/")]):
            out.append(f"packs: pack {n}: {e['git']!r} isn't a plain repository address, like https://github.com/lab/pack")
        if not e.get("ref"):
            out.append(f"packs: pack {n} needs ref: a tag or commit, so it runs the same code each time")
        elif not REF.match(str(e["ref"])) or ".." in str(e["ref"]) \
                or str(e["ref"]).startswith("-") or not str(e["ref"]).strip("./"):
            out.append(f"packs: pack {n}: {e['ref']!r} isn't a tag or commit")
    return out


def read(entries) -> list[Pack]:
    if problems(entries):
        return []
    return [Pack(str(e["git"]), str(e["ref"]), str(e.get("token") or "")) for e in entries]


def _get(url: str, headers: dict) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "steposaurus", **headers})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def _archive_urls(pack: Pack, token: str | None) -> list[tuple[str, dict]]:
    ref = urllib.parse.quote(pack.ref, safe="")
    if pack.host == "github.com":
        if token:
            return [(f"https://api.github.com/repos/{pack.repo}/zipball/{ref}",
                     {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})]
        return [(f"https://codeload.github.com/{pack.repo}/zip/{ref}", {})]
    # Anything else is taken to be GitLab, whose API serves an archive of any ref.
    project = urllib.parse.quote(pack.repo, safe="")
    base = f"https://{pack.host}"
    return [(f"{base}/api/v4/projects/{project}/repository/archive.zip?sha={ref}",
             {"PRIVATE-TOKEN": token} if token else {})]


def _unpack(data: bytes, dest: Path) -> str:
    """Unpack an archive's single top folder into dest; the top folder's name."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [n for n in z.namelist() if n and not n.endswith("/")]
        tops = {n.split("/", 1)[0] for n in z.namelist() if n}
        if len(tops) != 1:
            raise PackError("the archive isn't one folder")
        top = tops.pop()
        for n in names:
            rel = Path(n).relative_to(top)
            if rel.is_absolute() or ".." in rel.parts:
                raise PackError(f"the archive has a file outside its folder ({n})")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(n) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
    return top


def _commit_from(top: str, ref: str) -> str:
    """GitLab names an archive's folder <repo>-<ref>-<commit>; GitHub's API, <owner>-<repo>-<commit>."""
    m = re.search(r"-([0-9a-f]{7,40})$", top)
    return m.group(1) if m else (ref if re.fullmatch(r"[0-9a-f]{7,40}", ref) else "")


def _by_git(pack: Pack, dest: Path) -> str:
    git = shutil.which("git")
    if not git:
        raise PackError("git isn't installed")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    run = lambda *a: subprocess.run([git, *a], cwd=dest, capture_output=True, text=True, env=env, timeout=300)  # noqa: E731
    dest.mkdir(parents=True, exist_ok=True)
    for args in (("init", "-q"), ("fetch", "-q", "--depth", "1", pack.git, pack.ref), ("checkout", "-q", "FETCH_HEAD")):
        r = run(*args)
        if r.returncode:
            raise PackError((r.stderr or r.stdout).strip().splitlines()[-1] if (r.stderr or r.stdout).strip() else "git failed")
    commit = run("rev-parse", "HEAD").stdout.strip()
    shutil.rmtree(dest / ".git", ignore_errors=True)
    return commit


def fetch(pack: Pack, token: str | None = None) -> Path:
    """The pack's folder, fetched if it isn't here yet."""
    if pack.kept:
        return pack.folder
    pack.folder.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".fetch-", dir=pack.folder.parent))
    why = []
    commit = None
    try:
        for url, headers in _archive_urls(pack, token):
            try:
                commit = _commit_from(_unpack(_get(url, headers), tmp), pack.ref)
                break
            except urllib.error.HTTPError as e:
                why.append({401: "it needs signing in", 403: "the token can't read it",
                            404: "it wasn't found (or it's private)"}.get(e.code, f"the server answered {e.code}"))
            except (urllib.error.URLError, OSError) as e:
                why.append(f"{pack.host} can't be reached ({getattr(e, 'reason', e)})")
            except (zipfile.BadZipFile, PackError) as e:
                why.append(f"the download wasn't a pack ({e})")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir()
        if commit is None:
            try:
                commit = _by_git(pack, tmp)
            except (PackError, OSError, subprocess.TimeoutExpired) as e:
                why.append(f"git: {e}")
        if commit is None:
            hint = (f" It may be private: give the pipeline's {pack.token} input." if pack.token else
                    " If it's private, the pipeline needs a token: input for it.") if any(
                "signing in" in w or "private" in w or "token" in w for w in why) else ""
            raise PackError(f"couldn't get the pack {pack}: " + "; ".join(why) + "." + hint)
        (tmp / MARK).write_text(json.dumps({"git": pack.git, "ref": pack.ref, "commit": commit}))
        if pack.folder.exists():
            shutil.rmtree(pack.folder)
        os.replace(tmp, pack.folder)
        return pack.folder
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def describe(pack: Pack) -> dict:
    info = pack.kept
    return {"git": pack.git, "ref": pack.ref, "commit": info.get("commit", ""), "here": bool(info)}


def tokens(p, given: dict | None = None):
    """token_for(name) for ensure(): a secret input as typed, or from its env: or the keychain."""
    from . import secrets_store

    def token_for(name: str):
        spec = p.inputs.get(name)
        if not secrets_store.is_secret(spec):
            return None
        typed = str((given or {}).get(name) or "").strip()
        if typed:
            return typed
        text = p.path.read_text(encoding="utf-8") if p.path and p.path.is_file() else ""
        return secrets_store.lookup(spec, secrets_store.pipeline_id(text, p.path.stem if p.path else ""), name)
    return token_for


def ensure(p, token_for=lambda name: None) -> tuple[list[Path], list[str]]:
    """Every pack the pipeline names, fetched, and its Python run (only once
    the person has allowed the pipeline, or asked for it by a command): (their apps folders, why any couldn't be had).
    token_for(name) gives a secret input's value, for a private pack."""
    folders, why = [], []
    for pack in read(p.packs):
        try:
            fetch(pack, token_for(pack.token) if pack.token else None)
            from .actions import load_pack
            load_pack(pack.apps)
            folders.append(pack.apps)
        except PackError as e:
            why.append(str(e))
        except (ValueError, SyntaxError, ImportError) as e:   # its Python doesn't load, or a name is taken
            why.append(f"the pack {pack} has a problem: {e}")
    return folders, why
