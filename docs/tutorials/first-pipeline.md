# Write your first pipeline

In this tutorial you'll write a pipeline that takes a table of plant
heights and works out how fast the plants in each treatment grew. You'll
use the three parts every pipeline has: inputs, steps and results. It
takes about twenty minutes.

You need a text editor. Any will do: Notepad, TextEdit (in plain text
mode), VS Code, or a Markdown app like Simplesaurus or Obsidian.

## The data

Download [plants.csv](../examples/files/plants.csv). It has a row for
each plant:

| plant | treatment | start | end |
|---|---|---|---|
| P01 | control | 4.1 | 9.8 |
| P02 | control | 3.8 | 9.1 |
| P05 | fertiliser | 4.0 | 12.6 |
| P09 | shade | 4.2 | |
| ... | | | |

`start` and `end` are heights in centimetres, measured 14 days apart. One
plant has no end height because it died.

## 1. Start the file

Make a new file called `plant-growth.md` next to `plants.csv`, and write a
title and a sentence saying what the pipeline is for:

```markdown
# Plant growth by treatment

Works out how fast each plant grew, and the average for each treatment.
```

Everything you write in Markdown is for people. Steposaurus reads only the
fenced blocks you'll add next.

## 2. Say what it needs

Add a heading and an `inputs` block. Each input has a name, a `label`
that the page shows, and a `type`.

````markdown
## You'll need

```inputs
measurements:
  label: a row for each plant, with its treatment and its height at the start and end
  type: File
  format: csv
  columns:
    plant:
    treatment:
    start: cm
    end: cm
days:
  label: days between the two measurements
  type: int
  unit: day
  default: 14
```
````

`columns` lists the columns the table must have. Giving a unit (`cm`)
means Steposaurus keeps track of it, so a calculation can't mix up
centimetres and millimetres. The [inputs reference](../reference/inputs.md)
lists every kind of input.

## 3. Give it copy lines

A pipeline runs from a line pasted into a terminal, and that line names
the pipeline by an id. Go to [Share a pipeline](../how-to/share.md#make-the-copy-lines),
click **Make copy lines**, and paste what it gives you under the title.
The id is random; Steposaurus finds your file by looking for it.

You can paste your line now. The page opens and lists, under
**Problems**, anything that's wrong so far. It will say there are no steps
yet. Close the terminal window to stop it: whenever you change the file,
close the window and paste the line again.

## 4. Add the steps

Each step gets a heading, a sentence saying what it does, and a `step`
block. The sentence matters: it's what people read, and the check warns
when a step has none.

First, a plant with no end height can't be used, so leave it out and say
why:

````markdown
## Leave out plants with no end height

A plant with no end height can't be measured, so it's left out.

```step
skip: end == ""
reason: no end height, so the plant probably died
```
````

Then work out each plant's growth rate with a formula. A bare name like
`end` is a column. A name with `$` in front, like `$days`, is an input.

````markdown
## Work out each plant's growth

How many centimetres a day each plant grew.

```step
calculate: growth = (end - start) / $days
```
````

Because `start` and `end` are in cm and `$days` is in days, `growth` comes
out in cm/day without you saying so.

Finally, average the plants in each treatment:

````markdown
## Average each treatment

The mean growth of the plants in each treatment, and how many there were.

```step
summarise:
  - mean_growth = mean(growth)
  - plants = count(growth)
for-each: treatment
```
````

`summarise` turns many rows into one per group, and `for-each` says what
the groups are. The [steps reference](../reference/steps.md) has the other
kinds of step, and [formulas](../reference/formulas.md) lists the functions.

## 5. Say what to keep

A `results` block says what to save in the results folder:

````markdown
## Results

```results
save:
  mean_growth: growth.xlsx
chart:
  mark: bar
  x: treatment
  y: mean_growth
report: report.md
```
````

This saves a spreadsheet, draws a bar chart on the results screen, and
writes a [report](../how-to/report.md) summarising the run.

## 6. Run it

Paste your copy line again. If the page lists problems, it says which
line each is on and what to change. When there are none, choose
`plants.csv` for the measurements and click **Run**.

On the results screen you'll see each treatment's mean growth in cm/day
and a bar chart. P09 is in `left-out.csv`, with its reason. The results
folder also has `report.md`.

## The whole file

Without the copy lines, which are different for every pipeline:

````markdown
# Plant growth by treatment

Works out how fast each plant grew, and the average for each treatment.

## You'll need

```inputs
measurements:
  label: a row for each plant, with its treatment and its height at the start and end
  type: File
  format: csv
  columns:
    plant:
    treatment:
    start: cm
    end: cm
days:
  label: days between the two measurements
  type: int
  unit: day
  default: 14
```

## Leave out plants with no end height

A plant with no end height can't be measured, so it's left out.

```step
skip: end == ""
reason: no end height, so the plant probably died
```

## Work out each plant's growth

How many centimetres a day each plant grew.

```step
calculate: growth = (end - start) / $days
```

## Average each treatment

The mean growth of the plants in each treatment, and how many there were.

```step
summarise:
  - mean_growth = mean(growth)
  - plants = count(growth)
for-each: treatment
```

## Results

```results
save:
  mean_growth: growth.xlsx
chart:
  mark: bar
  x: treatment
  y: mean_growth
report: report.md
```
````

## Next

- To give it to someone, send them the file: see [Share a pipeline](../how-to/share.md).
- Look through the [examples](../examples/index.md) for steps that work on
  photos, microscope images and plate reader files.
