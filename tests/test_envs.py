"""Making an environment, start to finish, with uv replaced by a stand-in:
what happens around the install (the about file, the move into place,
tidying) runs for real."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from steposaurus import __version__, envs

WANTS = ["no-such-package-for-tests==1.0"]      # never installed, so an environment is needed


class FakeUv:
    """Stands in for subprocess.Popen running uv: `venv` makes the Python, `pip install` succeeds."""
    calls = []

    def __init__(self, cmd, **kw):
        FakeUv.calls.append(cmd)
        if cmd[1] == "venv":
            python = envs.python_in(Path(cmd[-1]))
            python.parent.mkdir(parents=True)
            python.write_text("")
        self.stdout = iter(["done\n"])

    def wait(self):
        return 0


class Make(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        p = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(self.home), "UV": "uv"})
        p.start()
        self.addCleanup(p.stop)
        FakeUv.calls = []

    def test_make_then_ready(self):
        self.assertIsNone(envs.ready(WANTS))
        with mock.patch.object(envs.subprocess, "Popen", FakeUv):
            python = envs.make(WANTS)
        env = envs.env_dir(WANTS)
        self.assertEqual(python, envs.python_in(env))
        self.assertTrue(python.exists())
        self.assertFalse(env.with_name(env.name + ".making").exists())      # moved into place
        about = json.loads((env / "about.json").read_text())
        self.assertEqual(about["version"], __version__)
        self.assertIn(WANTS[0], FakeUv.calls[1])                            # the package was asked for
        self.assertEqual(envs.ready(WANTS), python)

    def test_a_marker_without_python_is_not_ready(self):
        env = envs.env_dir(WANTS)
        env.mkdir(parents=True)
        (env / "ready").write_text("")
        self.assertIsNone(envs.ready(WANTS))


if __name__ == "__main__":
    unittest.main()
