"""A table of items (wells, plates, images, samples) with each column's unit.

The formula and filter steps work on it:

    calculate   adds columns, keeping every row          (pandas: assign / transform)
    summarise   one row per group                        (groupby().agg)
    keep-only   keeps the rows a test is true for        (boolean filter)
    skip        leaves out the rows a test is true for
    flag        marks the rows a test is true for, keeping them

each with `where:` (only some rows), `for-each:` (group by columns) and
`order-by:` (order within each group, for first() and last()). Rows left out
are kept, with the step and the reason, so the results can list them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pint

from . import formula as fm
from .units import Quantity, ureg


@dataclass
class Table:
    df: pd.DataFrame
    units: dict = field(default_factory=dict)      # column -> pint Unit, for number columns
    left_out: list = field(default_factory=list)   # {"row": {...}, "step": ..., "reason": ...}

    @classmethod
    def from_records(cls, records: list[dict], units: dict | None = None) -> "Table":
        return cls(pd.DataFrame.from_records(records), dict(units or {}))

    def copy(self) -> "Table":
        return Table(self.df.copy(), dict(self.units), list(self.left_out))

    def unit_of(self, column: str):
        return self.units.get(column)

    def quantity_column(self, column: str):
        return Quantity(self.df[column].to_numpy(dtype=float), self.units[column])

    # -- formula plumbing --

    def _columns(self, idx) -> dict:
        sub = self.df.loc[idx]
        out = {}
        for c in sub.columns:
            if c in self.units:
                out[c] = Quantity(sub[c].to_numpy(dtype=float), self.units[c])
            elif pd.api.types.is_numeric_dtype(sub[c]) and not pd.api.types.is_bool_dtype(sub[c]):
                out[c] = Quantity(sub[c].to_numpy(dtype=float), ureg.dimensionless)
            else:
                out[c] = sub[c].to_numpy(dtype=object)
        return out

    def _groups(self, idx, for_each, order_by):
        """Lists of row labels, one per group, each in order_by order."""
        rows = self.df.loc[idx]
        if order_by:
            rows = rows.sort_values(list(order_by), kind="stable")
        if not for_each:
            return [list(rows.index)]
        missing = [c for c in for_each if c not in self.df.columns]
        if missing:
            raise fm.FormulaError(f"for-each: there's no column called {missing[0]}")
        return [list(g.index) for _, g in rows.groupby(list(for_each), sort=False, dropna=False)]

    def _mask(self, where, refs):
        if where is None:
            return self.df.index
        f = where if isinstance(where, fm.Formula) else fm.parse(where, assignment=False)
        result = fm.evaluate(f, self._columns(self.df.index), refs)
        if isinstance(result, pint.Quantity):
            raise fm.FormulaError("where: needs a test (like label == \"standard\")")
        return self.df.index[np.asarray(result, dtype=bool)]


def _as_list(v):
    if v is None:
        return []
    return [v] if isinstance(v, str) else list(v)


def _order(t: Table, f: fm.Formula, order_by) -> list:
    """order-by's columns that exist yet: a step's own formulas can make them."""
    wanted = _as_list(order_by)
    missing = [c for c in wanted if c not in t.df.columns]
    if missing and f.aggregates & {"first", "last"}:
        raise fm.FormulaError(f"order-by: there's no column called {missing[0]} yet")
    return [c for c in wanted if c in t.df.columns]


def calculate(t: Table, formulas, refs: dict, for_each=None, order_by=None, where=None) -> Table:
    out = t.copy()
    for text in _as_list(formulas):
        f = text if isinstance(text, fm.Formula) else fm.parse(text, assignment=True)
        idx = out._mask(where, refs)
        values = pd.Series(np.nan, index=out.df.index, dtype=object)
        unit = None
        numeric = None
        for rows in out._groups(idx, _as_list(for_each), _order(out, f, order_by)):
            if not rows:
                continue
            r = fm.evaluate(f, out._columns(rows), refs)
            is_q = isinstance(r, pint.Quantity)
            if numeric is None:
                numeric = is_q
            if is_q:
                if unit is None:
                    unit = r.units
                mag = np.asarray(r.to(unit).magnitude, dtype=float)
            else:
                mag = np.asarray(r, dtype=object)
            mag = np.broadcast_to(mag, (len(rows),)) if mag.ndim == 0 or mag.size == 1 else mag
            if len(mag) != len(rows):
                raise fm.FormulaError(f"{f.target}: the formula made {len(mag)} values for {len(rows)} rows")
            values.loc[rows] = list(mag)
        if numeric:
            column = pd.to_numeric(values, errors="coerce")
            one = Quantity(1.0, unit)
            if one.dimensionless and unit != ureg.dimensionless:  # mL / µL: a plain number
                column, unit = column * one.to(ureg.dimensionless).magnitude, ureg.dimensionless
            out.df[f.target] = column
            out.units[f.target] = unit
        else:
            out.df[f.target] = values.infer_objects()
            out.units.pop(f.target, None)
    return out


def summarise(t: Table, formulas, refs: dict, for_each=None, order_by=None, where=None) -> Table:
    keys = _as_list(for_each)
    idx = t._mask(where, refs)
    parsed = [f if isinstance(f, fm.Formula) else fm.parse(f, assignment=True) for f in _as_list(formulas)]
    rows_out, units = [], {k: t.units[k] for k in keys if k in t.units}
    for rows in t._groups(idx, keys, _as_list(order_by)):
        if not rows:
            continue
        record = {k: t.df.loc[rows[0], k] for k in keys}
        cols = t._columns(rows)
        for f in parsed:
            r = fm.evaluate(f, cols, refs)
            data = r.magnitude if isinstance(r, pint.Quantity) else r
            if np.ndim(data) and np.size(data) != 1:
                raise fm.FormulaError(f"{f.target}: summarise needs one value for each group; "
                                      f"use mean(), sum(), first() or the like")
            value = np.asarray(data).reshape(-1)[0] if np.ndim(data) else data
            if isinstance(r, pint.Quantity):
                units.setdefault(f.target, r.units)
                value = float(Quantity(value, r.units).to(units[f.target]).magnitude)
            record[f.target] = value
            cols[f.target] = r  # later formulas in the same step can use it
        rows_out.append(record)
    return Table(pd.DataFrame.from_records(rows_out, columns=keys + [f.target for f in parsed]), units, list(t.left_out))


def filter_rows(t: Table, kind: str, test, reason: str, refs: dict, step: str = "", where=None) -> Table:
    """keep-only, skip or flag."""
    f = test if isinstance(test, fm.Formula) else fm.parse(test, assignment=False)
    idx = t._mask(where, refs)
    result = fm.evaluate(f, t._columns(idx), refs)
    if isinstance(result, pint.Quantity):
        raise fm.FormulaError(f"{kind}: needs a test (like colonies > 300), not a number")
    hit = pd.Series(False, index=t.df.index)
    hit.loc[idx] = np.asarray(result, dtype=bool)
    out = t.copy()
    if kind == "flag":
        if "flag" not in out.df.columns:
            out.df["flag"] = ""
        out.df.loc[hit, "flag"] = [(old + "; " if old else "") + reason for old in out.df.loc[hit, "flag"]]
        return out
    drop = ~hit if kind == "keep-only" else hit
    for _, row in out.df[drop].iterrows():
        out.left_out.append({"row": row.to_dict(), "step": step, "reason": reason})
    out.df = out.df[~drop].reset_index(drop=True)
    return out
