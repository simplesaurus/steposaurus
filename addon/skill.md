# Steposaurus pipelines

Steposaurus runs pipelines written as Markdown files: a heading per step, settings in small `inputs`, `step` and `results` blocks, and copy lines that run the file on anyone's computer. This add-on helps write them in Simplesaurus.

Its commands, on the open document:

- `simplesaurus addon steposaurus new-pipeline --doc <doc> <title words>`: fills an empty document with a new pipeline (title, copy lines with a fresh id, a section of each kind). Make the document first with `simplesaurus new --title "…"`.
- `simplesaurus addon steposaurus check --doc <doc>`: checks it exactly as the copy line would, and lists each problem with its line. Run it after every change, and fix every problem before saying a pipeline is done.
- `simplesaurus addon steposaurus copy-lines --doc <doc>`: adds the copy lines to a pipeline that has none.

Write steps by changing the document's text (`simplesaurus section`, `replace`), following the format at https://simplesaurus.github.io/steposaurus/docs/reference/quick/, then run `check`. Each step has its own `##` heading and a sentence saying what it does. Don't change a pipeline's id once it has been shared: the copy lines find the file by it.
