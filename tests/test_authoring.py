"""Help for pipeline writers (authoring.py), which the Simplesaurus add-on uses."""

import json
import re
import unittest
from pathlib import Path

from steposaurus import authoring
from steposaurus.pipeline import parse

ROOT = Path(__file__).resolve().parent.parent


class Authoring(unittest.TestCase):
    def test_copy_lines_are_the_ones_every_pipeline_has(self):
        text = (ROOT / "tests/pipelines/elisa.md").read_text(encoding="utf-8")
        pid = re.search(r"steposaurus ([a-z0-9]{10})\"", text).group(1)
        self.assertIn(authoring.copy_lines(pid), text)
        # The docs' copy-line maker writes the same.
        share = (ROOT / "docs/how-to/share.md").read_text(encoding="utf-8")
        template = json.loads(re.search(r"const TEMPLATE = (\".*?\");", share).group(1))
        self.assertEqual(template.replace("ID", "abc"), authoring.copy_lines("abc"))

    def test_a_new_pipeline_passes_the_check(self):
        text = authoring.new_pipeline("Count the cells")
        self.assertTrue(text.startswith("# Count the cells\n"))
        self.assertTrue(authoring.is_pipeline(text))
        self.assertEqual([p for p in authoring.problems(text) if p["severity"] == "error"], [])
        ids = re.findall(r"steposaurus ([a-z0-9]{10})\b", text)
        self.assertEqual(len(set(ids)), 1)
        self.assertNotEqual(authoring.new_id(), authoring.new_id())

    def test_problems_say_their_line(self):
        text = "# T\n\nWhat it does.\n\n## Work it out\n\nWhy.\n\n```step\ncalculate: x = mean(\n```\n"
        found = authoring.problems(text)
        self.assertTrue(any(p["line"] == 9 and p["severity"] == "error" and "never closed" in p["message"] for p in found), found)

    def test_a_step_from_the_form_names_its_action_and_leaves_blanks_out(self):
        acts = authoring.actions()
        self.assertIn("count-colonies", acts)
        block = authoring.step_block("count-colonies", {"smallest": "0.3 mm", "colonies_are": ""})
        self.assertEqual(block, "```step\naction: count-colonies\nsmallest: 0.3 mm\n```\n")
        text = authoring.new_pipeline("Colonies").replace("## Results", "## Count\n\nCounts them.\n\n" + block + "\n## Results")
        p = parse(text)
        self.assertIn("count-colonies", [b.data.get("action") for b in p.blocks if b.kind == "step"])
        self.assertEqual([x for x in authoring.problems(text) if x["severity"] == "error"], [])


if __name__ == "__main__":
    unittest.main()
