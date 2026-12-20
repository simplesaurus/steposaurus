# Check and trim sequencing reads

## You'll need

```inputs
reads:
  label: a folder of FASTQ files from the sequencer, one per sample
  type: Directory
  names: "{sample}.fastq.gz"
shortest:
  label: shortest read to keep
  type: int
  default: 30
```

## Trim

Trims adapters (fastp finds them by itself) and low-quality read ends, and
leaves out reads shorter than the shortest read to keep. fastp's report shows
the quality before and after.

```step
action: trim-reads
shortest: $shortest
```

## Leave out samples with too few reads

Samples with under a million reads left after trimming are left out, and
listed in the results with the reason.

```step
skip: reads_after < 1_000_000
reason: fewer than a million reads after trimming
```

## Results

```results
save:
  trimmed: trimmed/
  report: quality-report.html
```
