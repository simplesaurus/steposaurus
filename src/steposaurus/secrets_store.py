"""Secret inputs (`type: secret`): tokens and passwords a pipeline needs.

A secret is typed once on the page and kept in the computer's own keychain
(Keychain on a Mac, Credential Manager on Windows, the Secret Service on
Linux) through `keyring`. Where there's no keychain (a Linux server, say),
it goes in ~/.steposaurus/secrets.json, readable only by its owner.

A secret is never written into a run's files, the page's state, the
remembered values (last.json) or the log. run.json and the report say
"(secret)" in its place.

Which secret: an input's `key:` names it, so pipelines that need the same
token share it (`key: git.example.com`); without one it belongs to the
pipeline's id and the input's name. An input's `env:` names an environment
variable that, when it's set, is used instead and nothing is stored.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

SERVICE = "steposaurus"
SHOWN = "(secret)"


def home() -> Path:
    return Path(os.environ.get("STEPOSAURUS_HOME") or Path.home() / ".steposaurus")


def key_for(spec: dict, pipeline_id: str, name: str) -> str:
    return str(spec.get("key") or f"{pipeline_id or 'pipeline'}:{name}")


def pipeline_id(text: str, fallback: str = "") -> str:
    """The id in a pipeline's copy lines ("steposaurus <id>"), or the fallback."""
    m = re.search(r"(?:steposaurus|sh -s --)\s+([a-z0-9]{10})\b", text or "")
    return m.group(1) if m else fallback


def lookup(spec: dict, pipeline: str, name: str) -> str | None:
    """A secret that wasn't typed: from its environment variable, or the store."""
    return from_env(spec) or get(key_for(spec, pipeline, name))


def _keyring():
    if os.environ.get("STEPOSAURUS_NO_KEYRING"):
        return None
    try:
        import keyring
        from keyring.backends import fail
        if isinstance(keyring.get_keyring(), fail.Keyring):
            return None
        return keyring
    except Exception:   # not installed, or no usable backend
        return None


def _file() -> Path:
    return home() / "secrets.json"


def _read_file() -> dict:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_file(data: dict) -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".new")
    # Made unreadable to others before anything is written into it.
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(data, out)
    os.replace(tmp, f)


def get(key: str) -> str | None:
    kr = _keyring()
    if kr is not None:
        try:
            v = kr.get_password(SERVICE, key)
            if v:
                return v
        except Exception:
            pass
    return _read_file().get(key) or None


def put(key: str, value: str) -> None:
    kr = _keyring()
    if kr is not None:
        try:
            kr.set_password(SERVICE, key, value)
            return
        except Exception:
            pass
    data = _read_file()
    data[key] = value
    _write_file(data)


def forget(key: str) -> None:
    kr = _keyring()
    if kr is not None:
        try:
            kr.delete_password(SERVICE, key)
        except Exception:
            pass
    data = _read_file()
    if data.pop(key, None) is not None:
        _write_file(data)


def from_env(spec: dict) -> str | None:
    name = spec.get("env")
    return (os.environ.get(str(name)) or None) if name else None


def is_secret(spec) -> bool:
    return isinstance(spec, dict) and str(spec.get("type", "")).rstrip("?") == "secret"


def secret_names(inputs: dict) -> list[str]:
    return [n for n, s in inputs.items() if is_secret(s)]


def hide(text: str, values) -> str:
    """Text with every secret value in it replaced by (secret)."""
    for v in values:
        if v and len(v) >= 4:
            text = text.replace(v, SHOWN)
    return text


def hide_json(text: str, values) -> str:
    """JSON text with every secret value in its strings replaced by (secret)."""
    for v in values:
        if v and len(v) >= 4:
            text = text.replace(json.dumps(v)[1:-1], SHOWN)
    return text
