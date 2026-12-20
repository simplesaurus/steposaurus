"""The check: everything wrong with a pipeline file, before anything runs.

Each problem has the line it's on, and is an error (the pipeline can't run)
or a warning (it can, but probably not as meant). Nothing is installed or
run; actions are checked against what their files declare, when known.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import formula as fm
from .pipeline import Block, Pipeline
from .units import UnitError, quantity, unit

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
CWL_TYPES = {"boolean", "int", "long", "float", "double", "string", "enum", "File", "Directory", "secret"}
NUMBER_TYPES = {"int", "long", "float", "double"}
FORMS = {"plate-map", "sample-sheet"}
INPUT_KEYS = {"label", "type", "default", "format", "unit", "names", "columns", "pairs", "form",
              "wells", "labels", "symbols", "doc", "optional", "value", "key", "env"}
MAIN_KEYS = ("action", "calculate", "summarise", "keep-only", "skip", "flag", "ask", "python")
FILTERS = ("keep-only", "skip", "flag")
SHARED_KEYS = {"in", "as", "where", "for-each", "order-by"}
NON_ACTION_KEYS = {
    "calculate": SHARED_KEYS, "summarise": SHARED_KEYS,
    "keep-only": SHARED_KEYS | {"reason"}, "skip": SHARED_KEYS | {"reason"}, "flag": SHARED_KEYS | {"reason"},
    "ask": {"show", "in"},
}
RESULT_KEYS = {"save", "show", "chart", "report"}
CHART_KEYS = {"data", "mark", "x", "y", "colour", "color", "title"}
TEMPLATE_PART = re.compile(r"\{([^{}:!]*)(?:[:!][^{}]*)?\}")


@dataclass
class Problem:
    line: int
    message: str
    severity: str = "error"     # error or warning
    heading: str = ""

    def __str__(self) -> str:
        where = f"line {self.line}" + (f" ({self.heading})" if self.heading else "")
        return f"{where}: {self.severity}: {self.message}"


def check(p: Pipeline, actions: dict | None = None) -> list[Problem]:
    """Problems in p. actions: known action names -> {setting: spec}; None if unknown."""
    problems: list[Problem] = []

    def say(block_or_line, message, severity="error"):
        if isinstance(block_or_line, Block):
            problems.append(Problem(block_or_line.line, message, severity, block_or_line.heading))
        else:
            problems.append(Problem(block_or_line, message, severity))

    for b in p.blocks:
        if b.error:
            say(b, f"this {b.kind} block {b.error}")

    inputs = _check_inputs(p, say)
    from .packs import problems as pack_problems
    for b in p.blocks_of("packs"):
        if not b.error:
            for message in pack_problems(b.data["packs"]):
                say(b, message)
            for e in b.data["packs"]:
                t = e.get("token") if isinstance(e, dict) else None
                if t and str(inputs.get(str(t), {}).get("type", "")).rstrip("?") != "secret":
                    say(b, f"packs: token: {t} should name a secret input (type: secret)")
    named = set(inputs)                    # $names available so far
    columns = _starting_columns(p)         # None when not known
    summarised = False

    for section in p.sections:
        steps = [b for b in section.blocks if b.kind == "step" and not b.error]
        if steps and not section.text:
            say(steps[0], "this step has no sentence saying what it does: add one under the heading, "
                          "for the people who read the pipeline", "warning")
        for b in steps:
            columns, named, summarised = _check_step(b, inputs, named, columns, summarised, actions, say)

    for b in p.blocks_of("results"):
        if not b.error:
            _check_results(b, named, say)
    reports = p.blocks_of("report")
    for b in reports[1:]:
        say(b, "there's already a ```report block: a pipeline has one report")
    for b in reports[:1]:
        from .report import problems as report_problems
        for message in report_problems(b.data["template"]):
            say(b, message)

    if not p.steps:
        problems.append(Problem(1, "there are no ```step blocks, so there's nothing to run", "warning"))
    return sorted(problems, key=lambda x: (x.line, x.severity != "error"))


# --- inputs ---------------------------------------------------------------

def _check_inputs(p: Pipeline, say) -> dict:
    found = {}
    for b in p.blocks_of("inputs"):
        for name, spec in b.data.items():
            name = str(name)
            if not NAME.match(name):
                say(b, f"input {name!r}: names are letters, digits and _, starting with a letter "
                       f"(so formulas can use ${name})")
            if name in found:
                say(b, f"input {name} is given twice")
            if not isinstance(spec, dict):
                say(b, f"input {name}: needs settings under it (at least label and type)")
                continue
            found[name] = spec
            for key in set(spec) - INPUT_KEYS:
                say(b, f"input {name}: {key!r} isn't an input setting ({', '.join(sorted(INPUT_KEYS))})", "warning")
            if not spec.get("label"):
                say(b, f"input {name}: needs a label, the words the form shows the person running it")
            kind, form = str(spec.get("type", "")).rstrip("?").removesuffix("[]"), spec.get("form")
            if not kind and not form:
                say(b, f"input {name}: needs a type ({', '.join(sorted(CWL_TYPES))}) or a form ({', '.join(sorted(FORMS))})")
            elif kind and kind not in CWL_TYPES:
                say(b, f"input {name}: {kind!r} isn't a type; types are {', '.join(sorted(CWL_TYPES))}")
            if form and form not in FORMS:
                say(b, f"input {name}: {form!r} isn't a form; forms are {', '.join(sorted(FORMS))}")
            if kind == "enum":
                symbols = spec.get("symbols")
                if not isinstance(symbols, list) or not symbols:
                    say(b, f"input {name}: a choice (enum) needs symbols, the things to choose from")
                elif "default" in spec and spec["default"] not in symbols:
                    say(b, f"input {name}: the default {spec['default']!r} isn't one of its symbols")
            if "unit" in spec:
                if kind not in NUMBER_TYPES:
                    say(b, f"input {name}: only numbers have units")
                try:
                    unit(spec["unit"])
                except UnitError as e:
                    say(b, f"input {name}: {e}")
            if "default" in spec and kind in NUMBER_TYPES:
                try:
                    q = quantity(spec["default"], spec.get("unit"))
                    if spec.get("unit") and q.dimensionality != unit(spec["unit"]).dimensionality:
                        say(b, f"input {name}: the default {spec['default']!r} isn't in {spec['unit']}")
                except UnitError as e:
                    say(b, f"input {name}: default: {e}")
            if kind == "secret" and "default" in spec:
                say(b, f"input {name}: a secret can't have a default (it would be in the file for anyone to read)")
            if kind != "secret" and ("key" in spec or "env" in spec):
                say(b, f"input {name}: key and env are for secret inputs", "warning")
            if "names" in spec:
                parts = TEMPLATE_PART.findall(str(spec["names"]))
                if kind not in ("Directory", "File"):
                    say(b, f"input {name}: names is for a folder of files, with the parts in braces, "
                           f"like \"{{well}}_t{{time_point}}.tif\", or one file's name")
                for part in parts:
                    if not NAME.match(part):
                        say(b, f"input {name}: {{{part}}} in names: a part's name is letters, digits and _")
                if spec.get("pairs") and spec["pairs"] not in parts:
                    say(b, f"input {name}: pairs: {spec['pairs']!r} isn't one of the parts in names")
            elif spec.get("pairs"):
                say(b, f"input {name}: pairs needs names, saying which part of the file name differs")
    return found


def _starting_columns(p: Pipeline):
    """The columns known before any step runs; None when they can't be known.

    A folder of files without a names template has columns only its files
    can say (a photo's rating, an image's size), so then nothing is checked.
    """
    cols = set()
    for spec in p.inputs.values():
        if not isinstance(spec, dict):
            continue
        if str(spec.get("type", "")).startswith("Directory") and "names" not in spec:
            return None
        if str(spec.get("type", "")).startswith("File") and not spec.get("columns"):
            return None  # a sheet whose columns aren't declared (a plate reader's export)
        cols |= set(TEMPLATE_PART.findall(str(spec.get("names", ""))))
        c = spec.get("columns") or []
        cols |= set(c if isinstance(c, list) else c.keys() if isinstance(c, dict) else [])
        if spec.get("form") == "plate-map":
            cols |= {"well", "label"} | set(spec.get("columns") or [])
    return cols


# --- steps ----------------------------------------------------------------

def _check_step(b: Block, inputs, named, columns, summarised, actions, say):
    d = b.data
    mains = [k for k in MAIN_KEYS if k in d]
    if not mains:
        say(b, f"a step needs one of: {', '.join(MAIN_KEYS)}")
        return columns, named, summarised
    if len(mains) > 1:
        say(b, f"a step does one thing: this one has both {mains[0]} and {mains[1]}; split it into two blocks")
    kind = mains[0]

    for key in ("for-each", "order-by"):
        for c in _list(d.get(key)):
            if not isinstance(c, str) or not NAME.match(c):
                say(b, f"{key}: {c!r} should be a column's name")
            elif columns is not None and c not in columns and key == "for-each":
                say(b, f"for-each: there's no column called {c} here")

    if "in" in d:
        ref = str(d["in"])
        if not ref.startswith("$") or ref[1:] not in named:
            say(b, "in: should be $ and the name of an earlier result (as:), like in: $fit")
        columns = None  # a named result's columns aren't tracked yet
    if "as" in d:
        if not isinstance(d["as"], str) or not NAME.match(d["as"]):
            say(b, "as: should be a name (letters, digits and _)")
        elif d["as"] in named:
            say(b, f"as: ${d['as']} is already the name of an input or an earlier result")

    refs_ok = named | {d["as"]} if isinstance(d.get("as"), str) else named
    if "where" in d:
        _formula(b, d["where"], False, "where", named, columns, say)

    if kind == "python":
        from .pyblock import read_block
        py = read_block(str(d["python"]), b.line)
        for problem in py.problems:
            say(b, problem)
        if not py.about:
            say(b, "Python: start the block with a comment saying what it does, for the people who run it",
                "warning")
        if py.shape == "table" or py.adds is None:
            columns = None          # what it makes can't be known before it runs
        elif columns is not None:
            columns = columns | set(py.adds)
    elif kind == "action":
        _check_action(b, d, actions, named, say, columns)
        columns = _action_columns(d, actions, columns)
    elif kind in ("calculate", "summarise"):
        made = []
        for text in _list(d[kind]):
            f = _formula(b, text, True, kind, named, columns, say)
            if f:
                made.append(f.target)
                if columns is not None:
                    columns = columns | {f.target}
                if kind == "summarise" and not f.aggregates and d.get("for-each"):
                    say(b, f"summarise: {f.target} needs mean(), sum(), first() or the like, "
                           f"to make one value for each group", "warning")
        _unknown_keys(b, d, kind, say)
        if kind == "summarise":
            columns = set(_list(d.get("for-each"))) | set(made)
            summarised = True
    elif kind in FILTERS:
        if not str(d.get("reason") or "").strip():
            say(b, f"{kind}: needs a reason, said in the results beside each item it {'marks' if kind == 'flag' else 'leaves out'}")
        _formula(b, d[kind], False, kind, named, columns, say, after_summarise=summarised)
        _unknown_keys(b, d, kind, say)
    elif kind == "ask":
        if not isinstance(d["ask"], str) or not d["ask"].strip():
            say(b, "ask: needs the question to show, like ask: Does the curve look right?")
        if "show" in d and isinstance(d["show"], str) and d["show"].startswith("$") and d["show"][1:] not in named:
            say(b, f"show: there's no input or result called {d['show']}")
        _unknown_keys(b, d, kind, say)

    return columns, refs_ok, summarised


def _formula(b, text, assignment, key, named, columns, say, after_summarise=False):
    try:
        f = fm.parse(str(text), assignment=assignment)
    except fm.FormulaError as e:
        say(b, f"{key}: {text!r} {e}" if str(e).startswith(("is", "needs")) else f"{key}: {e}")
        return None
    for r in sorted(f.refs - named):
        say(b, f"{key}: there's no input or earlier result called ${r}")
    if columns is not None:
        for c in sorted(f.columns - columns):
            hint = " (summarise above leaves only its groups and results)" if after_summarise else ""
            say(b, f"{key}: there's no column called {c} here{hint}"
                   + _did_you_mean(c, columns | {"$" + n for n in named}))
    return f


def _check_action(b, d, actions, named, say, columns=None):
    name = d.get("action")
    for key, value in d.items():
        if isinstance(value, str) and value.startswith("$") and NAME.match(value[1:].split(".")[0]) \
                and value[1:].split(".")[0] not in named:
            say(b, f"{key}: there's no input or earlier result called {value}")
    if actions is None:
        return
    if name not in actions:
        say(b, f"action: there's no action called {name!r}" + _did_you_mean(str(name), set(actions)))
        return
    spec = actions[name] or {}
    declared = spec.get("settings", {})
    for key in sorted(set(d) - SHARED_KEYS - {"action"}):
        if key not in declared:
            say(b, f"{name} has no setting called {key!r}" + _did_you_mean(key, set(declared)))
            continue
        _check_setting(b, name, key, d[key], declared[key] or {}, columns, say)
    for key, s in declared.items():
        if isinstance(s, dict) and s.get("required") and key not in d:
            say(b, f"{name} needs {key}" + (f" ({s['label']})" if s.get("label") else ""))
    if spec.get("shape") == "result" and not isinstance(d.get("as"), str):
        say(b, f"{name} makes a new result (it doesn't change the items), so it needs as: and a name "
               f"for it, like as: {name.split('-')[-1]}")


def _check_setting(b, name, key, value, s: dict, columns, say):
    if isinstance(value, str) and value.startswith("$"):
        return  # an input or result: its value is checked when it runs
    kind = str(s.get("type", "")).rstrip("?")
    if s.get("symbols") and value not in s["symbols"]:
        say(b, f"{name}: {key}: {value!r} isn't one of {', '.join(map(str, s['symbols']))}")
    elif kind == "column" and columns is not None and str(value) not in columns:
        say(b, f"{name}: {key}: there's no column called {value} here" + _did_you_mean(str(value), columns))
    elif kind == "yes-no" and not isinstance(value, bool):
        say(b, f"{name}: {key}: should be yes or no, not {value!r}")
    elif kind in ("number", "whole-number", "int", "long", "float", "double"):
        try:
            q = quantity(value, s.get("unit"))
            if s.get("unit") and not q.dimensionless and q.dimensionality != unit(s["unit"]).dimensionality:
                say(b, f"{name}: {key}: {value!r} isn't in {s['unit']}")
        except UnitError as e:
            say(b, f"{name}: {key}: {e}")


def _action_columns(d, actions, columns):
    """The columns after an action: a result leaves the items as they were."""
    if columns is None or actions is None or d.get("action") not in actions:
        return None
    spec = actions[d["action"]] or {}
    if spec.get("shape") == "result":
        return columns
    return columns | set(spec.get("columns") or []) | {"file"}


def _unknown_keys(b, d, kind, say):
    allowed = NON_ACTION_KEYS[kind] | {kind}
    for key in set(d) - allowed:
        say(b, f"{kind}: {key!r} isn't a setting here ({', '.join(sorted(allowed - {kind}))})")


# --- results --------------------------------------------------------------

def _check_results(b, named, say):
    for key in set(b.data) - RESULT_KEYS:
        say(b, f"results: {key!r} isn't a results setting ({', '.join(sorted(RESULT_KEYS))})")
    save = b.data.get("save") or {}
    if not isinstance(save, dict):
        say(b, "save: should list each result and its file name, like counts: counts.xlsx")
        save = {}
    for what, target in save.items():
        file = target.get("file") if isinstance(target, dict) else target
        if not isinstance(file, str) or not file.strip():
            say(b, f"save: {what} needs a file name")
            continue
        if file.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", file) or re.match(r"^[A-Za-z]:", file):
            say(b, f"save: {file!r} must stay inside the results folder: no /, .. or drive letter at the start")
        if file.lower().endswith(".md"):
            say(b, f"save: {file!r}: a results file can't be .md, or the copy line could find it instead of the pipeline")
    rep = b.data.get("report")
    if rep is not None:
        file = rep.get("file") if isinstance(rep, dict) else rep
        if not isinstance(file, str) or not file.lower().endswith(".md"):
            say(b, "report: needs a file name ending .md, like report: report.md")
        elif file.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", file) or re.match(r"^[A-Za-z]:", file):
            say(b, f"report: {file!r} must stay inside the results folder: no /, .. or drive letter at the start")
    chart = b.data.get("chart")
    for c in (chart if isinstance(chart, list) else [chart] if chart else []):
        if not isinstance(c, dict):
            say(b, "chart: should have settings: mark, x, y (and colour)")
            continue
        for key in set(c) - CHART_KEYS:
            say(b, f"chart: {key!r} isn't a chart setting ({', '.join(sorted(CHART_KEYS))})", "warning")
        for need in ("x", "y"):
            if need not in c:
                say(b, f"chart: needs {need}, the column on that axis")


# --- helpers --------------------------------------------------------------

def _list(v):
    if v is None:
        return []
    return [v] if not isinstance(v, list) else v


def _did_you_mean(word: str, options: set) -> str:
    import difflib
    close = difflib.get_close_matches(word, sorted(str(o) for o in options), n=1, cutoff=0.7)
    return f" (did you mean {close[0]}?)" if close else ""
