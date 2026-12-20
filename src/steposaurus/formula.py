"""Formulas in step blocks: `cfu_per_ml = colonies * dilution / $volume_plated`.

Python's syntax, as in pandas' DataFrame.eval, but never handed to Python to
run: the expression is parsed, checked to hold only arithmetic, comparisons,
names and the functions below, and worked out here, a whole column at a time,
with units carried through (so mL and µL combine, and mL and mm don't).

- a bare name is a column: `colonies`
- `$name` is an input or a named result: `$volume_plated`, `$curve.lowest`
  (pandas writes these `@name`; YAML won't take a value starting with `@`)
- text in quotes is text: `label == "standard"`; `""` is a blank cell
- `column[test]` picks the rows that pass, inside a function:
  `first(ct[target == $reference_gene])` (the reference gene's Ct, for each
  sample with `for-each: sample`)
- dates: `year(date)`, `month(date)`, `day(date)`, `hour(date)`, and
  `date(when)` for the day alone
"""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass, field

import numpy as np
import pint

from .run_errors import BLANK
from .units import Quantity, ureg
from .units import show as show_unit

REF_PREFIX = "__ref__"
_REF = re.compile(r"(\"[^\"]*\"|'[^']*')|\$([A-Za-z_][A-Za-z0-9_]*)")

DATES = {"year", "month", "day", "hour", "date"}
ELEMENTWISE = {"log", "log2", "log10", "exp", "sqrt", "abs", "round"} | DATES
AGGREGATES = {"mean", "median", "sum", "min", "max", "std", "count", "first", "last"}
FUNCTIONS = ELEMENTWISE | AGGREGATES

_ARITH = (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)
_COMPARE = (ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Eq, ast.NotEq)
_OP_WORD = {ast.Add: "add", ast.Sub: "subtract", ast.Mult: "multiply", ast.Div: "divide",
            ast.Pow: "raise", ast.Mod: "take the remainder of"}


class FormulaError(ValueError):
    """Something wrong with a formula, in words for its author."""


@dataclass
class Formula:
    text: str                       # as written
    target: str | None              # `name =` part, if any
    tree: ast.AST                   # the expression
    columns: set[str] = field(default_factory=set)
    refs: set[str] = field(default_factory=set)        # $names, without the $
    functions: set[str] = field(default_factory=set)

    @property
    def aggregates(self) -> set[str]:
        return self.functions & AGGREGATES


def parse(text: str, assignment: bool | None = None) -> Formula:
    """Read and check a formula.

    assignment: True needs `name = ...` (calculate, summarise); False forbids
    it (filters); None allows either.
    """
    if not isinstance(text, str) or not text.strip():
        raise FormulaError("the formula is empty")
    src = _REF.sub(lambda m: m.group(1) or REF_PREFIX + m.group(2), text.strip())
    if "@" in src:
        raise FormulaError("inputs are written with $, not @ (like $volume_plated)")
    target = None
    m = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)\s*(.*)$", src, re.S)
    if m:
        target, src = m.group(1), m.group(2)
        if target.startswith(REF_PREFIX):
            raise FormulaError("a formula makes a column; it can't change an input ($...)")
    if assignment is True and target is None:
        raise FormulaError("needs a name for the result first, like `cfu_per_ml = colonies * dilution`")
    if assignment is False and target is not None:
        raise FormulaError("is a test, not a calculation: use ==, <, > and so on, not =")
    try:
        tree = ast.parse(src, mode="eval").body
    except SyntaxError as e:
        raise FormulaError(f"isn't a formula Steposaurus can read ({e.msg})") from None
    f = Formula(text=text.strip(), target=target, tree=tree)
    _check(tree, f)
    return f


def _check(n: ast.AST, f: Formula) -> None:
    if isinstance(n, ast.Constant):
        if not isinstance(n.value, (int, float, str, bool)) or n.value is None:
            raise FormulaError(f"{n.value!r} can't be used in a formula")
    elif isinstance(n, ast.Name):
        if n.id.startswith(REF_PREFIX):
            f.refs.add(n.id[len(REF_PREFIX):])
        else:
            f.columns.add(n.id)   # a column, even one named like a function (date, day…)
    elif isinstance(n, ast.Attribute):
        if not (isinstance(n.value, ast.Name) and n.value.id.startswith(REF_PREFIX)):
            raise FormulaError("only a named result's details can be used with a dot, like $curve.lowest")
        f.refs.add(n.value.id[len(REF_PREFIX):])
    elif isinstance(n, ast.BinOp):
        if not isinstance(n.op, _ARITH):
            raise FormulaError("only + - * / ** and % can be used for arithmetic")
        _check(n.left, f), _check(n.right, f)
    elif isinstance(n, ast.UnaryOp):
        if not isinstance(n.op, (ast.USub, ast.UAdd, ast.Not)):
            raise FormulaError("that operator can't be used in a formula")
        _check(n.operand, f)
    elif isinstance(n, ast.BoolOp):
        for v in n.values:
            _check(v, f)
    elif isinstance(n, ast.Compare):
        if not all(isinstance(o, _COMPARE) for o in n.ops):
            raise FormulaError("only < <= > >= == and != can compare")
        _check(n.left, f)
        for c in n.comparators:
            _check(c, f)
    elif isinstance(n, ast.Call):
        if not isinstance(n.func, ast.Name) or n.func.id not in FUNCTIONS:
            name = n.func.id if isinstance(n.func, ast.Name) else "that"
            raise FormulaError(f"{name}() isn't a function formulas can use; they can use "
                               + ", ".join(sorted(FUNCTIONS)))
        if n.keywords or len(n.args) != 1:
            raise FormulaError(f"{n.func.id}() takes one thing, like {n.func.id}(area)")
        f.functions.add(n.func.id)
        arg = n.args[0]
        if isinstance(arg, ast.Subscript):
            if n.func.id not in AGGREGATES:
                raise FormulaError(f"rows can be picked with [...] only inside {', '.join(sorted(AGGREGATES))}")
            _check_pick(arg, f)
        else:
            _check(arg, f)
    elif isinstance(n, ast.Subscript):
        if isinstance(n.slice, ast.Slice):
            raise FormulaError("part of a text can't be cut out with [:]; for part of a date, "
                               "use year(), month(), day(), hour() or date()")
        raise FormulaError("column[test] picks rows, so it goes inside a function that makes one "
                           "number of them, like first(ct[target == \"GAPDH\"]) or mean(area[day == 1])")
    else:
        raise FormulaError("only numbers, names, $inputs, arithmetic, comparisons and functions can be used")


def _check_pick(n: ast.Subscript, f: Formula) -> None:
    if not isinstance(n.value, ast.Name) or n.value.id.startswith(REF_PREFIX):
        raise FormulaError("rows are picked from a column, like ct[target == \"GAPDH\"]")
    if isinstance(n.slice, ast.Slice):
        raise FormulaError("rows are picked with a test, like ct[target == \"GAPDH\"]")
    f.columns.add(n.value.id)
    _check(n.slice, f)


# --- working it out --------------------------------------------------------

def evaluate(f: Formula, columns: dict, refs: dict):
    """Work out f over columns (name -> Quantity array or numpy array of text).

    refs maps $names to values (a Quantity, text, or an object with
    attributes for $name.detail). Aggregates work over the whole of what's
    given, so a caller works out a formula group by group for `for-each`.
    """
    with warnings.catch_warnings(), np.errstate(divide="ignore", invalid="ignore"):
        warnings.simplefilter("ignore")
        try:
            value = _eval(f.tree, columns, refs)
        except pint.errors.DimensionalityError as e:
            raise FormulaError(f"the units don't go together: {_dim_words(e)}") from None
    return _blank_infinities(value)


def _eval(n, cols, refs):
    if isinstance(n, ast.Constant):
        v = n.value
        return Quantity(float(v), ureg.dimensionless) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    if isinstance(n, ast.Name):
        if n.id.startswith(REF_PREFIX):
            name = n.id[len(REF_PREFIX):]
            if name not in refs:
                raise FormulaError(f"there's no input or result called ${name}")
            if refs[name] is BLANK:
                raise FormulaError(f"${name} was left blank")
            return refs[name]
        if n.id not in cols:
            raise FormulaError(f"there's no column called {n.id}")
        return cols[n.id]
    if isinstance(n, ast.Attribute):
        base = _eval(n.value, cols, refs)
        try:
            return base[n.attr] if isinstance(base, dict) else getattr(base, n.attr)
        except (KeyError, AttributeError):
            raise FormulaError(f"${n.value.id[len(REF_PREFIX):]} has no detail called {n.attr}") from None
    if isinstance(n, ast.BinOp):
        a, b = _eval(n.left, cols, refs), _eval(n.right, cols, refs)
        _numeric(a, n), _numeric(b, n)
        try:
            if isinstance(n.op, ast.Pow):
                if not _dimensionless(b):
                    raise FormulaError("a power must be a plain number, like ** 2")
                exp = np.asarray(b.to(ureg.dimensionless).magnitude, dtype=float)
                if np.nanmax(np.abs(exp), initial=0) > 64:
                    raise FormulaError("powers above 64 aren't allowed")
                if exp.size == 1:
                    return a ** float(exp)
                if not _dimensionless(a):   # a unit to a different power in each row has no one unit
                    raise FormulaError("a number with a unit can only be raised to one power, not a column")
                return Quantity(np.power(np.asarray(a.to(ureg.dimensionless).magnitude, dtype=float), exp),
                                ureg.dimensionless)
            return {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
                    ast.Div: lambda: a / b, ast.Mod: lambda: a % b}[type(n.op)]()
        except pint.errors.DimensionalityError:
            raise FormulaError(f"can't {_OP_WORD[type(n.op)]} {_unit_words(a)} and {_unit_words(b)}") from None
    if isinstance(n, ast.UnaryOp):
        v = _eval(n.operand, cols, refs)
        if isinstance(n.op, ast.Not):
            return np.logical_not(_truth(v))
        _numeric(v, n)
        return -v if isinstance(n.op, ast.USub) else v
    if isinstance(n, ast.BoolOp):
        vals = [_truth(_eval(v, cols, refs)) for v in n.values]
        op = np.logical_and if isinstance(n.op, ast.And) else np.logical_or
        out = vals[0]
        for v in vals[1:]:
            out = op(out, v)
        return out
    if isinstance(n, ast.Compare):
        left = _eval(n.left, cols, refs)
        result = None
        for op, comp in zip(n.ops, n.comparators):
            right = _eval(comp, cols, refs)
            r = _compare(op, left, right)
            result = r if result is None else np.logical_and(result, r)
            left = right
        return result
    if isinstance(n, ast.Call):
        arg = n.args[0]
        if isinstance(arg, ast.Subscript):
            v = _eval(arg.value, cols, refs)
            keep = _truth(_eval(arg.slice, cols, refs))
            data = v.magnitude if isinstance(v, pint.Quantity) else v
            data = np.atleast_1d(np.asarray(data))
            keep = np.broadcast_to(np.atleast_1d(keep), data.shape)
            v = Quantity(data[keep], v.units) if isinstance(v, pint.Quantity) else data[keep]
        else:
            v = _eval(arg, cols, refs)
        return _function(n.func.id, v)
    raise FormulaError("that can't be worked out")


def _numeric(v, n):
    if not isinstance(v, pint.Quantity):
        raise FormulaError("can't do arithmetic with text")


def _dimensionless(v) -> bool:
    return isinstance(v, pint.Quantity) and v.dimensionless


def _truth(v):
    if isinstance(v, pint.Quantity):
        raise FormulaError("and, or and not join tests (like a > 1 and b < 2), not numbers")
    return np.asarray(v, dtype=bool)


def _compare(op, a, b):
    ops = {ast.Lt: np.less, ast.LtE: np.less_equal, ast.Gt: np.greater, ast.GtE: np.greater_equal,
           ast.Eq: np.equal, ast.NotEq: np.not_equal}
    qa, qb = isinstance(a, pint.Quantity), isinstance(b, pint.Quantity)
    if qa and qb:
        try:
            b = b.to(a.units)
        except pint.errors.DimensionalityError:
            raise FormulaError(f"can't compare {_unit_words(a)} with {_unit_words(b)}") from None
        return ops[type(op)](np.asarray(a.magnitude), np.asarray(b.magnitude))
    if (qa or qb) and isinstance(b if qa else a, str) and (b if qa else a) == "" and type(op) in (ast.Eq, ast.NotEq):
        blank = np.isnan(np.asarray((a if qa else b).magnitude, dtype=float))   # a blank cell
        return blank if type(op) is ast.Eq else ~blank
    a_blank, b_blank = isinstance(a, str) and a == "", isinstance(b, str) and b == ""
    if not (qa or qb) and (a_blank or b_blank) and type(op) in (ast.Eq, ast.NotEq):
        other = np.asarray(a if b_blank else b, dtype=object)
        blank = np.vectorize(lambda x: _missing(x) or (isinstance(x, str) and not x.strip()), otypes=[bool])(other)
        return blank if type(op) is ast.Eq else ~blank
    if qa or qb:
        if type(op) in (ast.Eq, ast.NotEq):
            return np.full(np.shape(a.magnitude if qa else b.magnitude), type(op) is ast.NotEq)
        raise FormulaError("can't compare a number with text")
    if type(op) not in (ast.Eq, ast.NotEq):
        raise FormulaError("text can only be compared with == and !=")
    return ops[type(op)](np.asarray(a, dtype=object), np.asarray(b, dtype=object))


def _function(name, v):
    if name in DATES:
        return _date_part(name, v)
    if name == "count":
        data = v.magnitude if isinstance(v, pint.Quantity) else v
        arr = np.atleast_1d(np.asarray(data, dtype=object))
        return Quantity(float(sum(1 for x in arr if not _missing(x))), ureg.dimensionless)
    if name in ("first", "last"):
        data = v.magnitude if isinstance(v, pint.Quantity) else v
        arr = np.atleast_1d(np.asarray(data))
        if arr.size == 0:
            return Quantity(np.nan, v.units) if isinstance(v, pint.Quantity) else None
        item = arr[0] if name == "first" else arr[-1]
        return Quantity(item, v.units) if isinstance(v, pint.Quantity) else item
    if not isinstance(v, pint.Quantity):
        raise FormulaError(f"{name}() needs numbers, not text")
    mag, unit = np.asarray(v.magnitude, dtype=float), v.units
    if name in AGGREGATES:
        fn = {"mean": np.nanmean, "median": np.nanmedian, "sum": np.nansum, "min": np.nanmin,
              "max": np.nanmax, "std": lambda x: np.nanstd(x, ddof=1) if np.sum(~np.isnan(x)) > 1 else np.nan}[name]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            out = fn(mag) if mag.size else np.nan
        return Quantity(float(out), unit)
    if name in ("abs", "round"):
        return Quantity((np.abs if name == "abs" else np.round)(mag), unit)
    if name == "sqrt":
        return np.sqrt(v)
    if not v.dimensionless:
        raise FormulaError(f"{name}() needs a plain number, not {_unit_words(v)}")
    plain = np.asarray(v.to(ureg.dimensionless).magnitude, dtype=float)
    fn = {"log": np.log, "log2": np.log2, "log10": np.log10, "exp": np.exp}[name]
    return Quantity(fn(plain), ureg.dimensionless)


def _date_part(name, v):
    import pandas as pd
    if isinstance(v, pint.Quantity):
        raise FormulaError(f"{name}() needs a date, not a number")
    arr = np.atleast_1d(np.asarray(v, dtype=object))
    when = pd.to_datetime(pd.Series(arr), errors="coerce", format="mixed")
    bad = [x for x, w in zip(arr, when) if pd.isna(w) and not _missing(x) and str(x).strip()]
    if bad:
        raise FormulaError(f"{name}() needs dates, and {bad[0]!r} isn't one")
    if name == "date":
        out = np.array([None if pd.isna(w) else w.strftime("%Y-%m-%d") for w in when], dtype=object)
        return out if np.ndim(v) else out[0]
    nums = getattr(when.dt, name).to_numpy(dtype=float, na_value=np.nan)
    return Quantity(nums if np.ndim(v) else float(nums[0]), ureg.dimensionless)


def _missing(x) -> bool:
    return x is None or (isinstance(x, float) and np.isnan(x))


def _blank_infinities(v):
    """Dividing by zero leaves a blank, not infinity."""
    if isinstance(v, pint.Quantity):
        mag = np.asarray(v.magnitude, dtype=float)
        if np.isinf(mag).any():
            mag = np.where(np.isinf(mag), np.nan, mag)
            return Quantity(mag if mag.ndim else float(mag), v.units)
    return v


def _unit_words(v) -> str:
    if not isinstance(v, pint.Quantity):
        return "text"
    u = show_unit(v.units)
    return u if u else "a plain number"


def _dim_words(e: pint.errors.DimensionalityError) -> str:
    return f"{show_unit(ureg.Unit(str(e.units1)))} and {show_unit(ureg.Unit(str(e.units2)))}" \
        if getattr(e, "units1", None) else str(e)
