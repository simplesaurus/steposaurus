#!/usr/bin/env cwl-runner
# A test app: counts a text file's lines. Run with the tests' own Python (the
# tests give it as the launcher), so it needs nothing installed.
cwlVersion: v1.2
class: CommandLineTool
label: "count-lines: counts the lines in a text file"
$namespaces:
  stego: https://simplesaurus.github.io/steposaurus/ns#
stego:actions: [count-lines]
stego:install:
  - pip: steposaurus-test-nothing
stego:columns:
  lines:
    output: numbers
    path: summary.lines
arguments:
  - "-c"
  - |
    import json, sys
    text = open(sys.argv[1], encoding="utf-8").read().splitlines()
    keep = [t for t in text if len(t) >= int(sys.argv[2])]
    open("kept.txt", "w").write("\n".join(keep))
    json.dump({"summary": {"lines": len(text)}}, open("numbers.json", "w"))
inputs:
  text:
    type: File
    label: the text
    inputBinding: {position: 1}
  shortest:
    type: int
    default: 1
    label: shortest line to keep
    inputBinding: {position: 2}
outputs:
  kept:
    type: File
    label: the lines kept
    outputBinding: {glob: kept.txt}
  numbers:
    type: File
    label: the counts
    outputBinding: {glob: numbers.json}
