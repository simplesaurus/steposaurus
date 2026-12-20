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
