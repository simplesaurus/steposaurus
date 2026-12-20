"""The documentation's own pipeline does what the tutorial says."""

import re
import tempfile
import unittest
from pathlib import Path

from steposaurus.check import check
from steposaurus.pipeline import parse
from steposaurus.run import run_pipeline

DOCS = Path(__file__).parent.parent / "docs"


class Tutorial(unittest.TestCase):
    def test_first_pipeline(self):
        page = (DOCS / "tutorials" / "first-pipeline.md").read_text(encoding="utf-8")
        text = re.findall(r"````markdown\n(.*?)````", page, re.S)[-1]       # "The whole file"
        md = Path(tempfile.mkdtemp()) / "plant-growth.md"
        md.write_text(text, encoding="utf-8")
        p = parse(text, md)
        self.assertEqual(check(p), [])
        r = run_pipeline(p, {"measurements": str(DOCS / "examples" / "files" / "plants.csv")}, {}, md.parent / "results")
        df = r.table.df.set_index("treatment")
        self.assertEqual(sorted(df.index), ["control", "fertiliser", "shade"])
        self.assertEqual(str(r.table.units["mean_growth"]), "centimeter / day")
        self.assertAlmostEqual(df.loc["fertiliser", "mean_growth"], 0.6125)
        self.assertEqual(r.record["left_out"], 1)                         # P09, with no end height
        self.assertTrue((Path(r.folder) / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
