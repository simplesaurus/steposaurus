# Quick reference

Everything a pipeline file can say, on one page. Each section links to its
full reference.

## The file

````markdown
# What the pipeline does

> Copy lines (from Share a pipeline)

What it's for, and anything to know before running it.

## You'll need

```inputs
photos:
  label: a folder of photos of the plates
  type: Directory
```

## A heading for each step

A sentence saying what the step does and why.

```step
action: count-colonies
```

## Results

```results
save:
  colonies: counts.xlsx
report: report.md
```
````

Blocks: `inputs` (one), `step` (one or more), `python` (any), `results`
(one), `report` (at most one), `packs` (at most one: the packs of actions it uses). Everything else is for people.
[The pipeline file](pipeline-file.md)

## Inputs

| You need | Write | Steps get |
|---|---|---|
| a folder of files | `type: Directory` | a row for each file: `file`, `file_name` |
| a table of information | `type: File`, `format: csv` | its columns, joined on shared columns |
| a number | `type: float`, `unit: mL`, `default: 0.1` | `$name` |
| a whole number | `type: int` | `$name` |
| a choice | `type: enum`, `symbols: [a, b]` | `$name` |
| yes or no | `type: boolean` | `$name` |
| text | `type: string` | `$name` |
| a token or password | `type: secret`, `key: host.example` | `$name`, kept in the keychain |
| any other file | `type: File` | `inputs["name"]` in Python |
| optional | `type: float?` | left out if blank |

| Setting | For |
|---|---|
| `label` | the question on the page |
| `names: "{well}_t{time}.tif"` | a folder: name parts become columns |
| `pairs: read` | a folder: pair files such as `_R1`/`_R2` |
| `format: [jpg, png]` | files: which kinds |
| `columns:` | a table: the columns it must have, with units |

[Inputs](inputs.md)

## Steps

| Step | Example |
|---|---|
| add columns | `calculate: area_mm2 = area_px * $mm_per_px` |
| one row per group | `summarise: [mean_od = mean(od)]` with `for-each: sample` |
| keep some rows | `keep-only: stars >= 3` with `reason: …` |
| leave out rows | `skip: od == ""` with `reason: …` |
| mark rows | `flag: cv > 0.2` with `reason: …` |
| ask the person | `ask: Does the curve look right?` with `show: curve` |
| an action | `action: count-colonies` with its settings |
| Python | a `python` block defining `each(file, row, folder)` |

| Any step can have | Does |
|---|---|
| `where: label == "standard"` | works on those rows only |
| `for-each: sample` | works within each group |
| `order-by: time` | orders each group, for `first()` and `last()` |
| `as: curve` | names what it makes: `$curve` |
| `in: $curve` | starts from a named result |

[Steps](steps.md) · [Do a step in Python](../how-to/python-step.md)

## Formulas

| Write | Means |
|---|---|
| `od`, `$volume`, `$curve.r_squared` | a column, an input, a named result's value |
| `+ - * / ** %` | arithmetic, with units kept |
| `== != < <= > >=`, `and or not` | tests |
| `log() log2() log10() exp() sqrt() abs() round()` | on each row |
| `year() month() day() hour() date()` | parts of dates |
| `mean() median() sum() min() max() std() count()` | one value per group |
| `first() last()` | in `order-by` order |
| `mean(od[label == "blank"])` | a value from other rows |

[Formulas](formulas.md)

## Actions

--8<-- "actions-list.md"

[Actions](actions.md), with every setting

## Results

| Write | Saves |
|---|---|
| `save: {conc: results.xlsx}` | the table with that column |
| `save: {circled: circled/}` | a column of files, in a folder |
| `save: {photos: "web/{stem}.jpg"}` | files, named from columns |
| `save: {curve: curve.png}` | a named result's picture or table |
| `chart: {mark: point, x: dose, y: od}` | a chart; `mark` is `point`, `line` or `bar` |
| `report: report.md` | a report of each run |

Name parts: `{column}`, `{stem}`, `{number:03}`, `{date_taken:%Y-%m-%d}`.
[Results and reports](results.md)

## Report

In a `report` block, `{{ }}` is filled in: `{{ date }}`, `{{ operator }}`,
`{{ status }}`, `{{ inputs }}`, `{{ steps }}`, `{{ left out }}`,
`{{ table }}`, `{{ table $curve }}`, `{{ picture curve.png }}`,
`{{ summary }}`, or any formula: `{{ mean(conc) }}`.
[Make a report of each run](../how-to/report.md)
