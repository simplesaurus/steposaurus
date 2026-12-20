# What's kept on your computer

Only your results grow as you run pipelines. Everything else Steposaurus
keeps stays about the same size, however many runs you do.

## Your results: grow with each run

Each run makes a folder in `results/` (or the output folder you chose)
with what the pipeline saves, its record (`run.json`), a copy of the
pipeline, and the pictures its steps made, shrunk to 1600 pixels across.
These are yours to keep, move or delete; Steposaurus never deletes them.

How big they are depends on the pipeline: a few kilobytes for a table of
concentrations, more when a pipeline saves photos.

Photos sent from a phone are kept too, in `phone-photos/` next to the
pipeline. They're your originals.

## Work files: deleted when the run ends

While a run works, each step writes its in-between files (full-quality
images, for photo pipelines) into a `work` folder in the run's folder.
When the run finishes, the pictures worth seeing are kept, shrunk, in the
run's `pictures/` folder, and `work` is deleted.

When a run fails or is stopped, its `work` folder is kept for working out
what went wrong. Only the latest one is kept: the one before is deleted.

## Steposaurus itself: a fixed size

Everything else is in the `.steposaurus` folder in your home folder:

| Folder | What it holds | Size |
|---|---|---|
| `bin`, `python` | uv and a private copy of Python | about 170 MB |
| `envs` | an environment for each set of packages pipelines need | 40–300 MB each, at most 4 |
| `cache` | downloads, so environments are made quickly | cleared past 2 GB |
| `allowed.json`, `last.json` | which pipelines you've allowed, and the inputs you chose last | tiny |

Environments for older versions of Steposaurus are deleted, and only the
four used most recently are kept. One you need again is remade, which
takes a minute.

To remove Steposaurus completely, delete the `.steposaurus` folder.
