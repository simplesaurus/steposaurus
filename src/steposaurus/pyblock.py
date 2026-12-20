"""Python blocks: a step written in Python, in the pipeline file itself, for
a job only this pipeline needs. It can use any Python library, named on a
`# packages:` line so it's installed for it (and shown before anything runs):

    ```python
    # Find the cover in each photo, and straighten it.
    # packages: opencv-python-headless
    import cv2

    def each(file, row, folder):
        ...
        return {"file": folder / "cover.png", "found": "yes"}
    ```

A block defines one of:

- `each(file, row, folder)`: runs on each item, with its file (a Path), its
  row (a dict of its columns) and a folder for files it makes; returns the
  columns to add or change. Returning "file" passes a new file on to the
  next step. A failure on one item is handled like any action's: try again,
  leave it out, or end the run.
- `table(df)`: gets the whole table (a pandas DataFrame) and returns the new one.

`inputs` holds the pipeline's inputs by name (numbers as numbers in the
input's unit, files and folders as text): `inputs["colours"]`.

The block's first comment lines say what it does, on the page and in run.json.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

PACKAGES = re.compile(r"^\s*#\s*packages?\s*:\s*(.+)$", re.I | re.M)
# A package as pip writes it: a name, extras, and a version, nothing else
# (no URLs or options, which could fetch from anywhere).
SPEC = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[[A-Za-z0-9,._-]+\])?\s*((==|>=|<=|~=|!=|<|>)\s*[A-Za-z0-9.*+!-]+\s*,?\s*)*$")


@dataclass
class PyStep:
    code: str
    line: int
    shape: str = ""                     # each or table
    about: str = ""
    packages: list[str] = field(default_factory=list)
    adds: list[str] | None = None       # columns `each` returns, when written out as a dict
    problems: list[str] = field(default_factory=list)


def read_block(code: str, line: int = 0) -> PyStep:
    s = PyStep(code, line)
    for m in PACKAGES.finditer(code):
        for p in (x.strip() for x in m.group(1).split(",")):
            if p and not SPEC.match(p):
                s.problems.append(f"packages: {p!r} isn't a package name (with a version, if any)")
            elif p:
                s.packages.append(p)
    lines = []
    for raw in code.splitlines():
        t = raw.strip()
        if not t.startswith("#"):
            break
        if not PACKAGES.match(raw):
            lines.append(t.lstrip("#").strip())
    s.about = " ".join(x for x in lines if x)
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        s.problems.append(f"Python: line {(e.lineno or 1)}: {e.msg}")
        return s
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    found = [n for n in ("each", "table") if n in funcs]
    if len(found) != 1:
        s.problems.append("Python: define one function, each(file, row, folder) for every item, "
                          "or table(df) for the whole table" + (" (not both)" if len(found) > 1 else ""))
        return s
    s.shape = found[0]
    f = funcs[s.shape]
    want = 3 if s.shape == "each" else 1
    if len(f.args.args) != want:
        s.problems.append(f"Python: {s.shape}() takes {'file, row, folder' if want == 3 else 'df'}")
    if s.shape == "each":
        keys = set()
        for n in ast.walk(f):
            if isinstance(n, ast.Return):
                if isinstance(n.value, ast.Dict) and all(isinstance(k, ast.Constant) and isinstance(k.value, str)
                                                         for k in n.value.keys):
                    keys |= {k.value for k in n.value.keys}
                elif n.value is not None:
                    keys = None
                    break
        s.adds = sorted(keys) if keys is not None else None
    return s


def spec_for(s: PyStep, where: str, inputs: dict | None = None):
    """An action spec that runs the block, for the engine's usual machinery."""
    from .actions import ActionError, ActionSpec
    from .table import Table

    def load():
        namespace = {"__name__": "steposaurus_block", "inputs": {k: _plain(v) for k, v in (inputs or {}).items()}}
        exec(compile(s.code, where, "exec"), namespace)   # the pipeline's own code: the person allowed it
        return namespace[s.shape]

    fn = {}

    def each(item, _settings):
        if "f" not in fn:
            fn["f"] = load()
        try:
            out = fn["f"](item.file, dict(item.row), item.output("."))
        except ActionError:
            raise
        except Exception as e:   # any error in the block is this item's failure
            raise ActionError(f"{type(e).__name__}: {e}") from None
        if out is None:
            return {}
        if not isinstance(out, dict):
            raise ActionError("each() should return a dict of columns, like {\"area\": 12.5}")
        return {k: _plain(v) for k, v in out.items()}

    def table(t, _settings, _ctx):
        import pandas as pd
        out = load()(t.df.copy())
        if not isinstance(out, pd.DataFrame):
            raise ActionError("table() should return a pandas DataFrame")
        return Table(out, {k: v for k, v in t.units.items() if k in out.columns})

    return ActionSpec("python", s.about or "Python in the pipeline file", each if s.shape == "each" else table,
                      shape=s.shape, columns={c: None for c in (s.adds or [])}, module="pipeline")


def _plain(v):
    """Numbers, text and paths, as the table keeps them."""
    if isinstance(v, Path):
        return str(v)
    if hasattr(v, "magnitude") and hasattr(v, "units"):   # a number with a unit
        return v.magnitude
    if hasattr(v, "item") and getattr(v, "ndim", 1) == 0:   # numpy scalars
        return v.item()
    return v
