"""Tests for site/runner.py's search: run with `python -m unittest discover tests`."""

import contextlib
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "site"))
import runner  # noqa: E402

PIPELINE = "# A pipeline\n\nRuns things. Copy line: steposaurus {id}\n\n## Step one\n\n## Step two\n"


class SearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name, "home")
        self.home.mkdir()
        self.work = Path(self.tmp.name, "work")
        self.work.mkdir()
        patches = [
            mock.patch.object(Path, "home", return_value=self.home),
            mock.patch.object(Path, "cwd", return_value=self.work),
            # Keep the search off the real machine's other drives.
            mock.patch.object(runner, "search_roots", self.roots),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def roots(self):
        likely = [(self.work, 3)] + [(self.home / n, None) for n in ("Downloads", "Desktop", "Documents")]
        return [("usual", likely), ("home", [(self.home, None)]), ("drives", [])]

    def write(self, rel, pid="abc123xyz0", text=PIPELINE):
        path = self.home / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.format(id=pid), encoding="utf-8")
        return path

    def find(self, pid="abc123xyz0"):
        with contextlib.redirect_stdout(io.StringIO()):
            return runner.find_pipeline(pid)

    def test_finds_deep_in_home(self):
        path = self.write("lab/projects/2026/run3/pipeline.md")
        self.assertEqual(self.find(), path.resolve())

    def test_ignores_other_ids_and_hidden_folders(self):
        self.write("Downloads/other.md", pid="zzzzzzzzzz")
        self.write(".hidden/copy.md")
        self.assertIsNone(self.find())

    def test_newest_copy_wins(self):
        old = self.write("Documents/pipeline.md")
        new = self.write("Downloads/pipeline (1).md")
        past = time.time() - 3600
        os.utime(old, (past, past))
        self.assertEqual(self.find(), new.resolve())

    def test_the_copy_in_this_folder_wins(self):
        # Pasted in Downloads/elisa-example: that copy, though another was changed since.
        here = self.write("Downloads/elisa-example/elisa.md")
        self.write("Documents/Notes/elisa copy.md")
        past = time.time() - 3600
        os.utime(here, (past, past))
        with mock.patch.object(Path, "cwd", return_value=here.parent):
            self.assertEqual(self.find(), here.resolve())

    def test_depth_limited_walk_does_not_hide_deeper_files(self):
        # cwd is home itself: the depth-3 walk of cwd must not mark deeper folders done.
        with mock.patch.object(Path, "cwd", return_value=self.home):
            path = self.write("a/b/c/d/e/pipeline.md")
            self.assertEqual(self.find(), path.resolve())

    def test_reads_title_and_sections_with_crlf_and_bom(self):
        text = "﻿# Title here\r\n\r\n## One\r\n\r\n```\r\n## not a section\r\n```\r\n\r\n## Two\r\n"
        path = self.write("Documents/p.md", text=text)
        p = runner.read_pipeline(path)
        self.assertEqual(p.title, "Title here")
        self.assertEqual(p.sections, ["One", "Two"])
        self.assertEqual(p.code_blocks, 1)

    def test_rejects_bad_ids(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.main(["runner.py", "x;rm -rf"]), 2)


if __name__ == "__main__":
    unittest.main()
