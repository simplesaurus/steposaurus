# Inputs

An `inputs` block lists what the person running the pipeline gives: their
files, and any numbers or choices the steps need. Each input becomes a
question on the pipeline's page, and its answer reaches the steps in one of
three ways, depending on what it is.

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

## How an input reaches the steps

| What the person gives | Write | What the steps get |
|---|---|---|
| A folder of files: photos, images, reads | `type: Directory` | **The items.** A row for each file, with columns `file` and `file_name`. Each step runs on every row. |
| A table: a sample sheet, plate map, plate reader export | `type: File` with `format: csv` (or `tsv`, `xlsx`, `xls`) | **Columns joined onto the items**, matched on the columns they share, such as `plate` or `well`. With no folder input, the table's rows are the items. |
| A number, text, yes or no, or a choice | `type: float`, `int`, `string`, `boolean` or `enum` | **One value**, written `$name` in formulas and step settings: `calculate: cfu_per_ml = colonies / $volume_plated`. |
| Any other file: a model, a reference | `type: File` | **Its path**, for a [Python step](../how-to/python-step.md): `inputs["name"]`. |

So most pipelines have one folder input, for the things to process, and
perhaps a table that says what each of them is. The rest are settings the
person may want to change, each with a `default`.

A pipeline with no folder or table input has a single item, a row with no
columns of its own, so each step runs once: one that calls a service, say,
or makes something from the settings alone.

An optional input left blank (`type: string?`) can still be given to a step
setting as `$name`: the setting then takes its own default, as if it
weren't given. A formula that uses a blank input stops the run and says so.

### The person's side

The page shows each input as a field, with its `label` as the question:

- **A folder** has **Browse...**, which shows how many files fit, and
  **From phone...**, which takes photos straight from a phone.
- **A file** has **Browse...**, which shows only files of its `format`.
- **A number** can be typed with a unit: `50 µL` for an input in `mL` is
  taken as 0.05 mL. A plain `50` is in the input's own unit.
- **A choice** is a list of its `symbols`, and **yes or no** a list of
  the two.

The inputs are checked before anything runs: a missing file, a table
without a column the pipeline needs, or a number in the wrong unit is
listed under **Problems** on the page, and the run can't start until it's
put right. Values can also be given on the
[command line](command-line.md) with `-i name=value`.

### Using the items in steps

Items from a folder have these columns, which steps can use by name:

| Column | What it holds |
|---|---|
| `file` | the file. Actions that work on files use it, and change it when they make a new one. |
| `file_name` | its name, such as `plate07.jpg` |
| each `{part}` of `names` | `plate` = 7 for `plate{plate}.jpg` |
| `stars`, `date_taken` | for photos: the star rating and when it was taken |
| a table's columns | joined on, as above |

Steps add their own columns as they go: `calculate: area_mm2 = area_px *
$mm_per_px` makes `area_mm2` for each item.

## Settings of an input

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
| `secret` | a token or password, typed once | for step settings and Python, never in formulas' output files |

## A secret

A token or password the pipeline needs, such as one for a service it
calls:

```inputs
token:
  label: your access token for the service
  type: secret
  key: service.example.com
  env: SERVICE_TOKEN
```

The person types it once. It's kept in the computer's keychain (Keychain
on a Mac, Credential Manager on Windows, the Secret Service on Linux), and
the page says it's saved from then on. It's never written to a file: on a
computer with no keychain, it's kept in memory until the page closes and
typed again next time. It never goes into the run's files, the remembered
inputs or the log: `run.json` and the report say "(secret)".

| Setting | What it does |
|---|---|
| `key` | Which secret it is. Pipelines with the same `key` share it, so a token is typed once for all of them. Without one, it belongs to this pipeline. |
| `env` | An environment variable to use when it's set, for a machine that's given the token that way, such as a CI runner. Environment variables on a person's computer usually come from a file in plain text (`~/.zshenv`, say), so leave `env` out where the keychain will do. |

A secret can't have a `default`, since the file is for anyone to read.
Steps get it as `$name`, and Python as `inputs["name"]`. Keep it out of
what a step returns or prints: a column or a printed line is shown as it is.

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

A name with no parts picks one file: `names: ait.py` gives a single item,
the folder's `ait.py`, and the other files aren't listed as left out.

With `pairs`, files that differ only in that part become one row. For
`names: "{sample}_R{read}.fastq.gz"` and `pairs: read`, the two files of
each sample give one row with columns `file_1` and `file_2`: a paired
file's column is `file_` and its value of that part. For
`names: "{table}_{stage}.csv"` and `pairs: stage`, they're `file_before`
and `file_after`.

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
