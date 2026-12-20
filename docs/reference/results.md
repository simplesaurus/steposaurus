# Results and reports

A `results` block says what to save when the run finishes. Everything is
saved into the run's own folder: `results/<date>_<time>/`, next to the
pipeline unless the person chooses another output folder.

```results
save:
  concentration: concentrations.xlsx
  curve: standard-curve.png
chart:
  mark: point
  x: concentration
  y: reading
report: report.md
```

## save

Each line is *what: file name*.

| What | Saves |
|---|---|
| a column of numbers or text | the latest table with that column, as `.xlsx`, `.csv` or `.tsv` |
| a column of files, such as `circled` | those files, copied |
| a named result | its table, or its picture if it has one |
| a folder input's name | the files the steps ended with, such as finished photos |

When there are several files, they're numbered after the item, or named
with a pattern of columns in `{ }`:

```results
save:
  photos: "web/{date_taken:%Y-%m-%d}_{number:03}.jpg"
```

| In `{ }` | Gives |
|---|---|
| any column: `{plate}`, `{sample}` | its value |
| `{stem}` | the original file name without its extension |
| `{number}` | 1, 2, 3...; `{number:03}` gives 001, 002 |
| `{date_taken:%Y-%m-%d}` | a date in a chosen format |

A name ending in `/` puts the files in that folder under their item names.
Pictures are converted when the extension changes, such as `.tif` to
`.jpg`; give `quality: 85` to change the JPEG quality:

```results
save:
  photos:
    file: "web/{stem}.jpg"
    quality: 85
```

File names must stay inside the results folder, and can't end `.md`.

## chart

A chart on the results screen, saved as a Vega-Lite file
(`chart-1.vl.json`) that charting tools open.

| Setting | What it does |
|---|---|
| `mark` | `point`, `line` or `bar` |
| `x`, `y` | the columns across and up |
| `colour` | a column that gives each group its own colour |
| `data` | a named result to chart, if not the latest table with `x` and `y` |
| `title` | a title |

Several charts are a list:

```results
chart:
  - { mark: point, x: concentration, y: reading, title: Standards }
  - { mark: bar, x: sample, y: concentration }
```

## report

`report: report.md` writes a report of the run. A `report` block in the
pipeline gives the report's own text. See
[Make a report of each run](../how-to/report.md).

## What every run saves

Whatever the results block says, each run's folder also has:

| File | Holds |
|---|---|
| `run.json` | when it ran, who ran it, on which computer, every input, each step's rows and time, the versions of Steposaurus and its packages |
| `pipeline.txt` | the pipeline file exactly as it was run |
| `left-out.csv` | each item left out, with the step and the reason (only if any were) |
| `pictures/` | the pictures steps made along the way, such as circled colonies, shrunk to 1600 pixels |
