"""What an editor uses: `check --json` and `run --events` (the Simplesaurus add-on)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_watch import PIPE


def steposaurus(*args, stdin=""):
    env = {**os.environ, "STEPOSAURUS_NO_KEYRING": "1"}
    return subprocess.run([sys.executable, "-m", "steposaurus.cli", *args], input=stdin, capture_output=True,
                          text=True, env=env, timeout=120)


class Editor(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="steposaurus-editor-"))
        self.path = self.tmp / "count.md"
        self.path.write_text(PIPE.replace("    return", "    print('noise')\n    return"), encoding="utf-8")

    def test_check_json_describes_the_pipeline(self):
        r = steposaurus("check", "--json", str(self.path))
        d = json.loads(r.stdout)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(d["title"], "Count to three")
        self.assertEqual([p for p in d["problems"] if p["severity"] == "error"], [])
        self.assertEqual(d["inputs"][0]["name"], "upto")
        self.assertEqual([s["kind"] for s in d["steps"]], ["ask", "python"])
        self.assertTrue(any(a["name"] == "rename" or a["settings"] is not None for a in d["actions"]))
        broken = self.tmp / "broken.md"
        broken.write_text(PIPE.replace("ask: Count now?", "action: no-such-action"), encoding="utf-8")
        r = steposaurus("check", "--json", str(broken))
        self.assertEqual(r.returncode, 1)
        self.assertTrue(any(p["line"] > 0 and "no-such-action" in p["message"] for p in json.loads(r.stdout)["problems"]))

    def test_run_events_reads_inputs_and_answers_and_says_what_happens(self):
        r = steposaurus("run", str(self.path), "--events", "--out", str(self.tmp / "out"),
                        stdin='{"inputs": {"upto": "5"}}\n{"answer": true}\n')
        events = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(events[1], {"t": "ask", "question": "Count now?", "show": None})
        self.assertEqual(events[-1]["t"], "done")
        self.assertEqual(events[-1]["tables"][0]["rows"], [["5"]])
        self.assertIn("noise", r.stderr)   # the pipeline's own prints stay out of the events

    def test_run_events_stops_when_the_answer_is_no(self):
        r = steposaurus("run", str(self.path), "--events", "--out", str(self.tmp / "out"), stdin="{}\n{\"answer\": false}\n")
        events = [json.loads(line) for line in r.stdout.splitlines()]
        self.assertEqual(events[-1]["t"], "stopped")
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
