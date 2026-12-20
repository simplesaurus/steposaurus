"""Reading pipeline files, and the check's rules."""

import unittest
from pathlib import Path

from steposaurus.check import check
from steposaurus.pipeline import parse, read

PIPELINES = Path(__file__).parent / "pipelines"

HEAD = """# A pipeline

## You'll need

```inputs
plates:
  label: plate photos
  type: Directory
  names: "plate{plate}.jpg"
volume:
  label: volume plated
  type: float
  unit: mL
  default: 0.1
```

## Count

Counts the colonies.

"""


def problems(steps: str, actions=None):
    return [str(p) for p in check(parse(HEAD + steps), actions)]


def has(found, text):
    return any(text in p for p in found)


class Reading(unittest.TestCase):
    def test_the_five_pipelines_pass(self):
        for f in sorted(PIPELINES.glob("*.md")):
            with self.subTest(f.name):
                self.assertEqual([str(p) for p in check(read(f))], [])

    def test_blocks_sections_and_lines(self):
        p = read(PIPELINES / "wound-healing.md")
        self.assertEqual(p.title, "Wound healing: how fast the gap closes")
        self.assertEqual(set(p.inputs), {"images", "interval", "plate_map"})
        self.assertEqual([s.data.get("action") for s in p.steps if "action" in s.data],
                         ["measure-gap", "fit-line"])
        self.assertTrue(all(b.heading for b in p.steps))
        self.assertEqual(parse("x\n\n```step\naction: a\n```\n").steps[0].line, 3)

    def test_other_fences_and_crlf(self):
        p = parse("# T\r\n\r\n```\r\n```step\r\nnot: read\r\n```\r\n\r\n## S\r\n\r\nWords.\r\n\r\n```step\r\naction: a\r\n```\r\n")
        self.assertEqual(len(p.steps), 1)
        self.assertEqual(p.sections[-1].text, "Words.")

    def test_bad_yaml_is_a_problem_on_its_line(self):
        found = problems("```step\ntext: @watermark\n```\n")
        self.assertTrue(has(found, "isn't valid YAML"), found)


class Rules(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(problems("```step\ncalculate: cfu = plate * $volume\n```\n"), [])

    def test_unknown_input_and_column(self):
        found = problems("```step\ncalculate: cfu = plates_count * $volum\n```\n")
        self.assertTrue(has(found, "no input or earlier result called $volum"), found)
        self.assertTrue(has(found, "no column called plates_count"), found)

    def test_did_you_mean(self):
        found = problems("```step\ncalculate: x = plat * 2\n```\n")
        self.assertTrue(has(found, "did you mean plate?"), found)

    def test_filters_need_a_reason(self):
        self.assertTrue(has(problems("```step\nskip: plate > 3\n```\n"), "needs a reason"))

    def test_one_thing_per_step(self):
        self.assertTrue(has(problems("```step\nskip: plate > 3\ncalculate: x = 1\nreason: r\n```\n"), "does one thing"))

    def test_after_summarise_only_groups_and_results(self):
        found = problems("```step\nsummarise: n = count(plate)\nfor-each: plate\n```\n\n"
                         "```step\nskip: volume_used > 2\nreason: r\n```\n")
        self.assertTrue(has(found, "summarise above leaves only"), found)

    def test_named_results(self):
        found = problems("```step\naction: fit-line\nas: fit\n```\n\n```step\nin: $fit\ncalculate: s = -slope\n```\n")
        self.assertEqual(found, [])
        self.assertTrue(has(problems("```step\nin: $nothing\ncalculate: s = 1\n```\n"), "earlier result"))

    def test_action_settings_against_declared(self):
        actions = {"trim-reads": {"settings": {"adapters": {}, "quality": {}}}}
        found = problems("```step\naction: trim-read\n```\n", actions)
        self.assertTrue(has(found, "did you mean trim-reads?"), found)
        found = problems("```step\naction: trim-reads\nqualty: 20\n```\n", actions)
        self.assertTrue(has(found, "did you mean quality?"), found)

    def test_against_the_real_app_files(self):
        from steposaurus.apps import catalogue, load
        actions = catalogue(load([Path(__file__).parent.parent / "apps"]))
        self.assertIn("trim-reads", actions)
        self.assertEqual([str(p) for p in check(read(PIPELINES / "sequencing-reads.md"), actions)], [])

    def test_step_needs_a_sentence(self):
        found = [str(p) for p in check(parse("# T\n\n## S\n\n```step\nask: ok?\n```\n"))]
        self.assertTrue(has(found, "no sentence"), found)

    def test_inputs(self):
        p = parse("# T\n\n```inputs\nx:\n  type: float\n  unit: bananas\ny:\n  label: y\n  type: enum\n"
                  "  symbols: [a, b]\n  default: c\nz:\n  label: z\n  type: string\n  unit: mL\n"
                  "bad name:\n  label: b\n  type: string\n```\n")
        found = [str(q) for q in check(p)]
        for text in ("needs a label", "bananas", "isn't one of its symbols", "only numbers have units",
                     "letters, digits and _"):
            self.assertTrue(has(found, text), (text, found))

    def test_results(self):
        found = problems("```step\nask: ok?\n```\n\n```results\nsave:\n  a: ../x.xlsx\n  b: notes.md\n"
                         "chart:\n  mark: bar\n  x: plate\n```\n")
        for text in ("inside the results folder", "can't be .md", "needs y"):
            self.assertTrue(has(found, text), (text, found))


if __name__ == "__main__":
    unittest.main()
