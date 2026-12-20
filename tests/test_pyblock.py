"""Python blocks: steps written in Python in the pipeline file."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from steposaurus.check import check
from steposaurus.envs import needs
from steposaurus.pipeline import parse
from steposaurus.pyblock import read_block
from steposaurus.run import run_pipeline

HERE = Path(__file__).parent

PIPE = """# Sizes

Measures each file.

## You'll need

```inputs
files:
  label: some files
  type: Directory
factor:
  label: a factor
  type: float
  default: 2
```

## Measure

Measures each file's size.

```python
# Measure each file's size.
def each(file, row, folder):
    (folder / "note.txt").write_text("seen")
    if file.name == "bad.txt":
        raise ValueError("this one is broken")
    return {"size": file.stat().st_size * inputs["factor"], "note": folder / "note.txt"}
```

```step
summarise: total = sum(size)
```
"""


class Blocks(unittest.TestCase):
    def test_reading(self):
        s = read_block("# Find the cover.\n# packages: opencv-python-headless, pylette==6.0.0\n"
                       "def each(file, row, folder):\n    return {'a': 1, 'b': 2}\n")
        self.assertEqual((s.shape, s.about, s.adds), ("each", "Find the cover.", ["a", "b"]))
        self.assertEqual(s.packages, ["opencv-python-headless", "pylette==6.0.0"])
        self.assertIn("define one function", read_block("x = 1\n").problems[0])
        self.assertIn("line 1", read_block("def each(:\n").problems[0])
        self.assertIn("isn't a package name", read_block("# packages: https://evil.example/x.whl\n"
                                                         "def table(df):\n    return df\n").problems[0])
        self.assertIsNone(read_block("def each(file, row, folder):\n    return compute()\n").adds)

    def test_check_knows_its_columns(self):
        known = PIPE.replace("  type: Directory\n", "  type: File\n  columns: [file]\n")
        problems = check(parse(known))
        self.assertFalse([x for x in problems if x.severity == "error"], [str(x) for x in problems])
        bad = parse(known.replace("sum(size)", "sum(weight)"))
        self.assertTrue(any("weight" in x.message for x in check(bad)))

    def test_packages_are_needed(self):
        p = parse(PIPE.replace("# Measure each file's size.", "# Measure.\n# packages: tqdm"))
        self.assertEqual(needs(p), ["tqdm"])

    def test_runs_and_a_failure_is_left_out(self):
        tmp = Path(tempfile.mkdtemp())
        folder = tmp / "files"
        folder.mkdir()
        (folder / "a.txt").write_text("12345")
        (folder / "b.txt").write_text("123")
        (folder / "bad.txt").write_text("x")
        (tmp / "sizes.md").write_text(PIPE, encoding="utf-8")
        p = parse(PIPE, tmp / "sizes.md")

        class Leave:
            def __getattr__(self, name):
                return lambda *a, **k: "leave" if name == "item_failed" else None
        r = run_pipeline(p, {"files": str(folder)}, {}, tmp / "out", events=Leave())
        self.assertEqual(float(r.table.df["total"].iloc[0]), (5 + 3) * 2)
        left = pd.read_csv(Path(r.folder) / "left-out.csv")
        self.assertIn("this one is broken", left["reason"].iloc[0])


@unittest.skipUnless(importlib.util.find_spec("cv2") and importlib.util.find_spec("pylette"),
                     "needs opencv-python-headless and pylette")
class CoverPalette(unittest.TestCase):
    def test_poster(self):
        import cv2
        import numpy as np
        tmp = Path(tempfile.mkdtemp())
        (tmp / "photos").mkdir()
        poster = np.zeros((600, 400, 3), np.uint8)
        poster[:300], poster[300:480], poster[480:] = (40, 40, 220), (60, 210, 250), (150, 60, 30)   # BGR
        scene = np.full((1200, 1600, 3), (140, 120, 95), np.uint8)
        m = cv2.getPerspectiveTransform(np.float32([[0, 0], [400, 0], [400, 600], [0, 600]]),
                                        np.float32([[420, 160], [1180, 230], [1120, 1080], [360, 990]]))
        warped = cv2.warpPerspective(poster, m, (1600, 1200))
        mask = cv2.warpPerspective(np.full((600, 400), 255, np.uint8), m, (1600, 1200)) > 0
        scene[mask] = warped[mask]
        cv2.imwrite(str(tmp / "photos" / "poster.jpg"), scene)
        p = parse((HERE / "more" / "cover-palette.md").read_text(encoding="utf-8"))
        p.path = HERE / "more" / "cover-palette.md"
        r = run_pipeline(p, {"photos": str(tmp / "photos")}, {}, tmp / "out", ask=lambda q, s: True)
        row = pd.read_excel(Path(r.folder) / "palettes.xlsx").iloc[0]
        self.assertEqual(row["found"], "yes")
        hexes = row["palette"].split()[:3]
        want = ["#DC2828", "#FAD23C", "#1E3C96"]
        for got, w in zip(hexes, want):
            self.assertLess(sum(abs(int(got[i:i + 2], 16) - int(w[i:i + 2], 16)) for i in (1, 3, 5)), 30, (got, w))
        self.assertTrue((Path(r.folder) / "covers" / "poster.png").exists())


if __name__ == "__main__":
    unittest.main()
