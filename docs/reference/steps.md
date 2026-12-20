# Steps

Each `step` block does one thing to the table of items. It has one main
setting, which says what kind of step it is, and may have others.

| Main setting | What the step does |
|---|---|
| `action` | runs an [action](actions.md): counting colonies, fitting a curve, resizing photos |
| `calculate` | adds or changes columns with [formulas](formulas.md), keeping every row |
| `summarise` | turns the rows into one row for each group |
| `keep-only` | keeps the rows a test is true for, and leaves out the rest |
| `skip` | leaves out the rows a test is true for |
| `flag` | marks the rows a test is true for, and keeps them |
| `ask` | stops to ask the person running it a question |

A step in Python is a `python` block instead: see
[Do a step in Python](../how-to/python-step.md).

## calculate

```step
calculate: cfu_per_ml = colonies * dilution / $volume_plated
```

Several at once, in order: a later formula can use an earlier one's column.

```step
calculate:
  - temp_c = (temp_f - 32) * 5 / 9
  - month = month(date)
```

With `for-each`, functions like `mean()` and `max()` work within each
group, and every row gets its group's value:

```step
calculate: relative = od / max(od)
for-each: well
```

## summarise

```step
summarise:
  - mean_growth = mean(growth)
  - plants = count(growth)
for-each: treatment
```

The result has a row for each group, with the `for-each` columns and the
summary columns. Without `for-each`, it has one row. Each formula must
give one value for its group, so use `mean()`, `sum()`, `count()`,
`first()` and the like.

## keep-only, skip and flag

```step
skip: status == "error" or temp_f == ""
reason: the logger reported a fault
```

Each needs a `reason`. Left-out rows are listed in `left-out.csv` with the
step and the reason. Flagged rows stay, with the reason in a `flag`
column.

## ask

```step
ask: Does the curve look right?
show: curve
```

The run stops, shows the question and the pictures in `show` (a column or
a named result), and waits. **Yes, continue** goes on; the person can
leave items out first, with a reason. **No** stops the run.

## action

```step
action: count-colonies
smallest: 0.3 mm
colonies_are: lighter
```

The action's own settings go beside `action`. [Actions](actions.md) lists
each one's settings and the columns it adds. An action that makes a
result, such as `fit-standard-curve`, needs `as:` to name it.

## Settings every step can have

| Setting | What it does |
|---|---|
| `where` | works on only the rows a test is true for: `where: label == "standard"`. The other rows are kept; a column the step adds is blank for them. |
| `for-each` | does it for each group of rows with the same value in these columns: `for-each: sample` or `[station, month]` |
| `order-by` | orders the rows in each group, for `first()` and `last()` |
| `as` | names what the step makes, so later steps can use it as `$name` |
| `in` | starts from a named result instead of the current table: `in: $curve` |

## Named results

`as:` keeps a copy of what a step made under a name. Later formulas use
its values with `$`: if it's one row, `$curve.r_squared` is a number; a
step can start from it with `in: $curve`; and the results block can save
it by name.
