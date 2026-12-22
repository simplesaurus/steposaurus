# Make a report of each run

A report is a Markdown file written into the results folder when a run
ends. It opens in any Markdown app, prints well, and can be pasted into a
lab notebook or electronic notebook.

## The automatic report

Add one line to the pipeline's `results` block:

```results
save:
  concentration: concentrations.xlsx
report: report.md
```

Every run then writes `report.md` with:

- the status (complete, stopped or failed), start and finish times, who
  ran it and on which computer;
- the inputs;
- each step, with how many rows went in and out and how long it took;
- the saved tables (the first 30 rows; a table too wide to read as text, wider than 100 characters, is written a row at a time, each value on its own line) and pictures;
- what was left out, and why.

A run that stops or fails gets a report too, saying where it stopped.

## Your own report

To write the report yourself, add a `report` block anywhere in the
pipeline, usually under *Results*. Write it as you'd like the report to
read, and put `{{ }}` where Steposaurus should fill something in:

````markdown
```report
# ELISA, {{ date }}

Run by {{ operator }}. The standard curve's r² was {{ $curve.r_squared }}.

{{ count(sample) }} samples were measured, with a mean concentration of
{{ mean(concentration) }}.

{{ table }}

{{ picture standard-curve.png }}

## Details

{{ summary }}
```
````

With a `report` block, the report is written even without `report:` in
the results block. Use `report:` to give it another name.

## What you can fill in

| Write | You get |
|---|---|
| `{{ title }}` | the pipeline's title |
| `{{ date }}`, `{{ started }}`, `{{ finished }}` | when it ran |
| `{{ operator }}`, `{{ computer }}` | who ran it, and where |
| `{{ status }}` | *Complete*, or why it stopped |
| `{{ inputs }}`, `{{ steps }}`, `{{ left out }}` | each as a table |
| `{{ table }}` | the last table |
| `{{ table $curve }}` | a named result's table |
| `{{ pictures }}`, `{{ files }}` | every saved picture, or a list of the saved files |
| `{{ picture standard-curve.png }}` | one saved picture |
| `{{ summary }}` | the whole automatic report, without its title |
| `{{ mean(concentration) }}` | any [formula](../reference/formulas.md), worked out over the last table |
| `{{ $curve.r_squared }}`, `{{ $volume }}` | a named result's value, or an input |

A formula must give one value, so use `mean()`, `sum()`, `count()`,
`first()` and the like. Numbers keep their units: *0.61 cm/d*.

The page checks a report block's formulas before running, and lists any
that are wrong. If one fails during a run, the report says so in bold
where its value would be, and the run itself isn't affected.
