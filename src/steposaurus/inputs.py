"""The person's inputs: values with units, and the table the steps start from.

A folder becomes a row per file. With `names: "{well}_t{time_point}.tif"`,
each part of a file's name becomes a column (digits become numbers, so
plate07.jpg matches plate 7 in a sample sheet), and files whose names don't
fit are left out and listed. A sample sheet or plate map is read as a table
and joined to the files on the columns they share.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import details
from .check import TEMPLATE_PART
from .pipeline import Pipeline
from .table import Table
from .units import UnitError, quantity, unit

TABLE_FORMATS = {"csv", "tsv", "xlsx", "xls"}


class InputError(ValueError):
    """An input the person gave that can't be used, in words for them."""


@dataclass
class Inputs:
    values: dict = field(default_factory=dict)     # name -> Quantity, str, bool, Path
    tables: dict = field(default_factory=dict)     # name -> Table
    main: Table | None = None                       # what the steps start from
    notes: list[str] = field(default_factory=list)  # files ignored, rows unmatched...


def resolve(p: Pipeline, given: dict) -> Inputs:
    from . import secrets_store
    out = Inputs()
    pid = None
    for name, spec in p.inputs.items():
        if not isinstance(spec, dict):
            continue
        raw = given.get(name, spec.get("default"))
        if secrets_store.is_secret(spec) and (raw is None or not str(raw).strip()):
            if pid is None:
                pid = secrets_store.pipeline_id(p.path.read_text(encoding="utf-8") if p.path and p.path.is_file() else "",
                                                p.path.stem if p.path else "")
            raw = secrets_store.lookup(spec, pid, name)
        kind = str(spec.get("type", "")).rstrip("?").removesuffix("[]")
        optional = str(spec.get("type", "")).endswith("?") or spec.get("optional") is True
        label = spec.get("label") or name
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            if optional:
                continue
            raise InputError(f"{label}: needs a value" + (" (it's a secret: type it on the page, or set "
                                                          f"{spec['env']})" if spec.get("env") else ""))
        if kind in ("int", "long", "float", "double"):
            try:
                q = quantity(raw, spec.get("unit"))
            except UnitError as e:
                raise InputError(f"{label}: {e}") from None
            if spec.get("unit") and q.dimensionality != unit(spec["unit"]).dimensionality:
                raise InputError(f"{label}: {raw!r} isn't in {spec['unit']}")
            if kind in ("int", "long") and float(q.magnitude) != int(q.magnitude):
                raise InputError(f"{label}: needs a whole number, not {raw!r}")
            out.values[name] = q
        elif kind == "boolean":
            out.values[name] = _yes_no(raw, label)
        elif kind == "enum":
            if raw not in (spec.get("symbols") or []):
                raise InputError(f"{label}: {raw!r} isn't one of {', '.join(map(str, spec.get('symbols') or []))}")
            out.values[name] = raw
        elif kind in ("string", "secret"):
            out.values[name] = str(raw)
        elif kind == "Directory":
            path = Path(str(raw)).expanduser()
            if not path.is_dir():
                raise InputError(f"{label}: {path} isn't a folder")
            out.values[name] = path
            out.tables[name] = _folder_table(path, spec, label, out.notes)
        elif kind == "File" or spec.get("form"):
            path = Path(str(raw)).expanduser()
            if not path.is_file():
                raise InputError(f"{label}: {path} isn't a file")
            out.values[name] = path
            fmt = path.suffix.lower().lstrip(".")
            if spec.get("form") or fmt in TABLE_FORMATS:
                out.tables[name] = _sheet_table(path, spec, label, name)
        else:
            out.values[name] = raw
    out.main = _join(p, out)
    return out


def _yes_no(raw, label) -> bool:
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("yes", "true", "y", "1", "on"):
        return True
    if text in ("no", "false", "n", "0", "off"):
        return False
    raise InputError(f"{label}: should be yes or no, not {raw!r}")


def template_regex(template: str) -> re.Pattern:
    out, last = "", 0
    for m in TEMPLATE_PART.finditer(template):
        out += re.escape(template[last:m.start()]) + f"(?P<{m.group(1)}>.+?)"
        last = m.end()
    return re.compile("^" + out + re.escape(template[last:]) + "$", re.IGNORECASE)


def _folder_table(folder: Path, spec: dict, label: str, notes: list) -> Table:
    files = sorted(f for f in folder.iterdir() if f.is_file() and not f.name.startswith("."))
    formats = spec.get("format")
    formats = {str(x).lower().lstrip(".") for x in ([formats] if isinstance(formats, str) else formats or [])}
    if formats:
        files = [f for f in files if f.suffix.lower().lstrip(".") in formats
                 or "".join(f.suffixes).lower().lstrip(".") in formats]
    rows, skipped = [], []
    template = spec.get("names")
    rx = template_regex(str(template)) if template else None
    for f in files:
        row = {"file": str(f.resolve()), "file_name": f.name}
        if rx:
            m = rx.match(f.name)
            if not m:
                skipped.append(f.name)
                continue
            row.update({k: _number_or_text(v) for k, v in m.groupdict().items()})
        rows.append({**row, **details.read(f)})
    if skipped and TEMPLATE_PART.search(str(template)):   # a fixed name picks one file: the rest aren't news
        notes.append(f"{label}: {len(skipped)} file(s) don't match {template} and were left out: "
                     + ", ".join(skipped[:5]) + (" …" if len(skipped) > 5 else ""))
    if not rows:
        raise InputError(f"{label}: no files in {folder}" + (f" named like {template}" if template else ""))
    t = Table.from_records(rows)
    if spec.get("pairs"):
        t = _pair(t, spec["pairs"], label)
    return t


def _pair(t: Table, part: str, label: str) -> Table:
    keys = [c for c in t.df.columns if c not in ("file", "file_name", part)]
    rows = []
    for key, g in t.df.groupby(keys, sort=False):
        row = dict(zip(keys, key if isinstance(key, tuple) else (key,)))
        for _, r in g.sort_values(part).iterrows():
            row[f"file_{r[part]}"] = r["file"]
        row["file"] = g.sort_values(part)["file"].iloc[0]
        rows.append(row)
    return Table.from_records(rows)


def _number_or_text(v: str):
    return int(v) if v.isdigit() else v


def _sheet_table(path: Path, spec: dict, label: str, name: str = "value") -> Table:
    try:
        if path.suffix.lower() in (".xlsx", ".xls"):
            df = pd.read_excel(path)
        else:
            df = pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",")
    except Exception as e:  # a broken or unreadable sheet
        raise InputError(f"{label}: couldn't read {path.name} as a table ({e})") from None
    df.columns = [str(c).strip() for c in df.columns]
    series = None
    if "well" not in [c.lower() for c in df.columns]:
        series = time_series(df, spec.get("value") or name)
        grid = None if series is not None else plate_grid(path, spec.get("value") or name)
        if series is not None:
            df = series
        elif grid is not None:
            df = grid
    declared = spec.get("columns") or []
    names = list(declared.keys()) if isinstance(declared, dict) else list(declared)
    missing = [c for c in names if c not in df.columns]
    if missing:
        raise InputError(f"{label}: {path.name} has no column called {missing[0]} "
                         f"(it has {', '.join(map(str, df.columns))})")
    units = {"time": unit("min")} if series is not None else {}
    if isinstance(declared, dict):
        for c, u in declared.items():
            if u:
                units[c] = unit(u)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].map(lambda v: _number_or_text(v.strip()) if isinstance(v, str) else v)
    return Table(df, units)


def _join(p: Pipeline, inputs: Inputs) -> Table | None:
    order = [n for n in p.inputs if n in inputs.tables]
    if not order:
        return None
    folders = [n for n in order if isinstance(inputs.values.get(n), Path) and inputs.values[n].is_dir()]
    main_name = folders[0] if folders else order[0]
    main = inputs.tables[main_name].copy()
    for name in order:
        if name == main_name:
            continue
        other = inputs.tables[name]
        shared = [c for c in other.df.columns if c in main.df.columns and c not in ("file", "file_name")]
        if not shared:
            inputs.notes.append(f"{p.inputs[name].get('label', name)}: shares no column with "
                                f"{p.inputs[main_name].get('label', main_name)}, so it wasn't joined")
            continue
        left, right = main.df.copy(), other.df.copy()
        keys = [f"__key_{c}" for c in shared]
        for c, k in zip(shared, keys):  # plate 7, "07" and 7.0 all match
            left[k], right[k] = left[c].map(_key), right[c].map(_key)
        right = right.drop(columns=shared)
        if right.duplicated(keys).any():
            inputs.notes.append(f"{p.inputs[name].get('label', name)}: more than one row for the same "
                                f"{', '.join(shared)}; the first is used")
            right = right.drop_duplicates(keys)
        merged = left.merge(right, on=keys, how="left", indicator=True)
        unmatched = merged[merged["_merge"] == "left_only"]
        if len(unmatched):
            inputs.notes.append(f"{len(unmatched)} item(s) have no row in "
                                f"{p.inputs[name].get('label', name)} (matched on {', '.join(shared)})")
        merged = merged.drop(columns=["_merge", *keys])
        main = Table(merged, {**other.units, **main.units}, main.left_out)
    return main


WELL = re.compile(r"^([A-Pa-p])0*([1-9]\d?)$")


def _key(v):
    """How values are matched across tables: plate 7 = "07" = 7.0; well A1 = A01."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    text = str(v).strip()
    m = WELL.match(text)
    if m:
        return f"{m[1].upper()}{int(m[2])}"
    if text.isdigit():
        return str(int(text))
    return text.lower()


ROWS = "ABCDEFGHIJKLMNOP"


def time_series(df: pd.DataFrame, name: str):
    """A plate reader's kinetic run (a row per reading time, a column per
    well, as BioTek, Tecan and BMG export them) as a row per well per time:
    well, time (minutes) and the reading. Temperature columns are left out.
    None if the sheet isn't laid out that way."""
    wells = [c for c in df.columns if WELL.match(str(c).strip())]
    if len(wells) < 2 or len(wells) < (len(df.columns) - 1) / 2:
        return None
    others = [c for c in df.columns if c not in wells]
    timecol = next((c for c in others if "time" in str(c).lower()), others[0] if others else None)
    if timecol is None:
        return None
    minutes = df[timecol].map(_minutes)
    if minutes.isna().all():
        return None
    rows = []
    for w in wells:
        m = WELL.match(str(w).strip())
        well = f"{m[1].upper()}{m[2]}"
        for t_, v in zip(minutes, pd.to_numeric(df[w], errors="coerce")):
            if pd.notna(t_):
                rows.append((well, t_, v))
    return pd.DataFrame(rows, columns=["well", "time", name])


def _minutes(v):
    """A reading time as minutes: 75, "1:15:00", a time or a duration."""
    import datetime as dt
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    if isinstance(v, dt.time):
        return v.hour * 60 + v.minute + v.second / 60
    if isinstance(v, (dt.timedelta, pd.Timedelta)):
        return pd.Timedelta(v).total_seconds() / 60
    if isinstance(v, dt.datetime):
        return np.nan
    m = re.fullmatch(r"\s*(?:(\d+)\s*(?:d|days?)\s*)?(\d+):(\d\d)(?::(\d\d(?:\.\d+)?))?\s*", str(v))
    if m:
        return int(m[1] or 0) * 1440 + int(m[2]) * 60 + int(m[3]) + float(m[4] or 0) / 60
    try:
        return float(v)
    except ValueError:
        return np.nan


def plate_grid(path: Path, name: str):
    """A plate laid out as a grid (rows A, B, C… down, 1, 2, 3… across), as
    plate readers export them, as a table: a row per well. Several grids in
    one sheet (a plate map's labels, then its concentrations) each give a
    column, named by the cell above the grid's corner, else by the input."""
    try:
        if path.suffix.lower() in (".xlsx", ".xls"):
            raw = pd.read_excel(path, header=None)
        else:
            raw = pd.read_csv(path, header=None, sep="\t" if path.suffix.lower() == ".tsv" else ",",
                              skip_blank_lines=False, engine="python")
    except Exception:
        return None
    cells = raw.astype(object).where(raw.notna(), None).values.tolist()
    grids = []
    for r, row in enumerate(cells):
        for c in range(len(row) - 1):
            # A header row: 1, 2, 3… across, with "A" under the cell before 1.
            if _num(row[c + 1]) != 1 or r + 1 >= len(cells) or str(cells[r + 1][c] or "").strip().upper() != "A":
                continue
            cols = []
            while c + 1 + len(cols) < len(row) and _num(row[c + 1 + len(cols)]) == len(cols) + 1:
                cols.append(len(cols) + 1)
            values = {}
            for k, letter in enumerate(ROWS):
                if r + 1 + k >= len(cells) or str(cells[r + 1 + k][c] or "").strip().upper() != letter:
                    break
                for n in cols:
                    v = cells[r + 1 + k][c + n]
                    if v is not None and str(v).strip() != "":
                        values[f"{letter}{n}"] = _number_or_text(str(v).strip()) if isinstance(v, str) else v
            title = str(row[c] or "").strip() or (str(cells[r - 1][c] or "").strip() if r else "")
            grids.append((title, values))
    if not grids:
        return None
    names = [_column_name(t) or name for t, _ in grids]
    if len(grids) == 1:
        names = [name]
    wells = {w for _, v in grids for w in v}
    wells = sorted(wells, key=lambda w: (w[0], int(w[1:])))
    return pd.DataFrame({"well": wells, **{n: [v.get(w) for w in wells] for n, (_, v) in zip(names, grids)}})


def _num(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() else None
    except (TypeError, ValueError):
        return None


def _column_name(title: str) -> str:
    words = re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_").lower()
    return words if words and words[0].isalpha() else ""
