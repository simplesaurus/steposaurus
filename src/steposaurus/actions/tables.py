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


@action("growth-rate", "Find the fastest growth in a growth curve", shape="result",
        settings={
            "time": Setting("column", "the reading time", "time"),
            "reading": Setting("column", "the growth reading (OD)", "od"),
            "window": Setting("number", "how long each stretch fitted is", 120, unit="min"),
            "lowest": Setting("number", "ignore readings below", 0.01),
        },
        columns={"growth_rate": None, "doubling_time": None, "lag_time": None, "r_squared": None,
                 "highest_reading": None})
def growth_rate(t: Table, s, ctx):
    """The steepest clean stretch of ln(reading) against time, as published
    plate reader growth scripts find it: fit a line to each `window` of time
    (2 hours unless set), take the one with the best slope × √r² (so noise near the start
    doesn't win), widen it to neighbouring stretches within 10% of its slope,
    and fit those together. Lag time is where that line meets the starting
    reading."""
    time, y = column(t, s["time"]), column(t, s["reading"])
    order = np.argsort(time.magnitude)
    x, od = time.magnitude[order], y.magnitude[order]
    ok = np.isfinite(x) & np.isfinite(od) & (od >= float(s["lowest"])) & (od > 0)
    x, ln = x[ok], np.log(od[ok])
    where = f" (for {_group(ctx)})" if ctx.group else ""
    # The window is a length of time, so it means the same however often the reader read.
    span = Quantity(float(s["window"]), ureg.minute)
    span = span.to(time.units).magnitude if not time.dimensionless else span.magnitude
    step = float(np.median(np.diff(x))) if len(x) > 1 else 0
    if not step > 0:
        raise ActionError(f"needs readings at more than one time{where}")
    n = max(3, int(round(span / step)) + 1)
    if len(x) < n:
        raise ActionError(f"needs at least {n} readings above {s['lowest']}{where}; there are {len(x)}")
    slopes, scores = [], []
    for i in range(len(x) - n + 1):
        xs, ys = x[i:i + n], ln[i:i + n]
        sl, ic = np.polyfit(xs, ys, 1)
        tot = ((ys - ys.mean()) ** 2).sum()
        r2w = 1 - ((ys - (sl * xs + ic)) ** 2).sum() / tot if tot else 0.0
        slopes.append(sl)
        scores.append(sl * np.sqrt(max(r2w, 0.0)))   # a steep but noisy stretch loses to a clean one
    slopes, scores = np.array(slopes), np.array(scores)
    best = float(slopes[int(np.nanargmax(scores))])
    if not best > 0:
        raise ActionError(f"the reading never rises{where}, so there's no growth to measure")
    i0 = int(np.nanargmax(scores))
    start = end = i0
    while start > 0 and abs(slopes[start - 1] - best) <= 0.1 * best:   # neighbours within 10%
        start -= 1
    while end + 1 < len(slopes) and abs(slopes[end + 1] - best) <= 0.1 * best:
        end += 1
    i1 = end + n
    xs, ys = x[start:i1], ln[start:i1]
    slope, intercept = np.polyfit(xs, ys, 1)
    fitted = slope * xs + intercept
    total = ((ys - ys.mean()) ** 2).sum()
    r2 = 1 - ((ys - fitted) ** 2).sum() / total if total else 1.0
    lag = (ln[0] - intercept) / slope
    unit = time.units
    return {
        "growth_rate": Quantity(slope, 1 / unit),
        "doubling_time": Quantity(np.log(2) / slope, unit),
        "lag_time": Quantity(max(lag, 0.0), unit),
        "r_squared": float(r2),
        "highest_reading": Quantity(float(np.nanmax(od)), y.units),
    }
