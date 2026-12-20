"""What Steposaurus leaves behind stays a fixed size; only results grow."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

import pandas as pd

from steposaurus import __version__, tidy
from steposaurus.pipeline import parse
from steposaurus.run import RunError, run_pipeline

PIPE = """# Pictures

Makes a picture for each file.

## You'll need

```inputs
files:
  label: some files
  type: Directory
```

## Draw

Draws a picture for each file.

```python
# Draw a picture for each file.
def each(file, row, folder):
    from PIL import Image
    if file.name == "bad.txt" and inputs.get("fail", True):
        raise ValueError("broken")
    big = folder / "big.tif"
    big.write_bytes(b"0" * 100_000)            # an in-between file
    Image.new("RGB", (3000, 2000), "red").save(folder / "picture.png")
    return {"file": big, "picture": folder / "picture.png"}
```

## Results

```results
save:
  picture: "kept/{stem}.png"
```
"""


class Work(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        self.home = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": tempfile.mkdtemp()})
        self.home.start()
        self.addCleanup(self.home.stop)
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "files").mkdir()
        (self.tmp / "files" / "a.txt").write_text("a")
        self.md = self.tmp / "p.md"
        self.md.write_text(PIPE, encoding="utf-8")

    def run_it(self):
        return run_pipeline(parse(PIPE, self.md), {"files": str(self.tmp / "files")}, {}, self.tmp / "out")

    def test_finished_run_keeps_only_results(self):
        r = self.run_it()
        folder = Path(r.folder)
        self.assertFalse((folder / "work").exists())
        kept = list((folder / "pictures").rglob("picture.png"))
        self.assertEqual(len(kept), 1)
        from PIL import Image
        self.assertLessEqual(max(Image.open(kept[0]).size), tidy.LONGEST)
        self.assertTrue(Path(r.table.df["picture"].iloc[0]).is_file())      # points at the kept copy
        self.assertIn("pictures", r.table.df["picture"].iloc[0])

    def test_only_one_failed_run_keeps_its_work(self):
        (self.tmp / "files" / "bad.txt").write_text("x")
        firsts = []
        for _ in range(3):
            with self.assertRaises(RunError):
                self.run_it()
            firsts.append(sorted((self.tmp / "out").iterdir())[-1])
            time.sleep(1.05)
        self.assertEqual([(f / "work").exists() for f in firsts], [False, False, True])

    def test_many_runs_grow_by_results_only(self):
        sizes = []
        for _ in range(3):
            self.run_it()
            time.sleep(1.05)
            sizes.append(sum(f.stat().st_size for f in (self.tmp / "out").rglob("*") if f.is_file()))
        per_run = [b - a for a, b in zip([0] + sizes, sizes)]
        self.assertLess(max(per_run) - min(per_run), 2000)          # the same each time
        self.assertFalse(list((self.tmp / "out").rglob("big.tif")))


class Envs(unittest.TestCase):
    def test_old_versions_and_least_used_go(self):
        from unittest import mock
        home = Path(tempfile.mkdtemp())
        with mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(home)}):
            self._tidy(home / "envs")

    def _tidy(self, root):
        made = {}
        for name, version, age in [("old", "0.0.1", 1), ("a", __version__, 50), ("b", __version__, 40),
                                   ("c", __version__, 30), ("d", __version__, 20), ("e", __version__, 10),
                                   ("app-123", "x", 0)]:
            e = root / name
            e.mkdir(parents=True)
            (e / "about.json").write_text(json.dumps({"version": version}))
            (e / "used").write_text(str(time.time() - age))
            made[name] = e
        tidy.tidy_envs()
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["app-123", "b", "c", "d", "e"])


if __name__ == "__main__":
    unittest.main()
