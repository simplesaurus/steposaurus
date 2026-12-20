#!/usr/bin/env cwl-runner
# fastp: an app integration for Steposaurus. Plain CWL, plus the stego: fields
# (see README.md in this folder).
cwlVersion: v1.2
class: CommandLineTool
label: "fastp: checks and trims sequencing reads"
doc: |
  Trims adapters and low-quality ends from FASTQ reads and writes an HTML
  quality report. https://github.com/OpenGene/fastp

$namespaces:
  stego: https://simplesaurus.github.io/steposaurus/ns#
  edam: http://edamontology.org/
  s: https://schema.org/

stego:actions:
  - trim-reads
stego:install:
  # Bioconda builds for Linux and macOS only, so on Windows the runner says
  # fastp isn't available there rather than failing part-way.
  - conda: bioconda::fastp
    system: [linux, mac]
stego:find:
  version: [fastp, --version]
# Run by tools/test_apps.py on every system the app installs on. The job is a
# CWL job object; paths are relative to this file.
stego:test:
  job:
    reads: {class: File, path: tests/fastp/reads.fastq}
    shortest: 20
  expect: [trimmed, report]

hints:
  SoftwareRequirement:
    packages:
      fastp:
        specs: ["https://anaconda.org/bioconda/fastp"]
        version: ["0.23.4"]

baseCommand: fastp
arguments: [--out1, trimmed.fastq.gz, --html, report.html, --json, report.json]

inputs:
  reads:
    type: File
    label: the reads
    format: edam:format_1930
    inputBinding: {prefix: --in1}
  shortest:
    type: int
    default: 15
    label: shortest read to keep (bases)
    inputBinding: {prefix: --length_required}

outputs:
  trimmed:
    type: File
    label: the trimmed reads
    format: edam:format_1930
    outputBinding: {glob: trimmed.fastq.gz}
  report:
    type: File
    label: the report
    outputBinding: {glob: report.html}
  report_json:
    type: File
    label: the report's numbers
    outputBinding: {glob: report.json}

# Columns a step gets from the app's results, for filters and formulas: each is
# read from a JSON output, at a path of keys.
stego:columns:
  reads_before:
    output: report_json
    path: summary.before_filtering.total_reads
    label: reads before trimming
  reads_after:
    output: report_json
    path: summary.after_filtering.total_reads
    label: reads left after trimming

s:license: https://spdx.org/licenses/MIT
