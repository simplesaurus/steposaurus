# Command line

Most people never need these: the copy line does everything. They're for
pipeline authors who have Steposaurus installed as a Python package, for
example to run pipelines from a script or on a server.

Install it with [uv](https://docs.astral.sh/uv/):

```
uv tool install "steposaurus[images,photos,curves] @ git+https://github.com/simplesaurus/steposaurus"
```

## steposaurus check

```
steposaurus check pipeline.md [more.md ...] [--apps FOLDER]
```

Checks each file and lists its problems with their lines, changing and
running nothing. It exits with 1 if any file has an error, so it can be
used in a test.

## steposaurus run

```
steposaurus run pipeline.md -i photos=plates/ -i volume_plated="50 µL" [--out FOLDER] [--yes]
```

Runs a pipeline in the terminal, without the page.

| Option | What it does |
|---|---|
| `--input NAME=VALUE`, `-i` | an input's value; repeat for each. Inputs not given use their default. |
| `--out FOLDER` | where the run's folder goes; the default is `results/` next to the file |
| `--yes` | answers yes to every `ask` step, for unattended runs |
| `--apps FOLDER` | a folder of app files whose actions the steps may use |
| `--watch` | runs it in the page, so a person can watch it: see below |
| `--no-browser` | with `--watch`: prints the page's address instead of opening it |
| `--linger SECONDS` | with `--watch`: how long the page stays up after the run while its tab is open (default 300; `0` ends at once) |

It exits with 0 when the run finished, and 1 when it stopped or failed.

### Watching a run

`--watch` runs the pipeline through the page instead of only in the
terminal, for a run that someone (or an agent) starts from the command line
and a person wants to follow:

```
steposaurus run pipeline.md --watch -i photos=plates/
```

The page opens on the Run tab and shows the run as it goes, as if it had
been started there. The terminal shows the same log as a plain
`steposaurus run`, so an agent running the command reads it as usual.

- An `ask` step waits for an answer on the page, so the person watching
  decides. With `--yes`, it's answered yes in the terminal instead.
- Once the run has ended, the page stays up while its tab is open, so the
  results can be looked at, and the command ends when the tab is closed (or
  after `--linger` seconds). An agent that shouldn't wait gives `--linger 0`.
- The first time, a pipeline that needs software installs it, as the page's
  **Allow and continue** does: whoever runs the command has allowed it.
- Ctrl+C stops the run.

### For an editor

`steposaurus check --json pipeline.md` describes the pipeline as one JSON
object: `title`, `problems` (each with its `line`, `severity` and
`message`), `inputs`, `steps` (each with its `line` and `kind`), `packs`
and every `action` it can use with its settings. It exits with 1 when there
is an error, as `check` does.

`steposaurus run pipeline.md --events` runs it for an editor such as the
Simplesaurus add-on. The first line on standard input is
`{"inputs": {"name": "value"}}`, so no value (a secret, say) is on the
command line. What happens comes out as JSON lines: `{"t": "log", "text"}`,
`{"t": "ask", "question", "show"}`, then `{"t": "done", "folder", "saved",
"tables"}` or `{"t": "stopped", "error"}`. An `ask` waits for a line
`{"answer": true}` (or `false`, which stops the run). Anything the
pipeline's own code prints goes to standard error.

## steposaurus open

```
steposaurus open pipeline.md [--id ID] [--no-browser]
```

Opens the page for a pipeline, as the copy line does. `--id` gives it the
pipeline's id, so the page remembers what was allowed and chosen;
`--no-browser` prints the address instead of opening a browser.

## steposaurus actions

```
steposaurus actions [--apps FOLDER]
```

Lists every action with its settings and the columns it adds: the same
list as [Actions](actions.md).
