"""A run's report: written automatically, or from a ```report block."""

import tempfile
import unittest
from pathlib import Path

from steposaurus.check import check
from steposaurus.envs import has_all
from steposaurus.pipeline import parse
from steposaurus.run import run_pipeline

HERE = Path(__file__).parent

TEMPLATE = """
```report
# ELISA on {{ date }}

Run by {{ operator }} ({{ status }}).

The curve fitted with r² = {{ $curve.r_squared }}; {{ count(sample) }} samples were measured,
with a mean of {{ mean(concentration) }}.

{{ table }}

{{ picture standard-curve.png }}

## Everything else

{{ summary }}
```
"""


@unittest.skipUnless(has_all(["curves"]), "needs --extra curves")
class Reports(unittest.TestCase):
    def setUp(self):
        from tests.test_actions import Elisa
        self.tmp = Path(tempfile.mkdtemp())
        e = Elisa("test_concentrations")
        e.tmp, e.rng = self.tmp, None
        self.values = e.make_plate()
        self.text = (HERE / "pipelines" / "elisa.md").read_text(encoding="utf-8")

    def run_with(self, text):
        md = self.tmp / "elisa.md"
        md.write_text(text, encoding="utf-8")
        p = parse(text, md)
        self.assertEqual([x for x in check(p) if x.severity == "error"], [])
        r = run_pipeline(p, self.values, {}, self.tmp / "out", ask=lambda q, s: True, operator="Sam")
        return r, (Path(r.folder) / "report.md").read_text(encoding="utf-8")

    def test_automatic(self):
        r, text = self.run_with(self.text.replace("  curve: standard-curve.png\n", "  curve: standard-curve.png\nreport: report.md\n"))
        self.assertTrue(text.startswith("# ELISA: protein concentration from a plate reader: report"))
        for part in ("| Status | Complete |", "| Operator | Sam |", "## Inputs", "## Steps", "| Make the standard curve |",
                     "### concentrations.xlsx", "| sample | concentration", "![standard-curve.png](standard-curve.png)"):
            self.assertIn(part, text)
        self.assertNotIn("qfgar34do3", text)
        self.assertIn("report.md", r.record["saved"])

    def test_template(self):
        r, text = self.run_with(self.text + TEMPLATE)
        self.assertIn("Run by Sam (Complete).", text)
        self.assertRegex(text, r"r² = (1|0\.99\d*);")
        self.assertIn("3 samples were measured", text)
        self.assertRegex(text, r"mean of [\d.]+\.")
        self.assertIn("![standard-curve.png](standard-curve.png)", text)
        self.assertIn("| Step | Rows in | Rows out | Time |", text)        # from {{ summary }}
        self.assertNotIn("{{", text)

    def test_mistakes_are_found_before_running(self):
        p = parse(self.text + "\n```report\n{{ mean(concentration }}\n```\n", Path("x.md"))
        self.assertTrue(any("report:" in x.message for x in check(p)))
        p = parse(self.text.replace("  curve: standard-curve.png\n", "  curve: standard-curve.png\nreport: report.txt\n"), Path("x.md"))
        self.assertTrue(any("ending .md" in x.message for x in check(p)))


if __name__ == "__main__":
    unittest.main()


class WideTables(unittest.TestCase):
    """A table too wide to read as text is written a row at a time."""

    def test_narrow_tables_stay_tables(self):
        from steposaurus.report import _md_table
        self.assertEqual(_md_table(["a", "b"], [[1, 2]]), "| a | b |\n|---|---|\n| 1 | 2 |")

    def test_wide_tables_become_a_block_per_row(self):
        from steposaurus.report import WIDE, _md_table
        head = ["pipeline_id", "pipeline_url", "status", "failed_tests", "flag"]
        rows = [[105921, "https://example.com/group/project/-/pipelines/105921", "failed", "", "the CI job didn't succeed"],
                ["", "https://example.com/x", "passed", "JT001", ""]]
        text = _md_table(head, rows)
        self.assertNotIn("|", text)
        self.assertTrue(all(len(line) <= WIDE for line in text.splitlines() if not line.startswith("- pipeline_url")))
        self.assertEqual(text.split("\n\n")[0], "**pipeline_id 105921**\n- pipeline_url: https://example.com/group/project/-/pipelines/105921\n"
                         "- status: failed\n- flag: the CI job didn't succeed")
        self.assertTrue(text.split("\n\n")[1].startswith("**Row 2**\n"))
