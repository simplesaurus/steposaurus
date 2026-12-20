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
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import pandas as pd
import pint

from . import __version__, install
from .actions import built_in
from .apps import App, catalogue
from .builtin import run_builtin, set_columns
from .events import AskOnly, Events, leave_out, run_items
from .check import SHARED_KEYS, check
from .cwl import CWLError, collect_outputs, command_line
from .inputs import resolve
from .packs import describe as describe_pack, read as read_packs
from .secrets_store import SHOWN, hide, hide_json, secret_names
from .pipeline import Pipeline
from .table import Table, calculate, filter_rows, summarise
from .units import Quantity, show, ureg


from .run_errors import BLANK, RunError, Stopped  # noqa: E402  (kept importable from here)


@dataclass
class RunResult:
    folder: Path
    table: Table
    named: dict
    record: dict
    notes: list = field(default_factory=list)


def run_pipeline(p: Pipeline, given: dict, apps: dict[str, App], out_root: Path | None = None,
                 ask: Callable[[str, object], bool] | None = None,
                 launcher: Callable = install.launcher, log: Callable[[str], None] = lambda s: None,
                 events: Events | None = None, skip_rows: dict | None = None,
                 folder: Path | None = None, operator: str = "") -> RunResult:
    """Run p. events: who's watching (the page); skip_rows: {row: reason} to
    leave out of the starting table (unticked on the page); folder: the
    results folder to use, instead of a new one under out_root."""
    events = events or (AskOnly(ask) if ask else Events())
    builtins = built_in()
    errors = [x for x in check(p, catalogue(apps)) if x.severity == "error"]
    if errors:
        raise RunError("the pipeline has problems to fix first:\n" + "\n".join(f"  {e}" for e in errors))
    inputs = resolve(p, given)
    hidden = [str(inputs.values[n]) for n in secret_names(p.inputs) if n in inputs.values]
    if hidden:
        plain_log = log
        log = lambda s: plain_log(hide(str(s), hidden))   # noqa: E731  a secret never reaches the log
    for n in inputs.notes:
        log(f"Note: {n}")

    if folder is None:
        folder = new_folder(Path(out_root or (p.path.parent if p.path else Path.cwd()) / "results"))
    work = folder / "work"
    work.mkdir(parents=True, exist_ok=True)

    record = {
        "steposaurus": __version__, "pipeline": p.title, "file": str(p.path) if p.path else None,
        "pipeline_sha256": hashlib.sha256((p.path.read_bytes() if p.path else b"")).hexdigest(),
        "started": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "system": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "python": platform.python_version(),
        "packages": {m: sys.modules[m].__version__ for m in ("pandas", "pint", "yaml", "numpy") if m in sys.modules},
        "inputs": {k: (SHOWN if k in secret_names(p.inputs) else _plain(v)) for k, v in inputs.values.items()},
        "notes": inputs.notes, "steps": [],
        **({"packs": [describe_pack(k) for k in read_packs(p.packs)]} if p.packs else {}),
        **({"_hidden": hidden} if hidden else {}),   # taken out before run.json is written
    }
    if operator:
        record["operator"] = operator
    if p.path:
        shutil.copy(p.path, folder / "pipeline.txt")

    refs = {k: v for k, v in inputs.values.items() if not isinstance(v, Path)}
    for name in p.inputs:
        if name not in inputs.values:   # an optional input left blank
            refs[name] = BLANK
    # With no folder or table among the inputs there are no items: the steps
    # then run once, on a single row with no columns of its own.
    current = inputs.main if inputs.main is not None else Table(pd.DataFrame(index=[0]))
    if skip_rows:
        current = leave_out(current, {k: v for k, v in skip_rows.items() if k in current.df.index}, "Setup")
    named: dict[str, Table] = {}
    history: list[Table] = [current]
    i, b = 1, p.steps[0] if p.steps else None
    try:
        for i, b in enumerate(p.steps, 1):
            d = b.data
            kind = next(k for k in ("action", "calculate", "summarise", "keep-only", "skip", "flag", "ask", "python") if k in d)
            step = {"heading": b.heading, "line": b.line, "kind": kind, "rows_in": len(current.df)}
            log(f"Step {i}/{len(p.steps)}: {b.heading}" + (f" ({d['action']})" if kind == "action" else ""))
            events.check()
            events.step(i - 1, "run")
            t0 = time.monotonic()
            if "in" in d:
                current = named[str(d["in"])[1:]].copy()
            where, each, order = d.get("where"), d.get("for-each"), d.get("order-by")
            if kind == "calculate":
                current = calculate(current, d[kind], refs, each, order, where)
            elif kind == "summarise":
                groups = [each] if isinstance(each, str) else list(each or [])
                no_group = current.df[groups].isna().any(axis=1) if groups and \
                    all(g in current.df.columns for g in groups) else None
                if no_group is not None and no_group.any():
                    log(f"  {int(no_group.sum())} row(s) have no {' or '.join(groups)}, so they're in no group")
                    step["rows_in_no_group"] = int(no_group.sum())
                    current = Table(current.df[~no_group].copy(), dict(current.units), list(current.left_out))
                current = summarise(current, d[kind], refs, each, order, where)
            elif kind in ("keep-only", "skip", "flag"):
                before = len(current.left_out)
                current = filter_rows(current, kind, d[kind], str(d["reason"]), refs, step=b.heading, where=where)
                step["left_out"] = len(current.left_out) - before
            elif kind == "ask":
                events.step(i - 1, "ask")
                answer = events.ask(str(d["ask"]), _show(d.get("show"), named, history), _items(current))
                go, left = (answer.get("go", True), answer.get("left") or {}) if isinstance(answer, dict) else (bool(answer), {})
                if not go:
                    raise Stopped(f"stopped at “{b.heading}”: the answer to “{d['ask']}” was no")
                reasons = {_index(current, k): str(v).strip() for k, v in left.items() if str(v).strip()}
                current = leave_out(current, {k: v for k, v in reasons.items() if k is not None}, b.heading)
                step["answer"] = "yes" + (f", leaving out {len(reasons)}" if reasons else "")
            elif kind == "python":
                from .pyblock import read_block, spec_for
                py = read_block(str(d["python"]), b.line)
                if py.problems:
                    raise RunError(f"step “{b.heading}” (line {b.line}): {py.problems[0]}")
                spec = spec_for(py, f"{p.path.name if p.path else 'pipeline'}, line {b.line + 1}",
                                {k: v for k, v in refs.items() if k in p.inputs and v is not BLANK})
                current, details = run_builtin(spec, {}, current, refs, work / f"{i:02d}-python", log,
                                               _row_name, events, b.heading)
                details.update(action="python", about=py.about, packages=py.packages)
                step.update(details)
            elif kind == "action":
                name, step_dir = d["action"], work / f"{i:02d}-{d['action']}"
                if name in apps:
                    current, details = _run_action(apps[name], d, current, refs, step_dir, launcher, log, events, b.heading)
                else:
                    spec = builtins[name]
                    made, details = run_builtin(spec, d, current, refs, step_dir, log, _row_name, events, b.heading)
                    if spec.shape == "result":
                        named[d["as"]] = made
                        refs[d["as"]] = _as_ref(made)
                        step["result_rows"] = len(made.df)
                    else:
                        current = made
                step.update(details)
            history.append(current)
            if isinstance(d.get("as"), str) and d["as"] not in named:
                named[d["as"]] = current.copy()
                refs[d["as"]] = _as_ref(current)
            events.step(i - 1, "done")
            step["rows_out"] = len(current.df)
            step["seconds"] = round(time.monotonic() - t0, 2)
            record["steps"].append(step)
    except Exception as e:
        record["stopped"] = str(e)
        events.step(i - 1, "wait" if isinstance(e, Stopped) else "fail")
        _finish(folder, record, current, named, p, log, failed=True, history=history, events=events)
        if isinstance(e, RunError):
            raise
        raise RunError(f"step “{b.heading}” (line {b.line}): {e}") from e
    _finish(folder, record, current, named, p, log, history=history, events=events)
    return RunResult(folder, current, named, record, inputs.notes)


def new_folder(root: Path) -> Path:
    """results/<date>_<time>, numbered if two runs start in the same second."""
    stamp = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    folder, n = root / stamp, 1
    while folder.exists():
        n += 1
        folder = root / f"{stamp}_{n}"
    return folder


PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")


def pictures_of(values: dict) -> list[str]:
    """Files among an item's values that a browser can show."""
    out = []
    for k, v in values.items():
        if isinstance(v, (str, Path)) and str(v).lower().endswith(PICTURES) and Path(v).is_file():
            out.append(str(v))
    return out


def plain(v):
    if isinstance(v, float) and v != v:
        return None
    if hasattr(v, "item"):
        v = v.item()
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat(sep=" ") if isinstance(v, dt.datetime) else v.isoformat()
    if isinstance(v, Path):
        return str(v)
    return v


def _items(t: Table, limit: int = 2000) -> list[dict]:
    out = []
    for n, (idx, row) in enumerate(t.df.head(limit).iterrows(), 1):
        values = {k: plain(v) for k, v in row.items()}
        out.append({"row": str(idx), "name": _row_name(row, n), "values": values, "pictures": pictures_of(values)})
    return out


def _index(t: Table, key):
    for idx in t.df.index:
        if str(idx) == str(key):
            return idx
    return None


def _show(name, named: dict, history: list) -> dict | None:
    """What an ask: step's show: names: a result's rows and pictures."""
    if not name:
        return None
    key = str(name).lstrip("$")
    t = named.get(key) or latest_with(history, key)
    if t is None:
        return {"name": key, "columns": [], "rows": [], "pictures": []}
    rows = [{k: plain(v) for k, v in r.items()} for r in t.df.head(200).to_dict("records")]
    units = {c: show(u) for c, u in t.units.items()}
    return {"name": key, "columns": list(t.df.columns), "units": units, "rows": rows,
            "pictures": [p for r in rows for p in pictures_of(r)]}


# --- actions ---------------------------------------------------------------

def _run_action(app: App, d: dict, t: Table, refs: dict, step_dir: Path, launcher, log,
                events: Events | None = None, heading: str = ""):
    events = events or Events()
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

    def one(idx, n, row, name):
        job = dict(job_settings)
        for k in file_inputs:
            path = row.get(k, row.get("file"))
            if path is None or (isinstance(path, float) and pd.isna(path)):
                raise RunError(f"{d['action']}: {name} has no file for {k}")
            job[k] = {"class": "File", "path": str(path)}
        outdir = step_dir / f"{n:03d}-{name}"
        outdir.mkdir(parents=True, exist_ok=True)
        try:
            scratch = outdir / "tmp"   # in the work folder, so it goes with it
            scratch.mkdir(exist_ok=True)
            cmd = command_line(tool, job, str(outdir), str(scratch), Path("/"))
        except CWLError as e:
            raise RunError(f"{d['action']}: {e}") from None
        if how.folder is not None:
            exe = list(how.folder.rglob(cmd[0])) + list(how.folder.rglob(cmd[0] + ".exe"))
            if not exe:
                raise RunError(f"{d['action']}: {cmd[0]} isn't in the downloaded app")
            cmd = [str(exe[0])] + cmd[1:]
        full = how.prefix + cmd
        commands.append(full)
        log(f"  item {n}/{len(rows)}: {name}")
        r = install.run(full, outdir)
        (outdir / "log.txt").write_text((r.stdout or "") + (r.stderr or ""), encoding="utf-8")
        if r.returncode != 0:
            tail = "\n    ".join(((r.stderr or r.stdout).strip().splitlines() or ["(no message)"])[-8:])
            raise RunError(f"{d['action']} failed on {name} (exit {r.returncode}):\n    {tail}")
        found = collect_outputs(tool, job, outdir)
        values = {oid: (Path(found[oid][0]) if found.get(oid) else None) for oid in output_ids}
        for col, spec in columns_from_json.items():
            values[col] = _from_json(found.get(spec.get("output")) or [], spec.get("path", ""))
        if output_ids and values.get(output_ids[0]) is not None:
            values["file"] = values[output_ids[0]]
        return values

    done, left = run_items(rows, t, one, events, d["action"], _row_name)
    new: dict[str, dict] = {}
    for idx, values in done.items():
        for k, v in values.items():
            new.setdefault(k, {})[idx] = v
    set_columns(out, new, list(done))
    out = leave_out(out, left, heading)
    versions = ((tool.get("hints") or {}).get("SoftwareRequirement") or {}).get("packages") or {}
    return out, {"action": d["action"], "app": app.path.name,
                 "versions": {k: (v.get("version") or [None])[0] for k, v in versions.items()},
                 "commands": commands}


def _setting_value(key, value, spec: dict, refs: dict):
    if isinstance(value, str) and value.startswith("$"):
        name, _, detail = value[1:].partition(".")
        value = refs[name] if not detail else refs[name][detail]
        if value is BLANK:
            value = spec.get("default")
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
    """A readable name for an item: its file's name, else its first text column."""
    def safe(text):
        return "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in str(text))[:40]
    if isinstance(row.get("file_name"), str) and row["file_name"]:
        return safe(Path(row["file_name"]).stem)
    for c in row.index:
        if c not in ("file", "file_name") and isinstance(row[c], str) and row[c].strip():
            return safe(row[c])
    return f"item{n:03d}"


def _as_ref(t: Table):
    """A named result as $name: its single row's values, or the table."""
    if len(t.df) == 1:
        row = t.df.iloc[0]
        return {c: (Quantity(float(row[c]), t.units[c]) if c in t.units else row[c]) for c in t.df.columns}
    return t


# --- results ---------------------------------------------------------------

def _finish(folder: Path, record: dict, current: Table, named: dict, p: Pipeline, log, failed=False,
            history: list | None = None, events=None):
    from .tidy import finish_work, keep_pictures
    saved = []
    history = history or [current]
    # The pictures steps made, kept (shrunk) in pictures/; the work folder goes at the end.
    moved = keep_pictures(folder, [*history, current, *[t for t in named.values() if isinstance(t, Table)]])
    if moved and events is not None:
        events.pictures_moved(moved)
    if not failed:
        for b in p.blocks_of("results"):
            try:
                saved += _save(b.data.get("save") or {}, history, named, p, folder, log)
                for i, chart in enumerate(_listify(b.data.get("chart")), 1):
                    saved.append(_chart(chart, history, named, folder / f"chart-{i}.vl.json"))
            except RunError as e:
                record["stopped"] = f"saving results: {e}"
                failed = True
                log(f"Stopped while saving results: {e}")
    if current.left_out:
        rows = [{**r["row"], "left out at": r["step"], "reason": r["reason"]} for r in current.left_out]
        pd.DataFrame(rows).drop(columns=["file"], errors="ignore").to_csv(folder / "left-out.csv", index=False)
        saved.append("left-out.csv")
    record["finished"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    hidden = record.pop("_hidden", [])
    if hidden:   # a secret given to a step setting is in the step's recorded settings: hide it everywhere
        scrubbed = json.loads(hide_json(json.dumps(record, default=str), hidden))
        record.clear()
        record.update(scrubbed)
    saved += _report(folder, record, current, named, p, saved, failed, log)
    record["saved"] = saved
    record["left_out"] = len(current.left_out)
    (folder / "run.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    finish_work(folder, kept=failed)
    if failed and "stopped" in record and record["stopped"].startswith("saving results"):
        raise RunError(record["stopped"])


def _report(folder, record, current, named, p, saved, failed, log) -> list[str]:
    """The run's report, if the pipeline asks for one: never stops the run."""
    from . import report
    file = None
    for b in p.blocks_of("results"):
        r = b.data.get("report")
        if r:
            file = str(r.get("file", "report.md") if isinstance(r, dict) else r)
    templates = p.blocks_of("report")
    if templates and not file:
        file = "report.md"
    if not file:
        return []
    status = ("Stopped: " if record.get("stopped", "").startswith("stopped") else "Failed: ") + "results are incomplete" \
        if failed else "Complete"
    try:
        report.write(folder, file, record, p, current, named, list(saved), status,
                     templates[0].data["template"] if templates else None)
        return [file]
    except Exception as e:
        log(f"The report couldn't be written: {e}")
        return []


def latest_with(history: list, column: str):
    """The latest table that has this column: what a column's name in save:
    or chart: means once later steps have summarised it away."""
    for t in reversed(history):
        if column in t.df.columns:
            return t
    return None


def _save(save: dict, history: list, named: dict, p: Pipeline, folder: Path, log) -> list[str]:
    done = []
    for what, target in save.items():
        options = target if isinstance(target, dict) else {}
        file = options.get("file") if options else target
        if what in named:
            t = named[what]
            pictures = [c for c in t.df.columns if _are_files(t.df[c])
                        and all(Path(v).suffix.lower() == Path(file).suffix.lower() for v in t.df[c].dropna())]
            if pictures:
                done += _copy_files(t, pictures[0], file, folder, options)
            else:
                _write_table(t, folder / file)
                done.append(file)
            continue
        is_input_folder = str((p.inputs.get(what) or {}).get("type", "")).startswith("Directory")
        t = latest_with(history, "file" if is_input_folder else what)
        if t is None:
            log(f"Note: nothing called {what} to save")
        elif is_input_folder:
            done += _copy_files(t, "file", file, folder, options)
        elif _are_files(t.df[what]):
            done += _copy_files(t, what, file, folder, options)
        else:
            _write_table(t, folder / file)
            done.append(file)
    return done


def _are_files(col: pd.Series) -> bool:
    vals = [v for v in col if isinstance(v, str)]
    return bool(vals) and all(Path(v).is_file() for v in vals)


IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}


def _copy_files(t: Table, column: str, target: str, folder: Path, options: dict | None = None) -> list[str]:
    done, used = [], set()
    files = [(i, Path(v)) for i, v in t.df[column].items() if isinstance(v, str)]
    for n, (idx, f) in enumerate(files, 1):
        row = t.df.loc[idx]
        if "{" in target:
            try:
                fields = {str(k): v for k, v in row.items()}
                fields.setdefault("stem", Path(str(row.get("file_name") or f)).stem)   # the name without .jpg
                name = target.format(**fields, number=n)
            except (KeyError, ValueError, IndexError) as e:
                raise RunError(f"save: {target!r}: {e} isn't a column these items have") from None
            dest = folder / name
        elif target.endswith(("/", "\\")):
            dest = folder / target / f"{_row_name(row, n)}{''.join(f.suffixes)}"
        elif len(files) == 1:
            dest = folder / target
        else:
            t_path = Path(target)
            dest = folder / t_path.parent / f"{t_path.stem}_{_row_name(row, n)}{t_path.suffix}"
        k = 2
        while dest in used:  # two items with the same name: number the later ones
            dest = dest.with_name(f"{dest.stem.rsplit('_', 1)[0] if k > 2 else dest.stem}_{k}{dest.suffix}")
            k += 1
        used.add(dest)
        if folder.resolve() not in dest.resolve().parents:
            raise RunError(f"save: {dest.name} would be outside the results folder")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.suffix.lower() != f.suffix.lower() and dest.suffix.lower() in IMAGE_TYPES and f.suffix.lower() in IMAGE_TYPES:
            _convert(f, dest, options or {})
        else:
            shutil.copy(f, dest)
        done.append(dest.relative_to(folder).as_posix())
    return done


def _convert(src: Path, dest: Path, options: dict):
    """An image in another format (a 16-bit TIFF to a JPEG at a quality)."""
    import numpy as np
    from PIL import Image

    from .actions.images import read_image
    image, _ = read_image(src)
    rgb = image[..., :3] if image.shape[2] >= 3 else image[..., 0]
    im = Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype("uint8"))
    kw = {}
    if dest.suffix.lower() in (".jpg", ".jpeg", ".webp"):
        kw["quality"] = int(options.get("quality", 90))
    im.save(dest, **kw)


def _write_table(t: Table, path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    df = t.df.drop(columns=["file"], errors="ignore").copy()
    df.columns = [f"{c} ({show(t.units[c])})" if c in t.units and show(t.units[c]) else c for c in df.columns]
    if path.suffix.lower() in (".xlsx", ".xls"):
        df.to_excel(path, index=False)
    else:
        df.to_csv(path, index=False, sep="\t" if path.suffix.lower() == ".tsv" else ",")


def _chart(spec: dict, history: list, named: dict, path: Path) -> str:
    data = str(spec.get("data", "")).lstrip("$")
    t = named.get(data) if data in named else latest_with(history, data) if data else None
    if t is None:  # the latest table with what the chart plots
        wanted = [spec[k] for k in ("x", "y") if spec.get(k)]
        t = next((h for h in reversed(history) if all(c in h.df.columns for c in wanted)), history[-1])
    enc = {}
    for axis, key in (("x", "x"), ("y", "y"), ("color", "colour"), ("color", "color")):
        if spec.get(key):
            col = spec[key]
            kind = "quantitative" if col in t.units or pd.api.types.is_numeric_dtype(t.df.get(col, pd.Series(dtype=object))) else "nominal"
            title = f"{col} ({show(t.units[col])})" if col in t.units and show(t.units[col]) else col
            enc[axis] = {"field": col, "type": kind, "title": title}
    vl = {"$schema": "https://vega.github.io/schema/vega-lite/v5.json", "title": spec.get("title", ""),
          "mark": spec.get("mark", "point"), "encoding": enc,
          "data": {"values": json.loads(t.df.drop(columns=["file"], errors="ignore").to_json(orient="records", date_format="iso"))}}
    path.write_text(json.dumps(vl, indent=2), encoding="utf-8")
    return path.name


def _listify(v):
    return [] if v is None else v if isinstance(v, list) else [v]


def _plain(v):
    if isinstance(v, pint.Quantity):
        u = show(v.units)
        return f"{v.magnitude:g} {u}".strip()
    return str(v) if isinstance(v, Path) else v
