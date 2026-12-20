"""Actions written in Python: the built-in ones, and a lab pack's own.

An action is a function with @action above it, saying what the action is
called, its settings (with units), the columns it adds and which optional
packages it needs. Those are read without running it, so the check knows
every action before anything is installed; heavy imports go inside the
function.

There are three shapes:

each    runs once per item (an image, a photo); gets an Item, returns its
        new columns as a dict. A Path value is a file; "file" replaces the
        item's file, so the next step works on the new one.
table   works on the rows a step's `where:` picks (each group, with
        for-each); gets a Table, returns it with new columns.
result  makes a new result from the rows (a fitted line, a curve): a dict
        of its details, one row per group. It needs `as:`, and leaves the
        items as they were for the next step.

    from steposaurus.actions import action, Setting

    @action("fit-line", "Fit a straight line", shape="result",
            settings={"x": Setting("column", "across"), "y": Setting("column", "up")},
            columns={"slope": None, "intercept": None, "r_squared": None})
    def fit_line(t, s, ctx): ...
"""

from __future__ import annotations

import importlib
import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

SHAPES = ("each", "table", "result")
KINDS = ("number", "whole-number", "text", "yes-no", "choice", "column", "result")

# Which optional packages each group is (pyproject's optional-dependencies).
NEEDS = {
    "images": ("scipy", "skimage", "tifffile", "PIL"),
    "photos": ("rawpy", "exifread", "PIL", "skimage"),
    "curves": ("scipy", "matplotlib"),
}


class ActionError(Exception):
    """A problem to show the person running the pipeline, in plain words."""


@dataclass
class Setting:
    kind: str
    label: str
    default: object = None
    unit: str | None = None          # numbers: what the action works in; others are converted
    choices: tuple = ()
    required: bool = False

    def describe(self) -> dict:
        d = {"type": self.kind, "label": self.label}
        for k in ("default", "unit"):
            if getattr(self, k) is not None:
                d[k] = getattr(self, k)
        if self.choices:
            d["symbols"] = list(self.choices)
        return d


@dataclass
class ActionSpec:
    name: str
    label: str
    run: Callable
    shape: str = "each"
    settings: dict = field(default_factory=dict)
    columns: dict = field(default_factory=dict)     # column -> unit (None: plain or varies)
    needs: str | None = None
    module: str = ""

    def describe(self) -> dict:
        """What the check needs: settings, columns added, and the shape."""
        return {"settings": {k: s.describe() for k, s in self.settings.items()},
                "columns": list(self.columns), "shape": self.shape, "label": self.label}

    def missing_packages(self) -> list[str]:
        return [m for m in NEEDS.get(self.needs or "", ()) if importlib.util.find_spec(m) is None]


REGISTRY: dict[str, ActionSpec] = {}
LOADED: set = set()     # pack files already loaded


def action(name: str, label: str, *, shape: str = "each", settings: dict | None = None,
           columns: dict | None = None, needs: str | None = None):
    if shape not in SHAPES:
        raise ValueError(f"{name}: shape is one of {SHAPES}")
    for k, s in (settings or {}).items():
        if s.kind not in KINDS:
            raise ValueError(f"{name}: setting {k}: kind is one of {KINDS}")

    def wrap(fn):
        REGISTRY[name] = ActionSpec(name, label, fn, shape, dict(settings or {}), dict(columns or {}),
                                    needs, fn.__module__)
        return fn
    return wrap


@dataclass
class Item:
    """One item an `each` action runs on."""
    file: Path | None
    row: dict
    folder: Path          # this item's own folder for files it makes
    number: int
    log: Callable = print

    def output(self, name: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder / name


@dataclass
class Context:
    """What a `table` or `result` action gets besides its rows."""
    folder: Path
    group: dict
    log: Callable = print

    def output(self, name: str) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder / name


BUILT_IN_MODULES = ("tables", "curves", "images", "photos")


def built_in() -> dict[str, ActionSpec]:
    """Every Python action: the built-in ones, and those of packs loaded so far."""
    for m in BUILT_IN_MODULES:
        importlib.import_module(f"{__name__}.{m}")
    return dict(REGISTRY)


def load_pack(folder) -> list[str]:
    """A lab pack's Python actions: each .py file in its apps/ folder that
    uses @action. Running a pack's Python is trusting the pack, as running its
    app files' commands is. Names already taken are refused."""
    built_in()
    added = []
    for f in sorted(Path(folder).glob("*.py")):
        if f.name.startswith("_") or f.resolve() in LOADED:   # loading a pack twice changes nothing
            continue
        before = dict(REGISTRY)
        name = f"steposaurus_pack_{abs(hash(str(f.resolve())))}_{f.stem}"
        spec = importlib.util.spec_from_file_location(name, f)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
        except Exception:
            REGISTRY.clear()
            REGISTRY.update(before)
            raise
        LOADED.add(f.resolve())
        for n, a in list(REGISTRY.items()):
            if n in before and before[n] is not a:
                REGISTRY[n] = before[n]
                raise ValueError(f"{f.name}: there's already an action called {n} ({before[n].module})")
            if n not in before:
                added.append(n)
    return added
