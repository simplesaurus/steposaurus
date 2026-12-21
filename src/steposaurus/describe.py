"""A pipeline described as data, for an editor: `steposaurus check --json`.

What it gives (one JSON object):

    title     the pipeline's title
    problems  [{line, severity, message, heading}], as `steposaurus check` says them
    inputs    [{name, label, kind, optional, default, choices, unit, secret, env}]
    steps     [{line, name, kind, action, lines}]: kind is action, python,
              ask, filter or formula
    packs     [{git, ref, commit, here}]
    actions   [{name, label, shape, settings: {key: {type, label, default, ...}}, columns}]

Nothing here runs the pipeline or changes a file.
"""
from __future__ import annotations

from pathlib import Path

from .apps import catalogue, load
from .check import check
from .pipeline import read


def _inputs(p) -> list[dict]:
    out = []
    for name, spec in p.inputs.items():
        if not isinstance(spec, dict):
            continue
        kind = str(spec.get("type", "")).rstrip("?").removesuffix("[]")
        d = spec.get("default")
        out.append({
            "name": name,
            "label": spec.get("label") or name,
            "kind": kind or spec.get("form", ""),
            "optional": str(spec.get("type", "")).endswith("?"),
            "default": "" if d is None else ("yes" if d else "no") if isinstance(d, bool) else str(d),
            "choices": [str(c) for c in spec.get("symbols") or []],
            "unit": spec.get("unit") or "",
            "secret": kind == "secret",
            "env": spec.get("env") or "",
        })
    return out


def _steps(p, actions: dict) -> list[dict]:
    out = []
    for b in p.steps:
        d = b.data if isinstance(b.data, dict) else {}
        kind = ("action" if "action" in d else "python" if "python" in d else "ask" if "ask" in d
                else "filter" if any(k in d for k in ("keep-only", "skip", "flag")) else "formula")
        lines = []
        if "action" in d:
            lines.append(actions.get(d["action"], {}).get("label") or d["action"])
        if "ask" in d:
            lines.append(f"Ask: {d['ask']}")
        for key, word in (("keep-only", "Keep only"), ("skip", "Skip"), ("flag", "Flag")):
            if key in d:
                lines.append(f"{word}: {d[key]}")
        for key in ("calculate", "summarise"):
            if key in d:
                lines += [str(f) for f in (d[key] if isinstance(d[key], list) else [d[key]])]
        out.append({"line": b.line, "name": b.heading or "Step", "kind": kind, "action": d.get("action", ""), "lines": lines})
    return out


def describe(path: Path, apps: list[str] | tuple = (), fetch_packs: bool = True) -> dict:
    """The pipeline at `path`, described (see the top of this file)."""
    p = read(str(path))
    pack_apps, why = [], []
    packs = []
    if p.packs:
        from .packs import describe as describe_pack, ensure, read as read_packs, tokens
        if fetch_packs:
            pack_apps, why = ensure(p, tokens(p))
        packs = [describe_pack(k) for k in read_packs(p.packs)]
    actions = catalogue(load([*apps, *pack_apps]))
    problems = [{"line": 0, "severity": "error", "message": w, "heading": ""} for w in why]
    problems += [{"line": x.line, "severity": x.severity, "message": x.message, "heading": x.heading} for x in check(p, actions)]
    return {
        "title": p.title or "",
        "problems": problems,
        "inputs": _inputs(p),
        "steps": _steps(p, actions),
        "packs": packs,
        "actions": [{"name": n, "label": a.get("label", n), "shape": a.get("shape", "each"),
                     "settings": a.get("settings") or {}, "columns": [c for c in a.get("columns") or [] if c != "file"]}
                    for n, a in sorted(actions.items())],
    }
