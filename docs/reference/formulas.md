# Formulas

Formulas are used in `calculate`, `summarise`, `keep-only`, `skip`,
`flag`, `where` and reports. They're written like spreadsheet formulas,
but with column names instead of cell addresses, and they work on a whole
column at once.

```step
calculate: cfu_per_ml = colonies * dilution / $volume_plated
```

## Names

| Write | Means |
|---|---|
| `colonies` | the column `colonies` |
| `$volume_plated` | the input `volume_plated` |
| `$curve.lowest` | the value `lowest` of the named result `curve` |
| `"standard"` | the text *standard* |
| `""` | a blank cell |
| `2.5` | a number |

## Operators

| Kind | Operators |
|---|---|
| Arithmetic | `+` `-` `*` `/`, `**` (power), `%` (remainder) |
| Comparison | `==` `!=` `<` `<=` `>` `>=` |
| Logic | `and`, `or`, `not` |
| Grouping | `( )` |

## Units

Numbers keep their units through a formula, so results come out in the
right unit without you writing it. A column's unit comes from its input
or from the action that made it; an input's from its `unit` setting.

- `(end - start) / $days` with cm and days gives cm/day.
- Adding mL to µL works; adding mL to mm is an error, found when the file
  is checked.
- `log()`, `exp()` and powers of a column need a plain number with no
  unit; divide by something with the same unit first.

## Functions

Functions that work on each row:

| Function | Gives |
|---|---|
| `log(x)`, `log2(x)`, `log10(x)` | logarithms: natural, base 2, base 10 |
| `exp(x)`, `sqrt(x)`, `abs(x)` | e to the power, square root, size without sign |
| `round(x)` | rounded to a whole number |
| `year(d)`, `month(d)`, `day(d)`, `hour(d)` | part of a date or time |
| `date(d)` | the day alone, without the time |

Functions that turn a column into one value, over the whole table or over
each `for-each` group:

| Function | Gives |
|---|---|
| `mean(x)`, `median(x)` | the average |
| `sum(x)` | the total |
| `min(x)`, `max(x)` | the smallest, the largest |
| `std(x)` | the standard deviation |
| `count(x)` | how many rows have a value |
| `first(x)`, `last(x)` | the first or last value, in `order-by` order |

Blank cells are skipped by all of these except `first()` and `last()`,
which give the first or last row's value even when it's blank.

## Picking rows inside a function

Square brackets pick the rows a test is true for. Inside any of the
functions that make one value, this picks a value from another row of the
same group:

```step
calculate: delta_ct = ct - first(ct[target == $reference_gene])
for-each: sample
```

For each sample, this takes away the reference gene's Ct from each
target's Ct.

## Tests

`keep-only`, `skip`, `flag` and `where` need a test: a formula that is
true or false for each row.

```step
keep-only: stars >= $fewest_stars
reason: rated below the fewest stars
```

`colonies > 300`, `label == "standard"`, `plate_found == "yes" and
colonies < 300`, `end == ""` (the cell is blank).
