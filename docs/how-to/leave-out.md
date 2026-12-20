# Leave items out, or deal with one that fails

An *item* is one row of what the pipeline works through: a well, a plate
photo, a sample. There are four ways an item ends up left out, and every
one is recorded in the results folder's `left-out.csv`, with the reason.

## Before the run: untick it

On the Setup tab, the **Items** list has a tick box for each item. Untick
any you don't want, for example a well you know was contaminated. They're
listed in `left-out.csv` as *Not selected at setup*.

## During the run: when an item fails

If a step can't handle an item, such as a photo that's blurred or a file
that won't open, the run pauses and asks what to do:

- **Try again**, once the cause is fixed: a file still copying, say, or a
  full disk;
- **Leave out** the item and carry on with the rest: the error message
  becomes its reason;
- **End run here**: the results so far are kept, marked incomplete.

## During the run: when the pipeline asks

Some pipelines stop to let you check something, such as a standard curve
or the colonies found on each plate. The question shows the pictures and
the items. To leave one out, choose it, click **Leave out** and type a
reason. Then click **Yes, continue**.

## In the pipeline: a rule

A pipeline can leave out items itself with a `skip` or `keep-only` step,
which must give a reason:

```step
skip: colonies > 300
reason: too many colonies to count
```

To keep an item but mark it, use `flag`. Flagged items stay in the
results, with the reason in a `flag` column:

```step
flag: concentration > $curve.highest
reason: above the highest standard
```
