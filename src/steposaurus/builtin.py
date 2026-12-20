"""Running a Python action (built-in or a lab pack's) in a step."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pint

from .actions import ActionError, ActionSpec, Context, Item
from .events import Events, leave_out, run_items
from .run_errors import BLANK, RunError
from .table import Table
from .units import Quantity, UnitError, quantity, unit, ureg

FILE_LIKE = (Path,)


def settings_for(spec: ActionSpec, d: dict, t: Table, refs: dict) -> dict:
    s = {}
    for key, setting in spec.settings.items():
        given = key in d
        v = d.get(key, setting.default)
        if v is None:
            if setting.required:
                raise RunError(f"{spec.name}: needs {key} ({setting.label})")
            s[key] = None
            continue
        if isinstance(v, str) and v.startswith("$"):
            name, _, detail = v[1:].partition(".")
            if name not in refs:
                raise RunError(f"{spec.name}: {key}: there's no input or result called ${name}")
            v = refs[name] if not detail else refs[name][detail]
            if v is BLANK:   # an optional input left blank: as if the setting weren't given
                given, v = False, setting.default
                if v is None:
                    if setting.required:
                        raise RunError(f"{spec.name}: needs {key} ({setting.label}), and ${name} was left blank")
                    s[key] = None
                    continue
        where = f"{spec.name}: {key}"
        if setting.kind in ("number", "whole-number"):
            try:
                q = v if isinstance(v, pint.Quantity) else quantity(v, setting.unit)
                if setting.unit:
                    wanted = unit(setting.unit)
                    if q.dimensionless and wanted.dimensionality != q.dimensionality:
                        q = Quantity(q.to(ureg.dimensionless).magnitude, wanted)
                    q = q.to(wanted)
                v = float(q.magnitude) if setting.unit or q.dimensionless else None
            except (UnitError, pint.DimensionalityError):
                raise RunError(f"{where}: {d.get(key)!r} isn't in {setting.unit}") from None
            if v is None:
                raise RunError(f"{where}: takes a plain number, not {d.get(key)!r}")
            if setting.kind == "whole-number":
                v = int(round(v))
        elif setting.kind == "yes-no":
            if not isinstance(v, bool):
                text = str(v).strip().lower()
                if text not in ("yes", "no", "true", "false"):
                    raise RunError(f"{where}: should be yes or no, not {v!r}")
                v = text in ("yes", "true")
        elif setting.kind == "choice":
            if v not in setting.choices:
                raise RunError(f"{where}: {v!r} isn't one of {', '.join(setting.choices)}")
        elif setting.kind == "column":
            if str(v) not in t.df.columns and (given or setting.required):
                raise RunError(f"{where}: there's no column called {v}")
            v = str(v)
        elif setting.kind == "result":
            if not isinstance(v, (dict, Table)):
                raise RunError(f"{where}: should be a result named with as:, like $curve")
        else:
            v = str(v)
        s[key] = v
    return s


def run_builtin(spec: ActionSpec, d: dict, t: Table, refs: dict, folder: Path, log, row_name,
                events=None, heading: str = ""):
    """(the table for the next step, or the named result; details for run.json)."""
    missing = spec.missing_packages()
    if missing:
        raise RunError(f"{spec.name} needs the {spec.needs} packages ({', '.join(missing)}), which aren't "
                       f"installed here: run with uv run --extra {spec.needs}")
    s = settings_for(spec, d, t, refs)
    rows = t._mask(d["where"], refs) if d.get("where") else t.df.index
    details = {"action": spec.name, "built_in": spec.module.startswith("steposaurus."),
               "settings": {k: (str(v) if isinstance(v, (Path, Table)) else v if not isinstance(v, dict) else "(result)")
                            for k, v in s.items()}}

    if spec.shape == "each":
        def one(idx, n, row, name):
            f = row.get("file")
            has_file = isinstance(f, str) and bool(f)
            if not has_file and spec.module != "pipeline":
                raise RunError(f"{spec.name} works on files, and {name} has none")
            log(f"  item {n}/{len(rows)}: {name}")
            item = Item(Path(f) if has_file else None, row.to_dict(), folder / f"{n:03d}-{name}", n, log)
            try:
                return spec.run(item, s) or {}
            except ActionError as e:
                raise RunError(f"{spec.name} on {name}: {e}") from None
            except (OSError, ValueError, MemoryError) as e:   # a broken file, not a broken pipeline
                raise RunError(f"{spec.name} on {name}: {type(e).__name__}: {e}") from None

        done, left = run_items(rows, t, one, events or Events(), spec.name, row_name)
        new: dict[str, dict] = {}
        for idx, values in done.items():
            for k, v in values.items():
                new.setdefault(k, {})[idx] = v
        out = t.copy()
        set_columns(out, new, list(done))
        return leave_out(out, left, heading), details

    each = [d["for-each"]] if isinstance(d.get("for-each"), str) else list(d.get("for-each") or [])
    order = [d["order-by"]] if isinstance(d.get("order-by"), str) else list(d.get("order-by") or [])
    groups = t._groups(rows, each, order)

    if spec.shape == "table":
        new, units = {}, {}
        whole = not d.get("where") and not each
        for g in groups:
            group = {c: t.df.loc[g[0], c] for c in each} if g else {}
            res = _call(spec, Table(t.df.loc[g].copy(), dict(t.units)), s, Context(folder, group, log), group)
            if set(res.df.index) != set(g):
                if whole:
                    # Rows added, dropped or renumbered: the step's table is the new table.
                    df = res.df.reset_index(drop=True)
                    return Table(df, {**{k: v for k, v in t.units.items() if k in df.columns}, **res.units},
                                 t.left_out), details
                raise RunError(f"{spec.name}: a step with where: or for-each: works on some of the rows, "
                               "so it must keep them; it returned a different set of rows")
            for c in res.df.columns:
                if c in t.df.columns and res.df[c].equals(t.df.loc[g, c]):
                    continue
                for idx, v in res.df[c].items():
                    new.setdefault(c, {})[idx] = v
                if c in res.units:
                    units[c] = res.units[c]
        out = t.copy()
        set_columns(out, new, rows, units)
        return out, details

    # result: a row of details per group, keeping the group's own columns
    records = []
    for g in groups:
        group = {c: t.df.loc[g[0], c] for c in each} if g else {}
        sub = Table(t.df.loc[g].copy(), dict(t.units))
        name = "-".join(str(v) for v in group.values()) or "all"
        res = _call(spec, sub, s, Context(folder / _safe(name), group, log), group)
        kept = {}
        if each:
            for c in t.df.columns:
                vals = t.df.loc[g, c]
                if c not in ("file", "file_name") and vals.nunique(dropna=False) == 1:
                    v = vals.iloc[0]
                    kept[c] = Quantity(float(v), t.units[c]) if c in t.units else v
        records.append({**kept, **res})
    return records_table(records), details


def _call(spec, table, s, ctx, group):
    try:
        return spec.run(table, s, ctx)
    except ActionError as e:
        where = ", ".join(f"{k} {v}" for k, v in group.items())
        raise RunError(f"{spec.name}{' for ' + where if where else ''}: {e}") from None


def _safe(text: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in text)[:40] or "all"


def records_table(records: list[dict]) -> Table:
    t = Table(pd.DataFrame(index=range(len(records))))
    columns: dict[str, dict] = {}
    for i, r in enumerate(records):
        for k, v in r.items():
            columns.setdefault(k, {})[i] = v
    set_columns(t, columns, t.df.index)
    return t


def set_columns(t: Table, new: dict, rows, units: dict | None = None):
    """Put {column: {row: value}} into t; Quantities share one unit per column."""
    units = units or {}
    for col, values in new.items():
        qs = [v for v in values.values() if isinstance(v, pint.Quantity)]
        if qs:
            u = qs[0].units
            try:
                values = {k: (float(v.to(u).magnitude) if isinstance(v, pint.Quantity) else v) for k, v in values.items()}
            except pint.DimensionalityError:
                raise RunError(f"{col}: some items are in {qs[0].units:~P} and some in another kind of unit") from None
            t.units[col] = u
        elif col in units:
            t.units[col] = units[col]
        else:
            t.units.pop(col, None)
        values = {k: (str(v) if isinstance(v, Path) else v) for k, v in values.items()}
        series = pd.Series(values, dtype=object).reindex(t.df.index)
        if col in t.df.columns:  # rows a where: skipped, or that didn't give this column, keep what they had
            keep = ~series.index.isin([r for r in rows if r in values])
            series[keep] = t.df.loc[keep, col].astype(object)
        present = series.dropna()
        if len(present) and all(isinstance(v, bool) for v in present):
            t.df[col] = series
        else:
            numbers = pd.to_numeric(series, errors="coerce")
            t.df[col] = numbers if len(present) and numbers.notna().sum() == len(present) else series
