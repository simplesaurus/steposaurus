"""Standard curves: fitting one through the standards, and reading samples off it.

Four-parameter logistic, as plate-reader software fits it:

    y = d + (a - d) / (1 + (x / c) ** b)

a is the reading at no concentration, d at very high, c the concentration
halfway between, b how steep. A linear fit is offered for assays that are
straight over their range.
"""

from __future__ import annotations

import numpy as np

from ..table import Table
from ..units import Quantity, show, ureg
from . import ActionError, Setting, action
from .tables import column

MODELS = ("four-parameter-logistic", "linear")


def logistic(x, a, b, c, d):
    return d + (a - d) / (1 + (np.abs(x) / c) ** b)


@action("fit-standard-curve", "Fit a curve through the standards", shape="result", needs="curves",
        settings={
            "x": Setting("column", "the standards' known concentrations", "concentration"),
            "y": Setting("column", "their readings", "reading"),
            "model": Setting("choice", "the curve's shape", "four-parameter-logistic", choices=MODELS),
        },
        columns={"model": None, "a": None, "b": None, "c": None, "d": None, "slope": None,
                 "intercept": None, "r_squared": None, "lowest": None, "highest": None, "picture": None})
def fit_standard_curve(t: Table, s, ctx):
    x, y = column(t, s["x"]), column(t, s["y"])
    ok = np.isfinite(x.magnitude) & np.isfinite(y.magnitude)
    xm, ym = x.magnitude[ok], y.magnitude[ok]
    if len(set(xm)) < (4 if s["model"] != "linear" else 2):
        raise ActionError(f"too few different standards to fit a {s['model']} curve "
                          f"({len(set(xm))}; it needs {4 if s['model'] != 'linear' else 2})")
    out = {"model": s["model"]}
    if s["model"] == "linear":
        slope, intercept = np.polyfit(xm, ym, 1)
        fitted = slope * xm + intercept
        out.update(slope=float(slope), intercept=float(intercept))
    else:
        from scipy.optimize import curve_fit
        pos = xm[xm > 0]
        start = [ym[np.argmin(xm)], 1.0, float(np.median(pos)) if len(pos) else 1.0, ym[np.argmax(xm)]]
        try:
            (a, b, c, d), _ = curve_fit(logistic, xm, ym, p0=start, maxfev=20000,
                                        bounds=([-np.inf, 0.01, 1e-12, -np.inf], [np.inf, 20, np.inf, np.inf]))
        except RuntimeError:
            raise ActionError("the curve couldn't be fitted to these standards: look at their "
                              "readings for a mistake, or try model: linear") from None
        fitted = logistic(xm, a, b, c, d)
        out.update(a=float(a), b=float(b), c=float(c), d=float(d))
    total = ((ym - ym.mean()) ** 2).sum()
    out["r_squared"] = float(1 - ((ym - fitted) ** 2).sum() / total) if total else 1.0
    out["lowest"] = Quantity(float(xm.min()), x.units)
    out["highest"] = Quantity(float(xm.max()), x.units)
    picture = _draw(xm, ym, out, s, x.units, y.units, ctx)
    if picture:
        out["picture"] = picture
    ctx.log(f"  {s['model']}: r² = {out['r_squared']:.4f}, standards {xm.min():g} to {xm.max():g}")
    return out


def invert(curve: dict, y):
    """Concentrations for readings y, NaN where the curve never reaches them."""
    y = np.asarray(y, dtype=float)
    if curve["model"] == "linear":
        return (y - curve["intercept"]) / curve["slope"] if curve["slope"] else np.full_like(y, np.nan)
    a, b, c, d = (float(curve[k]) for k in "abcd")
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = (a - d) / (y - d) - 1
        x = c * np.where(ratio > 0, ratio, np.nan) ** (1 / b)
    return np.where(np.isfinite(x), x, np.nan)


@action("read-off-curve", "Read concentrations off a standard curve", shape="table",
        settings={
            "curve": Setting("result", "the curve, named with as:", required=True),
            "y": Setting("column", "the readings", "reading"),
            "x": Setting("text", "the column to make", "concentration"),
        },
        columns={"concentration": None})
def read_off_curve(t: Table, s, ctx):
    curve = s["curve"]
    if not isinstance(curve, dict) or "model" not in curve:
        raise ActionError("curve: should be a curve made by fit-standard-curve, like curve: $curve")
    plain = {k: (v.magnitude if hasattr(v, "magnitude") else v) for k, v in curve.items()}
    out = t.copy()
    out.df[s["x"]] = invert(plain, column(t, s["y"]).magnitude)
    lowest = curve.get("lowest")
    if hasattr(lowest, "units") and lowest.units != ureg.dimensionless:
        out.units[s["x"]] = lowest.units
    n = int(np.isnan(out.df[s["x"]].to_numpy(dtype=float)).sum())
    if n:
        ctx.log(f"  {n} reading(s) are beyond the curve's ends, so have no {s['x']}")
    return out


def _draw(xm, ym, fit, s, xu, yu, ctx):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return None
    fig, ax = plt.subplots(figsize=(5, 3.6), dpi=150)
    ax.scatter(xm, ym, color="#2b6cb0", zorder=3, label="standards")
    lo, hi = max(xm[xm > 0].min() if (xm > 0).any() else 1e-3, 1e-12), xm.max()
    grid = np.geomspace(lo / 2, hi * 2, 200) if fit["model"] != "linear" else np.linspace(xm.min(), hi, 200)
    curve = logistic(grid, fit["a"], fit["b"], fit["c"], fit["d"]) if fit["model"] != "linear" \
        else fit["slope"] * grid + fit["intercept"]
    ax.plot(grid, curve, color="#c05621", label=f"fit (r² = {fit['r_squared']:.4f})")
    if fit["model"] != "linear":
        ax.set_xscale("log")
    unit_x, unit_y = show(xu), show(yu)
    ax.set_xlabel(s["x"] + (f" ({unit_x})" if unit_x else ""))
    ax.set_ylabel(s["y"] + (f" ({unit_y})" if unit_y else ""))
    ax.legend(frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    path = ctx.output("standard-curve.png")
    fig.savefig(path)
    plt.close(fig)
    return path
