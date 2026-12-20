"""Built-in actions on tables: taking away blanks, and fitting a line."""

from __future__ import annotations

import numpy as np

from ..table import Table
from ..units import Quantity, ureg
from . import ActionError, Setting, action


def column(t: Table, name: str):
    """A column as numbers with its unit (plain numbers: no unit)."""
    if name not in t.df.columns:
        raise ActionError(f"there's no column called {name}")
    try:
        values = t.df[name].to_numpy(dtype=float)
    except (TypeError, ValueError):
        raise ActionError(f"{name} isn't numbers") from None
    return Quantity(values, t.units.get(name, ureg.dimensionless))


@action("subtract-blanks", "Take away the blank wells' reading", shape="table",
        settings={
            "column": Setting("column", "the reading to correct", "reading"),
            "blanks": Setting("text", "the label the blank wells have", "blank"),
            "label_column": Setting("column", "the column with the labels", "label"),
        },
        columns={"blank_reading": None})
def subtract_blanks(t: Table, s, ctx):
    labels = t.df[s["label_column"]].astype(str).str.strip().str.lower()
    blank = labels == str(s["blanks"]).strip().lower()
    if not blank.any():
        raise ActionError(f"no rows have the label {s['blanks']!r} in {s['label_column']}, "
                          f"so there's no blank to take away")
    values = column(t, s["column"])
    mean_blank = values[blank.to_numpy()].mean()
    out = t.copy()
    out.df[s["column"]] = (values - mean_blank).magnitude
    out.df["blank_reading"] = mean_blank.magnitude
    if s["column"] in t.units:
        out.units["blank_reading"] = t.units[s["column"]]
    ctx.log(f"  blank: {mean_blank.magnitude:.4g} (mean of {int(blank.sum())} wells)")
    return out


@action("fit-line", "Fit a straight line", shape="result",
        settings={
            "x": Setting("column", "the column across", required=True),
            "y": Setting("column", "the column up", required=True),
        },
        columns={"slope": None, "intercept": None, "r_squared": None, "points": None})
def fit_line(t: Table, s, ctx):
    x, y = column(t, s["x"]), column(t, s["y"])
    ok = np.isfinite(x.magnitude) & np.isfinite(y.magnitude)
    if ok.sum() < 2:
        raise ActionError(f"a line needs at least two points with both {s['x']} and {s['y']}"
                          + (f" (for {_group(ctx)})" if ctx.group else ""))
    xm, ym = x.magnitude[ok], y.magnitude[ok]
    slope, intercept = np.polyfit(xm, ym, 1)
    fitted = slope * xm + intercept
    total = ((ym - ym.mean()) ** 2).sum()
    r2 = 1 - ((ym - fitted) ** 2).sum() / total if total else 1.0
    return {
        "slope": Quantity(slope, y.units / x.units),
        "intercept": Quantity(intercept, y.units),
        "r_squared": float(r2),
        "points": int(ok.sum()),
    }


def _group(ctx):
    return ", ".join(f"{k} {v}" for k, v in ctx.group.items())
