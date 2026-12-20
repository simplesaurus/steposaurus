"""Runs the sequencing-reads test pipeline with the real fastp (installed by
pixi), on the 20-read test file. Not a unit test: CI runs it on Linux and
macOS, where bioconda has fastp.

The pipeline leaves out samples with under a million reads, so the one
sample must be left out, with the read count fastp's report gives: which
shows the app ran, its JSON became columns, and the filter used them.
"""

import gzip
import json
import shutil
import sys
import tempfile
from pathlib import Path

import pandas as pd

from steposaurus.apps import load
from steposaurus.pipeline import read
from steposaurus.run import run_pipeline

repo = Path(__file__).resolve().parents[2]
tmp = Path(tempfile.mkdtemp())
reads = tmp / "reads"
reads.mkdir()
with open(repo / "apps/tests/fastp/reads.fastq", "rb") as src, gzip.open(reads / "sample1.fastq.gz", "wb") as dst:
    shutil.copyfileobj(src, dst)

r = run_pipeline(read(repo / "tests/pipelines/sequencing-reads.md"), {"reads": str(reads), "shortest": "20"},
                 load([repo / "apps"]), tmp / "results", log=print)
left = pd.read_csv(r.folder / "left-out.csv")
print(left.to_string())
record = json.loads((r.folder / "run.json").read_text())
print(json.dumps(record["steps"][0], indent=2))
assert list(left["sample"]) == ["sample1"], left
assert left["reads_before"][0] == 20, left
assert 0 < left["reads_after"][0] <= 20, left
assert left["reason"][0] == "fewer than a million reads after trimming"
assert record["steps"][0]["versions"] == {"fastp": "0.23.4"}
print("OK: fastp ran through the pipeline")
