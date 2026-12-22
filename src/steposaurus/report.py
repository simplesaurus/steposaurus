"""A run's report: a Markdown file written with its results.

In a results block, `report: report.md` writes one automatically: what was
run, when and by whom, the inputs, the steps, the results (tables shown,
pictures embedded), and what was left out.

A ```report block in the pipeline is the report's own text instead, with
`{{ … }}` filled in when the run ends:

    {{ title }}  {{ date }}  {{ started }}  {{ finished }}  {{ operator }}
    {{ computer }}  {{ status }}  {{ folder }}
    {{ summary }}     the whole automatic report, without its title
    {{ inputs }}  {{ steps }}  {{ left out }}  {{ pictures }}  {{ files }}
    {{ table }}            the last table
    {{ table $curve }}     a named result's table
    {{ picture standard-curve.png }}
    {{ mean(concentration) }}, {{ count(sample) }}, {{ $curve.r_squared }}
                           any formula, worked out over the last table
"""

from __future__ import annotations

import math
import re
from pathlib import Path

import pandas as pd

ROWS = 30                   # a table's rows shown in the report
WIDE = 100                  # a table wider than this, in characters, is written a row at a time
PICTURES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
TABLES = (".csv", ".tsv", ".xlsx")
WORDS = {"title", "date", "started", "finished", "operator", "computer", "status", "folder", "summary",
         "inputs", "steps", "left out", "pictures", "files", "table"}
PLACEHOLDER = re.compile(r"\{\{(.*?)\}\}", re.S)


def problems(template: str) -> list[str]:
    """What's wrong with a report block's placeholders, before running."""
    from . import formula as fm
    out = []
    for m in PLACEHOLDER.finditer(template):
        what = " ".join(m.group(1).split())
        if what in WORDS or re.fullmatch(r"table \$\w+", what) or what.startswith("picture "):
            continue
        try:
            fm.parse(what, assignment=False)
        except fm.FormulaError as e:
            out.append(f"report: {{{{ {what} }}}}: {e}")
    return out


def write(folder: Path, file: str, record: dict, p, current, named: dict, saved: list[str],
          status: str, template: str | None) -> None:
    r = _Report(folder, record, p, current, named, saved, status)
    text = r.fill(template) if template is not None else r.automatic()
    for pid in _ids(p):        # a report never holds the pipeline's id: the copy line finds the pipeline by it
        text = text.replace(pid, "(id)")
    (folder / file).write_text(text.rstrip() + "\n", encoding="utf-8")


def _ids(p) -> set[str]:
    try:
        text = p.path.read_text(encoding="utf-8") if p.path else ""
    except OSError:
        return set()
    return set(re.findall(r"(?:sh -s -- |steposaurus )([a-z0-9]{8,})\b", text))


class _Report:
    def __init__(self, folder, record, p, current, named, saved, status):
        self.folder, self.record, self.p, self.current, self.named = folder, record, p, current, named
        self.saved, self.status = saved, status

    # --- the automatic report ---------------------------------------------------

    def automatic(self) -> str:
        return f"# {self.word('title')}: report\n\n" + self.summary()

    def summary(self) -> str:
        parts = [self.about(), "## Inputs\n\n" + self.word("inputs"), "## Steps\n\n" + self.word("steps")]
        results = self.results()
        if results:
            parts.append("## Results\n\n" + results)
        if self.current.left_out:
            parts.append("## Left out\n\n" + self.word("left out"))
        if self.record.get("notes"):
            parts.append("## Notes\n\n" + "\n".join(f"- {n}" for n in self.record["notes"]))
        return "\n\n".join(parts)

    def about(self) -> str:
        rows = [("Status", self.status), ("Started", self.word("started")), ("Finished", self.word("finished")),
                ("Took", _took(self.record)), ("Operator", self.word("operator")),
                ("Computer", self.word("computer")), ("Steposaurus", self.record.get("steposaurus", "")),
                ("Pipeline file", f"`{Path(self.record['file']).name}`" if self.record.get("file") else "")]
        if self.record.get("stopped"):
            rows.insert(1, ("Stopped", self.record["stopped"]))
        return _md_table(["", ""], [r for r in rows if r[1]], show_head=False)

    def results(self) -> str:
        out = []
        for f in self.saved:
            path = self.folder / f
            if f == "left-out.csv" or not path.is_file():
                continue
            if path.suffix.lower() in PICTURES:
                out.append(f"### {f}\n\n![{f}]({_link(f)})")
            elif path.suffix.lower() in TABLES:
                out.append(f"### {f}\n\n" + self._file_table(path, f))
            elif f.endswith(".vl.json"):
                out.append(f"### {f}\n\nA chart: open the results in Steposaurus to see it.")
            else:
                out.append(f"### {f}\n\n[{f}]({_link(f)})")
        return "\n\n".join(out)

    def _file_table(self, path: Path, name: str) -> str:
        try:
            df = pd.read_excel(path) if path.suffix.lower() == ".xlsx" else \
                pd.read_csv(path, sep="\t" if path.suffix.lower() == ".tsv" else ",")
        except Exception as e:
            return f"(couldn't read {name}: {e})"
        return _df_table(df, name)

    # --- a template ------------------------------------------------------------------

    def fill(self, template: str) -> str:
        return PLACEHOLDER.sub(lambda m: self.placeholder(" ".join(m.group(1).split())), template)

    def placeholder(self, what: str) -> str:
        try:
            if what in WORDS:
                return self.word(what)
            m = re.fullmatch(r"table \$(\w+)", what)
            if m:
                t = self.named.get(m.group(1))
                return _df_table(t.df, m.group(1), t.units) if t is not None else f"**(no result called ${m.group(1)})**"
            if what.startswith("picture "):
                name = what[len("picture "):].strip()
                found = [f for f in self.saved if f == name or Path(f).name == name]
                return f"![{name}]({_link(found[0])})" if found else f"**(no picture called {name} was saved)**"
            return self.formula(what)
        except Exception as e:
            return f"**({what}: {e})**"

    def formula(self, text: str) -> str:
        from . import formula as fm
        from .run import _as_ref
        f = fm.parse(text, assignment=False)
        refs = {k: _as_ref(v) for k, v in self.named.items()}
        refs.update({k: v for k, v in self.record.get("inputs", {}).items() if k not in refs})
        value = fm.evaluate(f, self.current._columns(self.current.df.index), refs)
        return _value(value)

    # --- the words -----------------------------------------------------------------

    def word(self, w: str) -> str:
        rec = self.record
        if w == "title":
            return self.p.title or (self.p.path.stem if self.p.path else "Pipeline")
        if w == "date":
            return (rec.get("started") or "")[:10]
        if w in ("started", "finished"):
            return (rec.get(w) or "").replace("T", " ")[:19]
        if w == "operator":
            return rec.get("operator") or ""
        if w == "computer":
            return rec.get("system", "")
        if w == "status":
            return self.status
        if w == "folder":
            return str(self.folder)
        if w == "summary":
            return self.summary()
        if w == "inputs":
            rows = [(k, _short(v)) for k, v in rec.get("inputs", {}).items()]
            return _md_table(["Input", "Value"], rows) if rows else "None."
        if w == "steps":
            rows = [(s["heading"], s.get("rows_in", ""), s.get("rows_out", ""), _seconds(s.get("seconds")))
                    for s in rec.get("steps", [])]
            return _md_table(["Step", "Rows in", "Rows out", "Time"], rows) if rows else "No steps finished."
        if w == "left out":
            rows = [(_row_name(r["row"]), r["step"], r["reason"]) for r in self.current.left_out]
            return _md_table(["Item", "Left out at", "Why"], rows) if rows else "Nothing was left out."
        if w == "pictures":
            pics = [f for f in self.saved if Path(f).suffix.lower() in PICTURES]
            return "\n\n".join(f"![{f}]({_link(f)})" for f in pics) or "No pictures were saved."
        if w == "files":
            return "\n".join(f"- [{f}]({_link(f)})" for f in self.saved) or "No files were saved."
        if w == "table":
            return _df_table(self.current.df, "the last table", self.current.units)
        raise ValueError(f"unknown word {w}")


# --- formatting --------------------------------------------------------------------

def _md_table(head, rows, show_head: bool = True) -> str:
    """A Markdown table; or, when a row would be wider than WIDE characters
    (too wide to read where the file is shown as text), a short block per
    row: its first value in bold, then a line for each other value."""
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    first = " | ".join(esc(h) for h in head) if show_head else " | ".join(" " for _ in head)
    lines = ["| " + first + " |", "|" + "|".join("---" for _ in head) + "|"]
    lines += ["| " + " | ".join(esc(v) for v in r) + " |" for r in rows]
    if show_head and len(head) > 1 and max(len(line) for line in lines) > WIDE:
        return _md_blocks(head, rows)
    return "\n".join(lines)


def _md_blocks(head, rows) -> str:
    """Each row as a bold line with a labelled line for each value it has."""
    out = []
    for i, r in enumerate(rows, 1):
        name = str(r[0]).replace("\n", " ").strip() if r else ""
        title = f"**{head[0]} {name}**" if name else f"**Row {i}**"
        values = [f"- {h}: {str(v).replace(chr(10), ' ')}" for h, v in zip(head[1:], r[1:]) if str(v).strip()]
        out.append("\n".join([title, *values]))
    return "\n\n".join(out)


def _df_table(df: pd.DataFrame, name: str, units: dict | None = None) -> str:
    df = df.drop(columns=[c for c in ("file",) if c in df.columns])
    rows = [[_short(v) for v in r] for r in df.head(ROWS).itertuples(index=False)]
    units = {c: u for c, u in (units or {}).items() if str(u) != "dimensionless"}
    text = _md_table([f"{c} ({units[c]:~P})" if c in units else str(c) for c in df.columns], rows)
    if len(df) > ROWS:
        text += f"\n\n*The first {ROWS} of {len(df)} rows of {name}.*"
    return text


def _short(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    if isinstance(v, float):
        return _number(v)
    s = str(v)
    if re.match(r"^([A-Za-z]:)?[\\/]", s):     # a path: its name is enough
        return Path(s).name
    return s


def _number(x: float) -> str:
    if x == 0 or not math.isfinite(x):
        return str(x)
    if abs(x) >= 1e6 or abs(x) < 1e-3:
        return f"{x:.3g}"
    return f"{x:.4g}"


def _value(value) -> str:
    import numpy as np
    import pint
    unit = ""
    if isinstance(value, pint.Quantity):
        unit = "" if value.dimensionless else f" {value.units:~P}"
        value = value.magnitude
    arr = np.atleast_1d(np.asarray(value, dtype=object))
    vals = list(dict.fromkeys(_short(float(v)) if isinstance(v, (int, float, np.number)) and not isinstance(v, bool)
                              else _short(v) for v in arr))
    if len(vals) == 1:
        return vals[0] + unit
    raise ValueError(f"this gives {len(arr)} values, one a row: use mean(), sum(), count() or first() for one")


def _seconds(s) -> str:
    if s is None or s == "":
        return ""
    s = float(s)
    return f"{s:.1f} s" if s < 60 else f"{int(s // 60)} min {int(s % 60)} s"


def _took(record) -> str:
    import datetime as dt
    try:
        a = dt.datetime.fromisoformat(record["started"])
        b = dt.datetime.fromisoformat(record["finished"])
    except (KeyError, ValueError, TypeError):
        return ""
    return _seconds((b - a).total_seconds())


def _row_name(row: dict) -> str:
    for k in ("name", "sample", "file_name", "well", "label"):
        if row.get(k) not in (None, ""):
            return _short(row[k])
    return _short(next(iter(row.values()), ""))


def _link(rel: str) -> str:
    return "<" + rel.replace(">", "%3E") + ">" if " " in rel else rel
