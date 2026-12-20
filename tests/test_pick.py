"""Choosing with the computer's own Open dialog (a stand-in zenity here, so
no window opens), and falling back to the page's own when there's none."""

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from steposaurus.web import pick


@unittest.skipIf(sys.platform in ("darwin", "win32"), "the Linux dialog tools")
class Pick(unittest.TestCase):
    def setUp(self):
        self.bin = Path(tempfile.mkdtemp())
        self.log = self.bin / "args"

    def fake(self, name, out, code=0):
        f = self.bin / name
        f.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.log}"\nprintf "{out}"\nexit {code}\n')
        f.chmod(f.stat().st_mode | stat.S_IEXEC)

    def env(self, **more):
        return mock.patch.dict(os.environ, {"PATH": str(self.bin), "DISPLAY": ":0", **more})

    def test_folder(self):
        self.fake("zenity", "/home/x/plates\\n")
        with self.env():
            self.assertEqual(pick.choose("folder", "Choose the photos", str(self.bin)), "/home/x/plates")
        args = self.log.read_text().splitlines()
        self.assertIn("--directory", args)
        self.assertIn(f"--filename={self.bin}/", args)

    def test_file_kinds(self):
        self.fake("zenity", "/home/x/plate.xlsx\\n")
        with self.env():
            self.assertEqual(pick.choose("file", "Choose", None, ["xlsx", "csv"]), "/home/x/plate.xlsx")
        self.assertIn("--file-filter=*.xlsx *.XLSX *.csv *.CSV", self.log.read_text().splitlines())

    def test_cancelled(self):
        self.fake("zenity", "", code=1)
        with self.env():
            self.assertIsNone(pick.choose("folder", "Choose"))

    def test_no_desktop_falls_back(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.bin)}, clear=True), \
             mock.patch.object(pick, "_tk", side_effect=pick.NoDialog("no display")):
            with self.assertRaises(pick.NoDialog):
                pick.choose("folder", "Choose")


if __name__ == "__main__":
    unittest.main()
