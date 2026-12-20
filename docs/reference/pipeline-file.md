# The pipeline file

A pipeline is a Markdown (`.md`) file. Steposaurus reads its title, its
headings, the paragraph under each heading, and these fenced blocks:

| Block | What it holds | How many |
|---|---|---|
| ` ```inputs ` | what the person running it gives: [Inputs](inputs.md) | usually one |
| ` ```step ` | one step: [Steps](steps.md) | one or more |
| ` ```python ` | a step written in Python: [Do a step in Python](../how-to/python-step.md) | any |
| ` ```results ` | what to save and chart: [Results and reports](results.md) | usually one |
| ` ```report ` | the report's own text: [Make a report](../how-to/report.md) | at most one |
| ` ```packs ` | packs of actions the steps use: [Packs](#packs) | at most one |

Everything else is for people and is left alone: other paragraphs, lists,
pictures, tables and other code blocks, including the copy lines.

## The shape of a pipeline

````markdown
# Title: what the pipeline does

> Copy lines (made on the Share a pipeline page)

A paragraph or two: what it's for, and anything to know before running it.

## You'll need

```inputs
...
```

## A heading for each step

A sentence or two saying what the step does and why.

```step
...
```

## Results

```results
...
```
````

- The first `#` heading is the pipeline's title.
- A step belongs to the heading above it. Several step blocks can sit
  under one heading, when together they do one thing; the page shows them
  as one step.
- The paragraph under a step's heading is shown beside the step on the
  page. The check warns when a step has none.

## Settings blocks

`inputs`, `step` and `results` blocks are written in YAML: a name, a colon,
and a value, with indented lines for settings inside a setting.

```step
calculate: cfu_per_ml = colonies * dilution / $volume_plated
where: plate_found == "yes"
```

A list can be written either way:

```step
for-each: [station, month]
```

```step
summarise:
  - mean_temp = mean(temp_c)
  - readings = count(temp_c)
for-each: station
```

Text with a colon or `#` in it needs quotes: `names: "{well}_t{time}.tif"`.

## Names

Names of inputs, columns and results are letters, digits and `_`, starting
with a letter: `volume_plated`, `od600`, `time_point`. In formulas a bare
name is a column and `$name` is an input or a named result.

## Checking a file

Steposaurus checks the whole file every time it opens it, and lists each
problem with its line: a misspelt setting, a column no step makes, a
formula with mismatched units. Nothing runs until the errors are fixed.
Warnings, such as a step with no sentence, don't stop a run.

## Packs

A pack is a git repository of [app files and Python actions](https://github.com/simplesaurus/steposaurus/tree/main/apps)
that a lab or team keeps for its own pipelines. A `packs` block names the
ones a pipeline's steps use, so whoever runs it needs nothing set up first:

```packs
- git: https://github.com/example-lab/lab-pack
  ref: v1.2
- git: https://git.example.com/me/private-pack
  ref: 3f2c1a9d
  token: pack_token
```

| Setting | What it is |
|---|---|
| `git` | The repository's https address. |
| `ref` | A tag or commit. Required, so the pipeline runs the same code each time. |
| `token` | For a private repository: the name of a [secret input](inputs.md#a-secret) holding a token that can read it. |
| `host` | Optional: what kind of server it is. `github` (github.com or GitHub Enterprise), `gitlab` (gitlab.com or a GitLab server), or `git` for any other, such as Gitea or Bitbucket. Left out, github.com is GitHub and any other address is taken to be GitLab. |

The first time the pipeline opens, each pack is downloaded as an archive
(from GitHub, or from a GitLab server's API), so the computer doesn't need
git. If that fails and git is installed, git fetches it with the person's
own sign-in. A `host: git` pack is always fetched by git, which needs git
installed; its token is sent as a Bearer header, which Gitea and Bitbucket
access tokens accept. Packs are kept in `.steposaurus/packs` in the home folder, so
a pipeline that has run once works offline. A private pack that needs its
token shows a problem on the page: type the token and press **Get the
packs**.

The page lists the packs, with the commit each one is at, beside the steps
before anything runs, and `run.json` records them. Running a pack's code is
trusting the pack, as running the file's own Python is.
