# App integrations

Each file here teaches Steposaurus to use one app: which actions a
pipeline's steps can name to use it, what it takes and makes, how to call it, and how
to get it. A file is a [CWL](https://www.commonwl.org/user_guide/)
`CommandLineTool`, so it is checked by CWL's own validator and works in other
CWL runners, plus a few `stego:` fields for what CWL doesn't cover.

A lab's own apps (in-house or proprietary tools) go in the same format in the
`apps/` folder of the lab's pack, which can be a private repository.

## Adding one

1. Copy [`fastp.cwl`](fastp.cwl) to `apps/<app>.cwl`.
2. Describe the command in plain CWL: `baseCommand`, `arguments`, and
   `inputs` and `outputs`, each with a `label` (it's what the form and the
   results page show). Give files an [EDAM](https://edamontology.org) `format`
   where one exists, so the runner can check a file is the right kind before
   it runs.
3. Add the `stego:` fields below.
4. Give it a test (`stego:test`, below) with a small input in
   `apps/tests/<app>/`.
5. Check it:

   ```
   uvx --from cwltool cwltool --validate apps/<app>.cwl
   uvx --with pyyaml python tools/check_apps.py apps/*.cwl
   uvx --with pyyaml python tools/test_apps.py apps/<app>.cwl   # installs and runs it here
   ```

6. Open a pull request. CI checks every app file, then installs and runs
   your app on each system it says it installs on.

## The stego: fields

Declare the namespace at the top:

```yaml
$namespaces:
  stego: https://simplesaurus.github.io/steposaurus/ns#
```

**`stego:actions`** (required): the action names pipelines use in a step,
as in `action: trim-reads`. Lowercase words joined by `-`, naming the lab
work, not the software (`trim-reads`, not `run-fastp`). A name can't be used
by two apps. The step's other settings are the tool's CWL `inputs`, by their
ids:

```step
action: trim-reads
shortest: 30
```

**`stego:install`** (required): ways to get the app, tried in order. Each entry
has exactly one of:

| Key | Gets it from | Example |
|---|---|---|
| `conda` | conda-forge or Bioconda, through the runner's own conda | `conda: bioconda::fastp` |
| `pip` | PyPI, into the pipeline's Python | `pip: <package>==<version>` |
| `winget` | Windows Package Manager | `winget: <package id>` |
| `brew`, `brew-cask` | Homebrew on a Mac | `brew-cask: <name>` |
| `download` | a file to download and unpack; needs `sha256` | `download: <url>`, `sha256: <hash>` |
| `guided` | nothing: shows the person what to do, for apps that need a licence or admin rights | `guided: Ask IT to install MATLAB R2025b`, `url: <page>` |

An entry can add `system: windows`, `mac` or `linux` (or a list) when it only
works on some systems; with none it is for all three. A system with no entry
is shown as unsupported before the run starts. Pin the version wherever the
installer allows, and give the same version in CWL's `SoftwareRequirement`.

**`stego:find`** (optional): how to find an app that's already installed.
`version:` is a command that prints its version; `windows:`, `mac:`, `linux:`
list paths where it's usually installed.

**`stego:test`** (required): a small run that shows the app works. `job` is a
CWL job object (the input values; paths relative to the app file), and
`expect` names the outputs a working run makes, each of which must be a file
that isn't empty:

```yaml
stego:test:
  job:
    reads: {class: File, path: tests/fastp/reads.fastq}
    shortest: 20
  expect: [trimmed, report]
```

Keep the input tiny (kilobytes, seconds to run): it runs on every change to
the app, on every system.

## Setting up a computer from the app files

The app files say exactly what to install, so they also set up a computer for
someone working on the pack (a new lab member, a new analyst), in one command
from the pack's folder:

```
uv run tools/setup.py            # from a Steposaurus checkout: the path to it
```

Conda and pip packages go into one environment for the pack (`pixi.toml`
and `pixi.lock`, pinned to the versions the app files give; commit both so
everyone gets the same); downloads are fetched and checked; installs for
the whole computer (winget, Homebrew) are asked about first; guided ones
are listed for a person to do. `pixi shell` then opens a terminal with
everything, and editors can use its Python.

**Checking a computer is set up:**

```
uv run tools/setup.py --check          # installed, at the pinned versions?
uv run tools/setup.py --check --deep   # and does each app's own test pass here?
```

It changes nothing, and exits with 1 if anything is wrong, so it can run at
login, before a run, or in CI. Pass `check-setup: true` to the pipeline below
to have CI set up every app as a new member would and then check it.

## Testing a lab pack automatically

A lab pack (public or private) gets the same checks as this repository by
adding one file, `.github/workflows/steposaurus.yml`:

```yaml
name: Steposaurus
on: [push, pull_request, workflow_dispatch]
jobs:
  apps:
    uses: simplesaurus/steposaurus/.github/workflows/check-pack.yml@main
    with:
      systems: linux          # add windows, mac if the lab uses them
```

Each push then checks every app file and installs and runs the apps that
changed. To run every app (for example once a week, to notice a package or
download that has gone), add `schedule: [{cron: "0 4 * * 1"}]` under `on:`;
scheduled and button-started runs test everything.

**What it costs.** Public repositories run free. A private repository spends
its account's GitHub Actions minutes, so the pipeline is kept small: the file
checks take one short Linux job; only changed apps are installed and run;
only on the systems listed (macOS minutes cost about ten times Linux ones,
Windows nearly twice); one job per system, each stopped after 15 minutes.
A lab that only uses Windows PCs can list just `windows`.

## What the runner doesn't support

The runner works on a PC with nothing installed, so it reads a subset of CWL:
no JavaScript expressions (`InlineJavascriptRequirement`), no containers
(`DockerRequirement`), no shell command lines (`ShellCommandRequirement`). CWL parameter references such as
`$(inputs.reads.nameroot)` need no JavaScript and will be supported. (Running apps isn't written yet: the runner only finds and reads pipeline files so far.)
