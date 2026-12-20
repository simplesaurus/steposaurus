"""App integrations (apps/*.cwl) as actions a pipeline's steps can use.

An app file is a CWL CommandLineTool with `stego:actions: [trim-reads]`; each
action's settings are the tool's CWL inputs, with their types, defaults and
labels. The check uses these to test a step's settings; running uses the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

ACTION_NAME = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")


@dataclass
class App:
    path: Path
    tool: dict
    actions: list[str]

    @property
    def settings(self) -> dict:
        inputs = self.tool.get("inputs") or {}
        if isinstance(inputs, list):
            inputs = {i["id"]: i for i in inputs}
        return {k: (v if isinstance(v, dict) else {"type": v}) for k, v in inputs.items()}


def load(folders) -> dict[str, App]:
    """Every action in the app files of these folders (each an apps/ folder)."""
    found: dict[str, App] = {}
    for folder in folders:
        for f in sorted(Path(folder).glob("*.cwl")):
            tool = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            names = tool.get("stego:actions") or []
            app = App(f, tool, list(names))
            for n in names:
                found.setdefault(n, app)  # a pack's own apps come first in folders
    return found


def declared(apps: dict[str, App]) -> dict[str, dict]:
    """Action name -> its settings, for the check."""
    return {name: app.settings for name, app in apps.items()}
