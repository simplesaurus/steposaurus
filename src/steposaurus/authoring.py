"""Help for people writing pipelines, as plain data: the Simplesaurus add-on
(addon/) calls these from Python compiled to WebAssembly, and so could any
other editor.

Nothing here reads or writes files, starts programs or needs the network:
the add-on runs it in a sandbox with none of those.
"""

from __future__ import annotations

import secrets
import string

import yaml

from .apps import catalogue, load
from .check import check
from .pipeline import parse

SITE = "https://simplesaurus.github.io/steposaurus"

COPY_LINES = f"""> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm {SITE}/run.ps1 | iex; steposaurus {{id}}"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf {SITE}/run.sh || wget -qO- {SITE}/run.sh ) | sh -s -- {{id}}
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.
"""


def new_id() -> str:
    """A pipeline's id: 10 random lower-case letters and digits, which the
    copy line searches the computer's .md files for."""
    abc = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(abc) for _ in range(10))


def copy_lines(pipeline_id: str) -> str:
    """The quote with the lines that run the pipeline, as every pipeline has."""
    return COPY_LINES.replace("{id}", pipeline_id)


def new_pipeline(title: str = "", pipeline_id: str | None = None) -> str:
    """A new pipeline file: its title, copy lines, and a section of each kind
    to fill in."""
    title = title.strip() or "What the pipeline does"
    return f"""# {title}

{copy_lines(pipeline_id or new_id())}
What it's for, and anything to know before running it.

## You'll need

```inputs
files:
  label: a folder of the files to work on
  type: Directory
```

## A heading for each step

A sentence saying what the step does and why.

```step
skip: file_name == ""
reason: an example step, to change to what yours does
```

## Results

```results
report: report.md
```
"""


def is_pipeline(text: str) -> bool:
    """Whether the text looks like a pipeline: it has a step or inputs block."""
    return any(b in text for b in ("```step", "```inputs", "```python"))


def actions(app_folders=()) -> dict[str, dict]:
    """Every action, as the check knows them: name -> label, shape, settings
    and the columns it adds."""
    return catalogue(load(list(app_folders)))


def problems(text: str, app_folders=()) -> list[dict]:
    """What the check finds in the text, each with its line."""
    try:
        p = parse(text)
    except Exception as e:      # a file the reader can't make sense of
        return [{"line": 1, "severity": "error", "heading": "", "message": str(e)}]
    return [{"line": x.line, "severity": x.severity, "heading": x.heading, "message": x.message}
            for x in check(p, actions(app_folders))]


def step_block(action: str, settings: dict | None = None) -> str:
    """A step block that uses `action`, with the settings given (blank ones
    left out, so they take their defaults)."""
    body = {"action": action}
    body.update({k: v for k, v in (settings or {}).items() if v not in (None, "")})
    text = yaml.safe_dump(body, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return f"```step\n{text}```\n"
