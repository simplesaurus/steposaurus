"""The part of CWL that Steposaurus runs: a CommandLineTool's command line.

Standard library only, like runner.py. Supports what apps/README.md says is
supported: inputs of type boolean, int, long, float, double, string, enum,
File and Directory (optional with `?`, arrays with `[]`), `inputBinding`
(position, prefix, separate, itemSeparator), `arguments` as strings or
bindings, outputs by `glob`, and parameter references to inputs
(`$(inputs.x)`, `.path`, `.basename`, `.nameroot`, `.nameext`) and to
`$(runtime.outdir)` / `$(runtime.tmpdir)`. No JavaScript.
"""

from __future__ import annotations

import glob as _glob
import re
from pathlib import Path

REF = re.compile(r"\$\(([^()]*)\)")
SCALARS = {"boolean", "int", "long", "float", "double", "string"}


class CWLError(Exception):
    pass


def _items(section):
    """inputs/outputs as {id: spec}, from either CWL map or list form."""
    if not section:
        return {}
    if isinstance(section, list):
        return {i["id"]: i for i in section}
    return {k: (v if isinstance(v, dict) else {"type": v}) for k, v in section.items()}


def _type(spec):
    """(base type, optional, array) from a CWL type."""
    t = spec.get("type")
    optional = array = False
    if isinstance(t, list):  # ['null', X]
        rest = [x for x in t if x != "null"]
        optional = len(rest) < len(t)
        if len(rest) != 1:
            raise CWLError(f"unsupported type {t!r}")
        t = rest[0]
    if isinstance(t, dict):
        if t.get("type") == "array":
            if "inputBinding" in t:
                raise CWLError("an inputBinding on an array's items isn't supported: put it on the input")
            array, t = True, t.get("items")
        elif t.get("type") == "enum":
            t = "enum"
    if isinstance(t, str):
        if t.endswith("?"):
            optional, t = True, t[:-1]
        if t.endswith("[]"):
            array, t = True, t[:-2]
    if t not in SCALARS | {"File", "Directory", "enum"}:
        raise CWLError(f"unsupported type {spec.get('type')!r}")
    return t, optional, array


def _file_fields(path: str):
    p = Path(path)
    return {"path": str(p), "basename": p.name, "nameroot": p.stem, "nameext": p.suffix}


def _resolve(ref: str, values: dict, runtime: dict):
    parts = ref.strip().split(".")
    if parts[0] == "runtime" and len(parts) == 2 and parts[1] in runtime:
        return runtime[parts[1]]
    if parts[0] != "inputs" or len(parts) not in (2, 3):
        raise CWLError(f"unsupported reference $({ref}): only inputs and runtime, no JavaScript")
    value = values.get(parts[1])
    if len(parts) == 2:
        return value["path"] if isinstance(value, dict) else value
    if not isinstance(value, dict) or parts[2] not in value:
        raise CWLError(f"$({ref}): {parts[1]} is not a file or directory")
    return value[parts[2]]


def substitute(text, values, runtime):
    if not isinstance(text, str):
        return text
    whole = REF.fullmatch(text)
    if whole:
        return _resolve(whole.group(1), values, runtime)
    return REF.sub(lambda m: str(_resolve(m.group(1), values, runtime)), text)


def _scalar(v):
    if isinstance(v, dict):
        return v["path"]
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _bind(binding: dict, value, base: str) -> list[str]:
    """One input's words on the command line, as CWL builds them."""
    prefix = binding.get("prefix")
    separate = binding.get("separate", True)
    if value is None:
        return []
    if base == "boolean" and not isinstance(value, list):
        return [prefix] if value and prefix else []
    if isinstance(value, list):
        if not value:
            return []
        if "itemSeparator" in binding:
            value = binding["itemSeparator"].join(_scalar(v) for v in value)
        else:
            words = [_scalar(v) for v in value]
            return ([prefix] if prefix else []) + words if separate else [f"{prefix or ''}{w}" for w in words]
    word = _scalar(value)
    if not prefix:
        return [word]
    return [prefix, word] if separate else [prefix + word]


def command_line(tool: dict, job: dict, outdir: str, tmpdir: str, base_dir: Path) -> list[str]:
    """The command for running `tool` with input values `job` (a CWL job object).

    File and Directory values are {class, path} objects; relative paths are
    taken from base_dir (the job file's folder).
    """
    inputs = _items(tool.get("inputs"))
    values = {}
    for name, spec in inputs.items():
        base, optional, array = _type(spec)
        v = job.get(name, spec.get("default"))
        if v is None:
            if not optional:
                raise CWLError(f"input {name!r} is required")
            values[name] = None
            continue

        def fix(x):
            if base in ("File", "Directory"):
                if not isinstance(x, dict) or "path" not in x:
                    raise CWLError(f"input {name!r} must be a {{class: {base}, path: ...}} object")
                p = Path(x["path"])
                p = p if p.is_absolute() else (base_dir / p)
                if not p.exists():
                    raise CWLError(f"input {name!r}: {p} doesn't exist")
                return _file_fields(str(p.resolve()))
            return x

        values[name] = [fix(x) for x in v] if array else fix(v)

    runtime = {"outdir": outdir, "tmpdir": tmpdir}
    keyed = []  # (position, tiebreak, words)
    for i, arg in enumerate(tool.get("arguments") or []):
        if isinstance(arg, str):
            keyed.append((0, (0, i, ""), [substitute(arg, values, runtime)]))
        else:
            v = substitute(arg.get("valueFrom"), values, runtime)
            keyed.append((arg.get("position", 0), (0, i, ""), _bind(arg, v, "string")))
    for name, spec in inputs.items():
        binding = spec.get("inputBinding")
        if binding is None:
            continue
        base = _type(spec)[0]
        v = values[name]
        if "valueFrom" in binding and v is not None:
            v = substitute(binding["valueFrom"], values, runtime)
        keyed.append((binding.get("position", 0), (1, 0, name), _bind(binding, v, base)))
    keyed.sort(key=lambda k: (k[0], k[1]))

    base_cmd = tool.get("baseCommand") or []
    base_cmd = [base_cmd] if isinstance(base_cmd, str) else list(base_cmd)
    return [str(w) for w in base_cmd] + [str(w) for _, _, words in keyed for w in words]


def collect_outputs(tool: dict, job: dict, outdir: Path) -> dict:
    """Each output's files, found by its glob in outdir."""
    found = {}
    for name, spec in _items(tool.get("outputs")).items():
        pattern = (spec.get("outputBinding") or {}).get("glob")
        if not pattern:
            continue
        pattern = substitute(pattern, {k: (_file_fields(v["path"]) if isinstance(v, dict) and "path" in v else v) for k, v in job.items()}, {"outdir": str(outdir), "tmpdir": ""})
        found[name] = sorted(_glob.glob(str(outdir / pattern)))
    return found
