"""Secret inputs (`type: secret`): tokens and passwords a pipeline needs.

A secret is typed once on the page and kept in the computer's own keychain
(Keychain on a Mac, Credential Manager on Windows, the Secret Service on
Linux) through `keyring`. It's never written to a file: where there's no
keychain (a Linux server, say), it's kept in memory until the page closes,
and typed again next time. The page hands it to the run process through
the pipe the job goes down, not a file.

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


MEMORY: dict[str, str] = {}   # where there's no keychain: for as long as this process runs


def has_keychain() -> bool:
    return _keyring() is not None


def get(key: str) -> str | None:
    kr = _keyring()
    if kr is not None:
        try:
            v = kr.get_password(SERVICE, key)
            if v:
                return v
        except Exception:
            pass
    return MEMORY.get(key) or None


def put(key: str, value: str) -> bool:
    """Keep a secret: True if it's in the keychain, False if only in memory."""
    kr = _keyring()
    if kr is not None:
        try:
            kr.set_password(SERVICE, key, value)
            return True
        except Exception:
            pass
    MEMORY[key] = value
    return False


def forget(key: str) -> None:
    kr = _keyring()
    if kr is not None:
        try:
            kr.delete_password(SERVICE, key)
        except Exception:
            pass
    MEMORY.pop(key, None)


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
