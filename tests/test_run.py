"""Running pipelines: inputs into a table, steps, app steps, the results folder."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from steposaurus.apps import load
from steposaurus.inputs import InputError, resolve, template_regex
from steposaurus.install import Launcher
from steposaurus.pipeline import parse, read
from steposaurus.run import RunError, run_pipeline

HERE = Path(__file__).parent
TEST_APPS = load([HERE / "apps"])


def python_launcher(tool, label=""):
    return Launcher([sys.executable])


COLONIES = """# Colonies

## You'll need

```inputs
plates:
  label: plate photos
  type: Directory
  names: "plate{plate}.jpg"
sheet:
  label: sample sheet
  type: File
  form: sample-sheet
  columns: [plate, strain, dilution, colonies]
volume:
  label: volume plated
  type: float
  unit: mL
  default: 0.1
```

## Leave out crowded plates

Too crowded to count.

```step
skip: colonies > 300
reason: too many colonies to count
```

## CFU per mL

Colony-forming units per mL, then the mean for each strain.

```step
calculate: cfu = colonies * dilution / $volume
```

```step
summarise: mean_cfu = mean(cfu)
for-each: strain
as: by_strain
```

## Results

```results
save:
  by_strain: cfu.csv
chart:
  mark: bar
  x: strain
  y: mean_cfu
```
"""

COUNT = """# Count lines

## You'll need

```inputs
texts:
  label: text files
  type: Directory
  names: "{sample}.txt"
shortest:
  label: shortest line
  type: int
  default: 2
```

## Count

Counts each file's lines, keeping lines at least the shortest long.

```step
action: count-lines
shortest: $shortest
```

## Too short

Files with under three lines are left out.

```step
skip: lines < 3
reason: fewer than three lines
```

## Results

```results
save:
  kept: kept/
  lines: counts.csv
```
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def pipeline(self, text, name="p.md"):
        f = self.tmp / name
        f.write_text(text, encoding="utf-8")
        return read(f)


class Inputs(Base):
    def make_plates(self):
        plates = self.tmp / "plates"
        plates.mkdir()
        for n in ("01", "02", "03", "04"):
            (plates / f"plate{n}.jpg").write_bytes(b"")
        (plates / "notes.txt").write_text("not a plate")
        pd.DataFrame({"plate": [1, 2, 3, 4], "strain": ["A", "A", "B", "B"],
                      "dilution": [1e4, 1e4, 1e5, 1e5], "colonies": [120, 140, 80, 412]}
                     ).to_csv(self.tmp / "sheet.csv", index=False)
        return {"plates": str(plates), "sheet": str(self.tmp / "sheet.csv")}

    def test_template(self):
        m = template_regex("{well}_t{time_point}.tif").match("B03_t12.TIF")
        self.assertEqual(m.groupdict(), {"well": "B03", "time_point": "12"})

    def test_folder_joined_with_sheet(self):
        p = self.pipeline(COLONIES)
        ins = resolve(p, self.make_plates())
        self.assertEqual(list(ins.main.df["plate"]), [1, 2, 3, 4])   # plate01 matches plate 1
        self.assertEqual(list(ins.main.df["strain"]), ["A", "A", "B", "B"])
        self.assertEqual(str(ins.values["volume"].units), "milliliter")
        self.assertTrue(any("notes.txt" in n for n in ins.notes), ins.notes)

    def test_bad_values(self):
        p = self.pipeline(COLONIES)
        given = self.make_plates()
        with self.assertRaisesRegex(InputError, "isn't in mL"):
            resolve(p, {**given, "volume": "5 mm"})
        with self.assertRaisesRegex(InputError, "isn't a folder"):
            resolve(p, {**given, "plates": str(self.tmp / "nowhere")})
        self.assertAlmostEqual(resolve(p, {**given, "volume": "100 µL"}).values["volume"].to("mL").magnitude, 0.1)

    def test_whole_colonies_run(self):
        p = self.pipeline(COLONIES)
        r = run_pipeline(p, self.make_plates(), {}, self.tmp / "results")
        by = r.named["by_strain"].df.set_index("strain")["mean_cfu"]
        self.assertAlmostEqual(by["A"], 1.3e7)       # (120 + 140) / 2 * 1e4 / 0.1
        self.assertAlmostEqual(by["B"], 8e7)         # plate 4 (412) left out
        folder = r.folder
        self.assertTrue((folder / "pipeline.txt").exists())
        self.assertFalse(list(folder.glob("*.md")))
        saved = pd.read_csv(folder / "cfu.csv")
        self.assertIn("mean_cfu (1/mL)", saved.columns)
        left = pd.read_csv(folder / "left-out.csv")
        self.assertEqual(list(left["plate"]), [4])
        self.assertEqual(left["reason"][0], "too many colonies to count")
        record = json.loads((folder / "run.json").read_text())
        self.assertEqual(record["inputs"]["volume"], "0.1 mL")
        self.assertEqual([s["kind"] for s in record["steps"]], ["skip", "calculate", "summarise"])
        chart = json.loads((folder / "chart-1.vl.json").read_text())
        self.assertEqual(chart["encoding"]["y"]["field"], "mean_cfu")
        self.assertEqual(len(chart["data"]["values"]), 2)

    def test_check_errors_stop_it_before_starting(self):
        p = self.pipeline(COLONIES.replace("reason: too many colonies to count\n", ""))
        with self.assertRaisesRegex(RunError, "needs a reason"):
            run_pipeline(p, self.make_plates(), {}, self.tmp / "results")
        self.assertFalse((self.tmp / "results").exists())

    def test_ask_no_stops(self):
        p = self.pipeline(COLONIES.replace("## Results", "## Look\n\nLook first.\n\n```step\nask: Go on?\n```\n\n## Results"))
        with self.assertRaisesRegex(RunError, "answer to “Go on\\?” was no"):
            run_pipeline(p, self.make_plates(), {}, self.tmp / "results", ask=lambda q, s: False)
        record = json.loads(next((self.tmp / "results").glob("*/run.json")).read_text())
        self.assertIn("stopped", record)


class AppSteps(Base):
    def make_texts(self):
        texts = self.tmp / "texts"
        texts.mkdir()
        (texts / "alpha.txt").write_text("a\nbb\nccc\ndddd\n")
        (texts / "beta.txt").write_text("xx\ny\n")
        return {"texts": str(texts)}

    def test_app_step_runs_per_item(self):
        p = self.pipeline(COUNT)
        r = run_pipeline(p, self.make_texts(), TEST_APPS, self.tmp / "results", launcher=python_launcher)
        self.assertEqual(list(r.table.df["sample"]), ["alpha"])
        self.assertEqual(list(r.table.df["lines"]), [4])
        kept = r.folder / "kept" / "alpha.txt"
        self.assertEqual(kept.read_text().splitlines(), ["bb", "ccc", "dddd"])  # shortest: $shortest = 2
        record = json.loads((r.folder / "run.json").read_text())
        step = record["steps"][0]
        self.assertEqual(step["action"], "count-lines")
        self.assertEqual(len(step["commands"]), 2)
        self.assertEqual(step["commands"][0][-1], "2")
        self.assertEqual(pd.read_csv(r.folder / "left-out.csv")["sample"][0], "beta")

    def test_app_failure_says_which_item(self):
        texts = self.make_texts()
        (Path(texts["texts"]) / "gamma.txt").write_bytes(b"\xff\xfe not utf-8 \xff")
        with self.assertRaisesRegex(RunError, "count-lines failed on gamma"):
            run_pipeline(self.pipeline(COUNT), texts, TEST_APPS, self.tmp / "results", launcher=python_launcher)

    def test_unknown_action_setting_is_refused(self):
        p = self.pipeline(COUNT.replace("shortest: $shortest", "shortst: 3"))
        with self.assertRaisesRegex(RunError, "did you mean shortest"):
            run_pipeline(p, self.make_texts(), TEST_APPS, self.tmp / "results", launcher=python_launcher)


class PackActions(Base):
    def test_a_packs_python_action(self):
        from steposaurus.actions import load_pack
        self.assertIn("scale-by", load_pack(HERE / "apps"))
        p = self.pipeline(COLONIES.replace("## Results", "## Scale\n\nTwice the count.\n\n```step\naction: scale-by\n"
                                                         "column: mean_cfu\nfactor: 3\n```\n\n## Results"))
        r = run_pipeline(p, Inputs.make_plates(self), {}, self.tmp / "results")
        self.assertIn("scale-by", [s.get("action") for s in r.record["steps"]])
        self.assertFalse(r.record["steps"][-1]["built_in"])
        self.assertEqual(sorted(r.table.df["scaled"]), [3 * 1.3e7, 3 * 8e7])


if __name__ == "__main__":
    unittest.main()
