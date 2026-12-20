"""Steps that change how many rows there are, pipelines with no items, and
blank optional inputs given to a step."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from steposaurus.check import check
from steposaurus.actions import ActionSpec, Setting
from steposaurus.builtin import run_builtin, settings_for
from steposaurus.table import Table
from steposaurus.run_errors import BLANK, RunError
from steposaurus.pipeline import parse
from steposaurus.run import run_pipeline

EXPAND = """# One row per letter

Splits each file's text into letters.

## You'll need

```inputs
files:
  label: some text files
  type: Directory
  names: "{name}.txt"
```

## Read each file

Reads the text.

```python
# Read the file's text.
def each(file, row, folder):
    return {"text": file.read_text().strip()}
```

## A row per letter

Makes a row for each letter of each file.

```python
# One row for each letter.
import pandas as pd


def table(df):
    return pd.DataFrame([{"name": n, "letter": ch} for n, t in zip(df["name"], df["text"]) for ch in t])
```
"""

SHRINK_IN_GROUPS = EXPAND.replace("## A row per letter", "## Keep one").replace(
    "Makes a row for each letter of each file.", "Keeps the first row of each group.").replace(
    "# One row for each letter.", "# Keep the first row.").replace(
    'return pd.DataFrame([{"name": n, "letter": ch} for n, t in zip(df["name"], df["text"]) for ch in t])',
    "return df.head(1)")

NO_ITEMS = """# Greet

Says hello once.

## You'll need

```inputs
who:
  label: who to greet
  type: string
  default: world
```

## Greet

Says hello.

```python
# Say hello.
def each(file, row, folder):
    return {"greeting": "hello " + inputs["who"]}
```

## Results

```results
save:
  greeting: greeting.csv
```
"""

def pipeline(tmp: Path, text: str):
    (tmp / "p.md").write_text(text, encoding="utf-8")
    return parse(text, tmp / "p.md")


def files(tmp: Path, texts: dict) -> Path:
    folder = tmp / "files"
    folder.mkdir()
    for name, text in texts.items():
        (folder / f"{name}.txt").write_text(text)
    return folder


class Rows(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_a_table_step_can_add_rows(self):
        folder = files(self.tmp, {"ab": "ab", "xyz": "xyz"})
        r = run_pipeline(pipeline(self.tmp, EXPAND), {"files": str(folder)}, {}, self.tmp / "out")
        self.assertEqual(sorted(r.table.df["letter"]), ["a", "b", "x", "y", "z"])
        self.assertEqual(r.record["steps"][-1]["rows_out"], 5)

    def test_a_table_step_with_groups_must_keep_its_rows(self):
        spec = ActionSpec("first", "first row", lambda t, s, ctx: Table(t.df.head(1)), shape="table")
        t = Table(pd.DataFrame({"name": ["a", "a", "b"], "v": [1, 2, 3]}))
        with self.assertRaisesRegex(RunError, "must keep them"):
            run_builtin(spec, {"for-each": "name"}, t, {}, self.tmp, print, lambda *a: "row", None, "Keep one")
        out, _ = run_builtin(spec, {}, t, {}, self.tmp, print, lambda *a: "row", None, "Keep one")
        self.assertEqual(len(out.df), 1)

    def test_a_pipeline_with_no_items_runs_its_steps_once(self):
        r = run_pipeline(pipeline(self.tmp, NO_ITEMS), {"who": "Ollie"}, {}, self.tmp / "out")
        self.assertEqual(list(r.table.df["greeting"]), ["hello Ollie"])
        self.assertTrue((Path(r.folder) / "greeting.csv").is_file())

    def test_a_blank_optional_input_gives_the_setting_its_default(self):
        spec = ActionSpec("x", "x", lambda *a: None, settings={
            "word": Setting("text", "a word", "default word"),
            "other": Setting("text", "another"),
            "needed": Setting("text", "a needed one", required=True)})
        t = Table(pd.DataFrame(index=[0]))
        s = settings_for(spec, {"word": "$w", "other": "$w", "needed": "given"}, t, {"w": BLANK})
        self.assertEqual((s["word"], s["other"]), ("default word", None))
        with self.assertRaisesRegex(RunError, "left blank"):
            settings_for(spec, {"needed": "$w"}, t, {"w": BLANK})

    def test_a_formula_using_a_blank_input_says_so(self):
        text = ("# Shout\n\nShouts a word.\n\n## You'll need\n\n```inputs\nwho:\n  label: who\n"
                "  type: string?\n```\n\n## Shout\n\nShouts it.\n\n```step\ncalculate: loud = $who\n```\n")
        with self.assertRaisesRegex(RunError, "left blank"):
            run_pipeline(pipeline(self.tmp, text), {}, {}, self.tmp / "out")

    def test_a_fixed_name_picks_one_file_quietly(self):
        folder = files(self.tmp, {"ait": "x", "other": "y"})
        (folder / "ait.py").write_text("print()")
        text = NO_ITEMS.replace("```inputs\n", "```inputs\nrepo:\n  label: the folder\n  type: Directory\n  names: ait.py\n")
        p = pipeline(self.tmp, text)
        self.assertEqual([x.message for x in check(p) if x.severity == "error"], [])
        r = run_pipeline(p, {"repo": str(folder), "who": "you"}, {}, self.tmp / "out")
        self.assertEqual(list(r.table.df["file_name"]), ["ait.py"])
        self.assertFalse([n for n in r.notes if "left out" in n])


if __name__ == "__main__":
    unittest.main()
