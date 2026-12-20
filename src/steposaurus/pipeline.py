"""Reading a pipeline file: its inputs, steps and results blocks.

A pipeline is Markdown. Headings and paragraphs are for people; the computer
reads three kinds of fenced block, each YAML:

    ```inputs    under "You'll need": what the person running it gives
    ```step      one step; several may sit under one heading
    ```results   what to save, show and chart

and two that aren't YAML: ```python (a step written in Python) and
```report (the run's report, with {{ }} filled in).

Every other fence (code examples, the copy lines) is left alone.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

BLOCK_KINDS = ("inputs", "step", "results")
FENCE = re.compile(r"^( {0,3})(`{3,}|~{3,})\s*([^\s`]*)[^`]*$")
HEADING = re.compile(r"^ {0,3}(#{1,6})\s+(.*?)\s*#*\s*$")


@dataclass
class Block:
    kind: str           # inputs, step or results
    data: dict          # the parsed YAML ({} if it didn't parse)
    line: int           # line of the opening fence, from 1
    heading: str        # the heading it sits under ("" before any)
    error: str = ""     # why the YAML didn't parse, if it didn't


@dataclass
class Section:
    heading: str
    level: int
    line: int
    text: str = ""      # the prose under the heading, for people
    blocks: list[Block] = field(default_factory=list)


@dataclass
class Pipeline:
    path: Path | None
    title: str
    sections: list[Section]

    @property
    def blocks(self) -> list[Block]:
        return [b for s in self.sections for b in s.blocks]

    def blocks_of(self, kind: str) -> list[Block]:
        return [b for b in self.blocks if b.kind == kind]

    @property
    def inputs(self) -> dict:
        """Every input, from all inputs blocks (normally just one)."""
        merged = {}
        for b in self.blocks_of("inputs"):
            merged.update(b.data)
        return merged

    @property
    def packs(self) -> list:
        """Every pack entry, from all packs blocks (normally just one)."""
        return [e for b in self.blocks_of("packs") for e in b.data.get("packs", [])]

    @property
    def steps(self) -> list[Block]:
        return self.blocks_of("step")


def parse(text: str, path: Path | None = None) -> Pipeline:
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    title = ""
    sections = [Section(heading="", level=0, line=1)]
    prose: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        m = FENCE.match(line)
        if m:
            indent, fence, lang = m.groups()
            body, j = [], i + 1
            while j < len(lines):
                close = re.match(r"^ {0,3}(`{3,}|~{3,})\s*$", lines[j])
                if close and close.group(1)[0] == fence[0] and len(close.group(1)) >= len(fence):
                    break
                body.append(lines[j])
                j += 1
            lang = lang.lower()
            if lang in BLOCK_KINDS:
                src = "\n".join(body)
                try:
                    data = yaml.safe_load(src) if src.strip() else {}
                    error = "" if isinstance(data, dict) else "should be a list of settings (name: value)"
                    data = data if isinstance(data, dict) else {}
                except yaml.YAMLError as e:
                    data, error = {}, _yaml_error(e)
                sections[-1].blocks.append(Block(lang, data, i + 1, sections[-1].heading, error))
            elif lang == "packs":            # packs the pipeline's steps come from (packs.py)
                try:
                    data = yaml.safe_load("\n".join(body)) or []
                    error = "" if isinstance(data, list) else "should be a list, with a - before each pack"
                except yaml.YAMLError as e:
                    data, error = [], _yaml_error(e)
                sections[-1].blocks.append(Block("packs", {"packs": data if isinstance(data, list) else []},
                                                 i + 1, sections[-1].heading, error))
            elif lang == "report":           # the run's report, with {{ }} filled in (report.py)
                sections[-1].blocks.append(Block("report", {"template": "\n".join(body)}, i + 1, sections[-1].heading, ""))
            elif lang in ("python", "py"):   # a step written in Python (pyblock.py)
                sections[-1].blocks.append(Block("step", {"python": "\n".join(body)}, i + 1, sections[-1].heading, ""))
            i = j + 1
            continue
        h = HEADING.match(line)
        if h:
            sections[-1].text = _tidy(prose)
            prose = []
            level, heading = len(h.group(1)), h.group(2)
            if level == 1 and not title:
                title = heading
            sections.append(Section(heading=heading, level=level, line=i + 1))
        else:
            prose.append(line)
        i += 1
    sections[-1].text = _tidy(prose)
    return Pipeline(path, title, sections)


def read(path: str | Path) -> Pipeline:
    path = Path(path)
    return parse(path.read_bytes().decode("utf-8-sig", errors="replace"), path)


def _tidy(lines: list[str]) -> str:
    return "\n".join(lines).strip()


def _yaml_error(e: yaml.YAMLError) -> str:
    msg = str(getattr(e, "problem", "") or e).strip()
    mark = getattr(e, "problem_mark", None)
    where = f" (line {mark.line + 1} of the block)" if mark else ""
    return f"isn't valid YAML: {msg}{where}"
