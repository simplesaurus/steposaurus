# Do a step in Python

When no [action](../reference/actions.md) does what a step needs, the step
can be written in Python, in the pipeline file itself. Use one for a
small job that only this pipeline needs. Most of the work is usually done
by an existing Python library, which you name and Steposaurus installs.

## A step on each item

Write a `python` block that defines `each`. It runs once for each item:

````markdown
## Find the main colours

Finds the colours that make up most of each picture.

```python
# Find the main colours, from most to least of the picture.
# packages: pylette==6.0.0
from pylette import extract_colors


def each(file, row, folder):
    palette = extract_colors(image=str(file), palette_size=int(inputs["colours"]), sort_mode="frequency")
    colours = [c for c in palette.colors if c.frequency > 0]
    palette.save(w=80, h=80, filename=str(folder / "palette"), extension="png")
    return {
        "palette": " ".join(c.hex for c in colours),
        "main_colour": colours[0].hex,
        "swatches": folder / "palette.png",
    }
```
````

`each` is given:

| Name | What it is |
|---|---|
| `file` | the item's file, as a `Path` |
| `row` | the item's other columns, as a dict: `row["plate"]` |
| `folder` | an empty folder for files the step makes |

It returns a dict of columns to add or change. Return `"file"` to pass a
new file on to the next step, such as a cropped photo. A returned picture
(`.png`, `.jpg`) appears on the run screen as the item is done.

If `each` raises an error for one item, the run pauses and offers to try
again, leave the item out, or end the run, just as for an action.

## A step on the whole table

Define `table` instead, to work on all the rows at once. It gets a pandas
DataFrame and returns the new one, which can have more or fewer rows than
it was given, such as a row for each measurement in a file:

```python
# Number the samples in the order they were run.
def table(df):
    df = df.sort_values("run_time")
    df["run_order"] = range(1, len(df) + 1)
    return df
```

## The first comment lines

The comment lines at the top say what the block does. The page shows them
in the steps list and on the screen where the pipeline is allowed, and
`run.json` records them. The check warns when a block has none.

## Packages

A `# packages:` line names what to install, as you would for `pip`, with
an exact version so the pipeline runs the same way next year:

```python
# packages: opencv-python-headless==5.1.0.95, scikit-learn==1.8.0
```

They're installed into Steposaurus's own folder the first time, and listed
on the allow screen beside the code itself. Only plain names and versions
are allowed: no web addresses or `pip` options.

pandas, numpy and Pillow are always there and need no line.

## Inputs

`inputs` holds the pipeline's inputs by name. Numbers are given in the
input's unit, and files and folders as text: `inputs["colours"]`,
`inputs["plate_diameter"]`.

## When to write an action instead

A Python block belongs to one pipeline. If several pipelines need the same
step, it's better as an action they all share: see the
[actions reference](../reference/actions.md).
