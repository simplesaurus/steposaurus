# Check and trim sequencing reads

> **To run this pipeline**, copy the line for your computer, paste it into the window named below, and press Enter. You don't need to install anything first.
>
> **Windows**: open the Start menu, type `PowerShell`, open it, and paste:
>
> ```
> powershell -NoProfile -ExecutionPolicy Bypass -c "irm https://simplesaurus.github.io/steposaurus/run.ps1 | iex; steposaurus xpsojpk3dx"
> ```
>
> **Mac**: open the *Terminal* app (Applications → Utilities) and paste the line below.
>
> **Linux**: open a terminal and paste the line below.
>
> ```
> (curl -LsSf https://simplesaurus.github.io/steposaurus/run.sh || wget -qO- https://simplesaurus.github.io/steposaurus/run.sh ) | sh -s -- xpsojpk3dx
> ```
>
> The first run sets things up and takes about a minute. Keep this file saved on the computer; the command finds it by itself.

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
