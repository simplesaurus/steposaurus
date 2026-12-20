# Steposaurus

Pipelines written as Markdown, run by pasting one line into a terminal. The
person running one needs nothing installed (not even Python) and never has
to say where the file is.

**Status: early.** The runner finds and reads a pipeline file on Windows,
macOS and Linux. The `steposaurus` package (in `src/`) reads and checks
pipelines in the decided format and runs them from a terminal: inputs become a table (file name
parts as columns, joined with a sample sheet), formula, filter and app steps
run in order, and each run gets a results folder. `steposaurus open FILE.md`
opens the browser page a pipeline runs in (the copy line doesn't start it
yet). Built-in actions cover the five test
pipelines (`uv run steposaurus actions` lists them with their settings).

## How it works

A pipeline file has a random id (10 letters and digits) and, at its
top, one line to copy for each system:

```
Windows:    powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus <pipeline-id>"
Mac/Linux:  (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- <pipeline-id>
```

1. `run.sh` / `run.ps1` put [uv](https://docs.astral.sh/uv/) and a copy of
   Python 3.12 in `~/.steposaurus` the first time (no admin rights, PATH
   untouched), fetch the latest `runner.py`, and start it with the id.
   Offline, the runner from last time is used.
2. `runner.py` looks for the `.md` file that contains the id: the current
   folder, Downloads, Desktop and Documents (and OneDrive's), then the rest
   of the home folder, then other drives. It skips hidden and program
   folders and OneDrive online-only files. With several copies, the newest
   is used.
3. It reads the file.

The Windows line has no `$`, so it works pasted into PowerShell, Command
Prompt or the Win+R box.

## Layout

- `src/steposaurus/`: the package: `pipeline.py` reads a pipeline file's
  `inputs`, `step` and `results` blocks; `check.py` lists its problems;
  `formula.py` and `units.py` work out formulas with units; `table.py` runs
  calculate, summarise, keep-only, skip and flag; `apps.py` reads app files
  as actions; `inputs.py` turns the person's inputs into values and a table;
`install.py` gets apps ready (pixi, uvx, downloads); `run.py` runs the steps
and writes the results folder (saved files, `left-out.csv`, `run.json`, and
`pipeline.txt`, a copy of the file as run).

```
uv run steposaurus check FILE.md --apps apps
uv run steposaurus run FILE.md --apps apps -i reads=path/to/folder -i shortest=30
uv run --all-extras steposaurus open FILE.md --apps apps
```
- `src/steposaurus/actions/`: the built-in actions, as Python functions
  with `@action` (`tables.py`: subtract-blanks, fit-line; `curves.py`:
  fit-standard-curve, read-off-curve; `images.py`: count-colonies,
  measure-gap, find-objects, measure-objects; `photos.py`: develop-raw,
  fix-exposure, straighten, resize, add-text). Heavy packages are optional
  groups (`images`, `photos`, `curves` in pyproject.toml), imported inside
  each action, so the check never needs them.
- `src/steposaurus/web/`: the browser page a pipeline runs in. `server.py`
  serves it on 127.0.0.1 only, with a secret in the address, and shows what a
  pipeline does and needs before anything is installed or run; `worker.py`
  is the process a run happens in; `ui.html` is the page (Setup, Run,
  Results). `phone.py` and `phone.html` let a phone send photos into a folder
  input: the page shows a QR code for an upload page on the local network,
  open only until Done is pressed. `envs.py` makes the environment a pipeline's actions need, pinned
  by `constraints.txt`, which is exported from `uv.lock`:
  `uv export --all-extras --no-hashes --no-emit-project --no-header --format requirements.txt -o src/steposaurus/constraints.txt`
- `site/`: what copy lines download from Pages. `runner.py` finds the pipeline
  file and opens its page with the published package, which
  `scripts/site-package.sh` puts in `site/pkg/` (Pages runs it on each push).
- `tests/pipelines/`: the five test pipelines, which must pass the check

- `site/`: served by GitHub Pages at https://simplesaurus.github.io/steposaurus/
  (`run.sh`, `run.ps1`, `runner.py`, and a landing page)
- `examples/example-pipeline.md`: a pipeline file as a user gets it
- `apps/`: app integrations, one CWL file per app ([how to add one](apps/README.md))
- `tools/`: `check_apps.py` (app files beyond what CWL checks), `test_apps.py` (installs and runs each app's test), `plan_tests.py` (what a CI run needs to test)
- `site/stego_cwl.py`: builds an app's command line from its CWL file
- `tests/`: unit tests for the runner's search
- `.github/workflows/check-pack.yml`: the app pipeline, reusable by lab packs
- `.github/workflows/test.yml`: runs the copy line itself on Windows
  (PowerShell and Command Prompt), macOS and Linux, from a clean machine

## Documentation

The documentation is in `docs/` (Markdown, built with MkDocs Material) and
is published at <https://simplesaurus.github.io/steposaurus/docs/>. It
follows [Diátaxis](https://diataxis.fr/): tutorials, how-to guides,
reference, and explanation. `scripts/docs.py` makes the parts that come
from the code (the actions list, the example pipelines, the tutorial's
download), and `--build` builds it into `site/docs/`:

```
uv run --all-extras --with mkdocs-material==9.8.3 python scripts/docs.py --build
```

`scripts/docs-screenshots.py` retakes the screenshots in `docs/images/`
from real runs (it needs Playwright).

## Testing locally

`STEPOSAURUS_BASE` points the scripts at another host, or at a folder
(Mac/Linux), and `STEPOSAURUS_HOME` at another setup folder:

```
python -m unittest discover -s tests -t .
cd examples && STEPOSAURUS_BASE=$PWD/../site STEPOSAURUS_HOME=/tmp/stego sh ../site/run.sh ygfymw2avi
```

## Licence

GPL-3.0, like Simplesaurus.
