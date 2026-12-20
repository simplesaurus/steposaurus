"""Running a pipeline: the steps in order, then its results folder.

    results/<date>_<time>/
      the files the results block saves
      left-out.csv     every item a filter left out, with the step and the reason
      run.json         what was run: inputs, each step, app versions, commands
      pipeline.txt     the pipeline file as run (not .md: the copy line must
                       never find this copy instead of the original)

The pipeline is checked first, and doesn't start if the check finds an error.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd
import pint

from . import __version__, install
from .apps import App, declared
from .check import SHARED_KEYS, check
from .cwl import CWLError, collect_outputs, command_line
from .inputs import Inputs, resolve
from .pipeline import Pipeline
from .table import Table, calculate, filter_rows, summarise
from .units import Quantity, show, ureg


class RunError(RuntimeError):
    """Why a run stopped, in words for the person running it."""


class Stopped(RunError):
    """The person said no to an ask: step."""


@dataclass
class RunResult:
    folder: Path
    table: Table
    named: dict
    record: dict
    notes: list = field(default_factory=list)


def run_pipeline(p: Pipeline, given: dict, apps: dict[str, App], out_root: Path | None = None,
                 ask: Callable[[str, object], bool] | None = None,
                 launcher: Callable = install.launcher, log: Callable[[str], None] = lambda s: None) -> RunResult:
    errors = [x for x in check(p, declared(apps)) if x.severity == "error"]
    if errors:
        raise RunError("the pipeline has problems to fix first:\n" + "\n".join(f"  {e}" for e in errors))
    inputs = resolve(p, given)
    for n in inputs.notes:
        log(f"Note: {n}")

    base = p.path.parent if p.path else Path.cwd()
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder = Path(out_root or base / "results") / stamp
    n = 1
    while folder.exists():
        n += 1
        folder = Path(out_root or base / "results") / f"{stamp}_{n}"
    work = folder / "work"
    work.mkdir(parents=True)

    record = {
        "steposaurus": __version__, "pipeline": p.title, "file": str(p.path) if p.path else None,
        "pipeline_sha256": hashlib.sha256((p.path.read_bytes() if p.path else b"")).hexdigest(),
        "started": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        "packages": {m: sys.modules[m].__version__ for m in ("pandas", "pint", "yaml", "numpy") if m in sys.modules},
        "inputs": {k: _plain(v) for k, v in inputs.values.items()},
        "notes": inputs.notes, "steps": [],
    }
    if p.path:
        shutil.copy(p.path, folder / "pipeline.txt")

    refs = {k: v for k, v in inputs.values.items() if not isinstance(v, Path)}
    current = inputs.main or Table(pd.DataFrame())
    named: dict[str, Table] = {}
    try:
        for i, b in enumerate(p.steps, 1):
            d = b.data
            kind = next(k for k in ("action", "calculate", "summarise", "keep-only", "skip", "flag", "ask") if k in d)
            step = {"heading": b.heading, "line": b.line, "kind": kind, "rows_in": len(current.df)}
            log(f"Step {i}/{len(p.steps)}: {b.heading}" + (f" ({d['action']})" if kind == "action" else ""))
            t0 = time.monotonic()
            if "in" in d:
                current = named[str(d["in"])[1:]].copy()
            where, each, order = d.get("where"), d.get("for-each"), d.get("order-by")
            if kind == "calculate":
                current = calculate(current, d[kind], refs, each, order, where)
            elif kind == "summarise":
                current = summarise(current, d[kind], refs, each, order, where)
            elif kind in ("keep-only", "skip", "flag"):
                before = len(current.left_out)
                current = filter_rows(current, kind, d[kind], str(d["reason"]), refs, step=b.heading, where=where)
                step["left_out"] = len(current.left_out) - before
            elif kind == "ask":
                if ask is not None and not ask(str(d["ask"]), d.get("show")):
                    raise Stopped(f"stopped at “{b.heading}”: the answer to “{d['ask']}” was no")
            elif kind == "action":
                current, details = _run_action(apps[d["action"]], d, current, refs, work / f"{i:02d}-{d['action']}",
                                               launcher, log)
                step.update(details)
            if isinstance(d.get("as"), str):
                named[d["as"]] = current.copy()
                refs[d["as"]] = _as_ref(current)
            step["rows_out"] = len(current.df)
            step["seconds"] = round(time.monotonic() - t0, 2)
            record["steps"].append(step)
    except Exception as e:
        record["stopped"] = str(e)
        _finish(folder, record, current, named, p, log, failed=True)
        if isinstance(e, RunError):
            raise
        raise RunError(f"step “{b.heading}” (line {b.line}): {e}") from e
    _finish(folder, record, current, named, p, log)
    return RunResult(folder, current, named, record, inputs.notes)


# --- actions ---------------------------------------------------------------

def _run_action(app: App, d: dict, t: Table, refs: dict, step_dir: Path, launcher, log):
    tool = app.tool
    settings = {k: v for k, v in d.items() if k not in SHARED_KEYS | {"action"}}
    specs = app.settings
    job_settings = {k: _setting_value(k, v, specs.get(k, {}), refs) for k, v in settings.items()}
    file_inputs = [k for k, s in specs.items()
                   if str(s.get("type", "")).rstrip("?") in ("File", "Directory") and k not in job_settings]
    how = launcher(tool, app.path.stem)
    rows = t.df.index
    if d.get("where"):
        rows = t._mask(d["where"], refs)
    out = t.copy()
    commands = []
    columns_from_json = tool.get("stego:columns") or {}
    output_ids = list((tool.get("outputs") or {}).keys()) if isinstance(tool.get("outputs"), dict) else \
        [o["id"] for o in tool.get("outputs") or []]
    new_values: dict[str, dict] = {c: {} for c in [*output_ids, *columns_from_json]}
    for n, idx in enumerate(rows, 1):
        row = t.df.loc[idx]
        job = dict(job_settings)
        for k in file_inputs:
            path = row.get(k, row.get("file"))
            if path is None or (isinstance(path, float) and pd.isna(path)):
                raise RunError(f"{d['action']}: item {n} has no file for {k}")
            job[k] = {"class": "File", "path": str(path)}
        outdir = step_dir / _row_name(row, n)
        outdir.mkdir(parents=True, exist_ok=True)
        try:
            cmd = command_line(tool, job, str(outdir), tempfile.gettempdir(), Path("/"))
        except CWLError as e:
            raise RunError(f"{d['action']}: {e}") from None
        if how.folder is not None:
            exe = list(how.folder.rglob(cmd[0])) + list(how.folder.rglob(cmd[0] + ".exe"))
            if not exe:
                raise RunError(f"{d['action']}: {cmd[0]} isn't in the downloaded app")
            cmd = [str(exe[0])] + cmd[1:]
        full = how.prefix + cmd
        commands.append(full)
        log(f"  item {n}/{len(rows)}: {_row_name(row, n)}")
        r = install.run(full, outdir)
        (outdir / "log.txt").write_text((r.stdout or "") + (r.stderr or ""), encoding="utf-8")
        if r.returncode != 0:
            tail = "\n    ".join(((r.stderr or r.stdout).strip().splitlines() or ["(no message)"])[-8:])
            raise RunError(f"{d['action']} failed on {_row_name(row, n)} (exit {r.returncode}):\n    {tail}")
        found = collect_outputs(tool, job, outdir)
        for oid in output_ids:
            files = found.get(oid) or []
            new_values[oid][idx] = files[0] if files else None
        for col, spec in columns_from_json.items():
            new_values[col][idx] = _from_json(found.get(spec.get("output")) or [], spec.get("path", ""))
    for col, values in new_values.items():
        series = pd.Series(values, dtype=object).reindex(out.df.index)
        if col in out.df.columns:  # rows a where: skipped keep what they had
            series = series.where(series.index.isin(list(rows)), out.df[col].astype(object))
        numbers = pd.to_numeric(series, errors="coerce")
        out.df[col] = numbers if numbers.notna().sum() == series.notna().sum() and series.notna().any() else series
        out.units.pop(col, None)
    if output_ids:
        out.df["file"] = out.df["file"].astype(object) if "file" in out.df else None
        for idx in rows:
            out.df.at[idx, "file"] = new_values[output_ids[0]].get(idx)
    versions = ((tool.get("hints") or {}).get("SoftwareRequirement") or {}).get("packages") or {}
    return out, {"action": d["action"], "app": app.path.name,
                 "versions": {k: (v.get("version") or [None])[0] for k, v in versions.items()},
                 "commands": commands}


def _setting_value(key, value, spec: dict, refs: dict):
    if isinstance(value, str) and value.startswith("$"):
        name, _, detail = value[1:].partition(".")
        value = refs[name] if not detail else refs[name][detail]
    if isinstance(value, pint.Quantity):
        kind = str(spec.get("type", "")).rstrip("?")
        wanted = spec.get("stego:unit")
        if wanted:
            value = value.to(wanted).magnitude
        elif value.dimensionless:
            value = value.to(ureg.dimensionless).magnitude
        else:
            raise RunError(f"{key} takes a plain number, not {value}")
        value = int(round(value)) if kind in ("int", "long") else float(value)
    return value


def _from_json(files: list, path: str):
    if not files:
        return None
    try:
        data = json.loads(Path(files[0]).read_text(encoding="utf-8"))
        for part in path.split("."):
            data = data[part]
        return data
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _row_name(row, n: int) -> str:
    for c in row.index:
        if c not in ("file", "file_name") and isinstance(row[c], str) and row[c].strip():
            return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in row[c])[:40]
    return f"item{n:03d}"


def _as_ref(t: Table):
    """A named result as $name: its single row's values, or the table."""
    if len(t.df) == 1:
        row = t.df.iloc[0]
        return {c: (Quantity(float(row[c]), t.units[c]) if c in t.units else row[c]) for c in t.df.columns}
    return t


# --- results ---------------------------------------------------------------

def _finish(folder: Path, record: dict, current: Table, named: dict, p: Pipeline, log, failed=False):
    saved = []
    if not failed:
        for b in p.blocks_of("results"):
            saved += _save(b.data.get("save") or {}, current, named, folder, log)
            for i, chart in enumerate(_listify(b.data.get("chart")), 1):
                saved.append(_chart(chart, current, named, folder / f"chart-{i}.vl.json"))
    if current.left_out:
        rows = [{**r["row"], "left out at": r["step"], "reason": r["reason"]} for r in current.left_out]
        pd.DataFrame(rows).drop(columns=["file"], errors="ignore").to_csv(folder / "left-out.csv", index=False)
        saved.append("left-out.csv")
    record["finished"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    record["saved"] = saved
    record["left_out"] = len(current.left_out)
    (folder / "run.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")


def _save(save: dict, current: Table, named: dict, folder: Path, log) -> list[str]:
    done = []
    for what, target in save.items():
        file = target.get("file") if isinstance(target, dict) else target
        if what in named:
            _write_table(named[what], folder / file)
            done.append(file)
        elif what in current.df.columns and _are_files(current.df[what]):
            done += _copy_files(current, what, file, folder)
        elif what in current.df.columns:
            _write_table(current, folder / file)
            done.append(file)
        else:
            log(f"Note: nothing called {what} to save")
    return done


def _are_files(col: pd.Series) -> bool:
    vals = [v for v in col if isinstance(v, str)]
    return bool(vals) and all(Path(v).is_file() for v in vals)


def _copy_files(t: Table, column: str, target: str, folder: Path) -> list[str]:
    done = []
    files = [(i, Path(v)) for i, v in t.df[column].items() if isinstance(v, str)]
    for n, (idx, f) in enumerate(files, 1):
        if target.endswith(("/", "\\")):
            dest = folder / target / f"{_row_name(t.df.loc[idx], n)}{''.join(f.suffixes)}"
        elif len(files) == 1:
            dest = folder / target
        else:
            t_path = Path(target)
            dest = folder / t_path.parent / f"{t_path.stem}_{_row_name(t.df.loc[idx], n)}{t_path.suffix}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f, dest)
        done.append(str(dest.relative_to(folder)))
    return done


def _write_table(t: Table, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df = t.df.drop(columns=["file"], errors="ignore").copy()
    df.columns = [f"{c} ({show(t.units[c])})" if c in t.units and show(t.units[c]) else c for c in df.columns]
    if path.suffix.lower() in (".xlsx", ".xls"):
        df.to_excel(path, index=False)
    else:
        df.to_csv(path, index=False, sep="\t" if path.suffix.lower() == ".tsv" else ",")


def _chart(spec: dict, current: Table, named: dict, path: Path) -> str:
    data = named.get(str(spec.get("data", "")).lstrip("$"))
    t = data if isinstance(data, Table) else current
    enc = {}
    for axis, key in (("x", "x"), ("y", "y"), ("color", "colour"), ("color", "color")):
        if spec.get(key):
            col = spec[key]
            kind = "quantitative" if col in t.units or pd.api.types.is_numeric_dtype(t.df.get(col, pd.Series(dtype=object))) else "nominal"
            title = f"{col} ({show(t.units[col])})" if col in t.units and show(t.units[col]) else col
            enc[axis] = {"field": col, "type": kind, "title": title}
    vl = {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "title": spec.get("title", ""),
          "mark": spec.get("mark", "point"), "encoding": enc,
          "data": {"values": json.loads(t.df.drop(columns=["file"], errors="ignore").to_json(orient="records"))}}
    path.write_text(json.dumps(vl, indent=2), encoding="utf-8")
    return path.name


def _listify(v):
    return [] if v is None else v if isinstance(v, list) else [v]


def _plain(v):
    if isinstance(v, pint.Quantity):
        u = show(v.units)
        return f"{v.magnitude:g} {u}".strip()
    return str(v) if isinstance(v, Path) else v
