# Inputs

An `inputs` block lists what the person running the pipeline gives. Each
input has a name, used in formulas as `$name`, and settings.

```inputs
photos:
  label: a folder of photos of the plates, taken from above
  type: Directory
  names: plate{plate}.jpg
volume_plated:
  label: volume spread on each plate
  type: float
  unit: mL
  default: 0.1
```

## Settings

| Setting | What it does |
|---|---|
| `label` | The question the page asks. Say what's wanted, not what it's called. |
| `type` | What kind of value it is (below). Add `?` to make it optional: `float?`. |
| `default` | The value given unless the person changes it. |
| `unit` | A number's unit: `mL`, `min`, `px`, `ng/mL`. The person can type another of the same kind (`50 µL` for `mL`). |
| `symbols` | For `type: enum`, the choices. |
| `format` | For files and folders, the file types: `xlsx`, or a list `[jpg, png]`. |
| `names` | For folders, the pattern file names follow: each `{part}` becomes a column. |
| `pairs` | For folders, a part of the name that pairs files: see below. |
| `columns` | For tables, the columns it must have: a list, or each column on its own line with its unit. |
| `form` | `plate-map` or `sample-sheet`: a table laid out by well or sample. |
| `wells` | For a plate map, the plate size, such as 96. |
| `labels` | For a plate map, the labels the wells can have: `[standard, blank, sample]`. |
| `value` | For a plate reader's time-series export, what to call the reading column: `od`. |
| `optional` | `true` to make an input optional. |

## Types

| Type | What the person gives | In formulas |
|---|---|---|
| `int`, `float` | a number, with its unit if it has one | a number with its unit |
| `string` | text | text |
| `boolean` | yes or no | true or false |
| `enum` | one of the `symbols` | text |
| `File` | a file, chosen with **Browse...** | its path; a table is read in |
| `Directory` | a folder, chosen with **Browse...** or **From phone...** | a row for each file |

## A folder of files

A `Directory` input makes a row for each file, with columns `file` and
`file_name`. For photos it adds `stars`, the star rating from digiKam,
Lightroom and the like, and `date_taken`, from the camera.

With `names`, each part of the name becomes a column:

```inputs
images:
  label: a folder of images, one for each well at each time point
  type: Directory
  names: "{well}_t{time_point}.tif"
```

`B03_t12.tif` gives `well` = B03 and `time_point` = 12. Digits become
numbers, so `plate07.jpg` matches plate 7 in a sample sheet. Files whose
names don't fit are left out, and the page lists them.

With `pairs`, files that differ only in that part become one row. For
`names: "{sample}_R{read}.fastq.gz"` and `pairs: read`, the two files of
each sample give one row with columns `file_1` and `file_2`.

## A table

A `File` input of type `csv`, `tsv`, `xlsx` or `xls` is read as a table.
`columns` says which columns it must have, so a wrong file is caught
before the run. To give columns units, list them with their units:

```inputs
measurements:
  label: a row for each plant
  type: File
  format: csv
  columns:
    plant:
    start: cm
    end: cm
```

A plate reader's export with a row for each time and a column for each
well is turned into a row for each well at each time, with `well`, `time`
(in minutes) and the reading, named by `value`.

## Joining inputs

When a pipeline has more than one table, the steps start from the first
folder input (or the first table if there's no folder), and the others'
columns are joined on to it by the columns they share, such as `plate`,
`well` or `sample`. Values that mean the same match: plate `7`, `07` and
`7.0`; well `A1` and `A01`. The page notes items that found no match.
