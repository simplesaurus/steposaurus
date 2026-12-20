# Steposaurus

Steposaurus runs lab pipelines that are written as ordinary documents. A
pipeline is a Markdown file: sentences say what each step does, and short
blocks of settings tell the computer how. To run one, you paste one line
into a terminal. There is nothing to install first.

![The run screen while photos are being processed](images/run.png)

## Where to start

<div class="grid cards" markdown>

-   **Someone sent me a pipeline**

    Open the `.md` file, copy the line for your computer from the top, and
    paste it. [Run a pipeline you were sent](how-to/run-a-pipeline.md)
    walks through it.

-   **I want to try it first**

    [Run your first pipeline](tutorials/first-run.md) works out protein
    concentrations from example ELISA files in about ten minutes.

-   **I want to write my own**

    [Write your first pipeline](tutorials/first-pipeline.md), then copy
    the [example](examples/index.md) closest to your work and change it.

-   **I need to look something up**

    The [reference](reference/pipeline-file.md) lists every setting,
    [formula function](reference/formulas.md) and
    [action](reference/actions.md).

</div>

## What a pipeline looks like

````markdown
## Work out the concentrations

Reads each sample's concentration off the standard curve, then averages
its replicate wells.

```step
action: read-off-curve
curve: $curve
```

```step
summarise: concentration = mean(concentration)
for-each: sample
```
````

The sentences are for people. The blocks are for the computer. Anyone
can read what the pipeline does, and the run follows exactly what is
written.

## What you get from a run

Every run makes its own dated folder holding:

- the tables and pictures the pipeline saves;
- `run.json`, a record of what was run, with which inputs, on which
  computer and with which versions;
- a copy of the pipeline as it was;
- a list of anything left out, and why;
- a [report](how-to/report.md), if the pipeline asks for one.

Nothing else is left behind: see [What's kept on your computer](explanation/storage.md).
