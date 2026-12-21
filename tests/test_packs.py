"""Packs a pipeline names: checked, fetched (as an archive, or by git), kept,
loaded, and recorded in run.json."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from steposaurus import packs
from steposaurus.apps import catalogue, load
from steposaurus.check import check
from steposaurus.pipeline import parse
from steposaurus.run import run_pipeline

ACTION = '''from steposaurus.actions import Setting, action


@action("say-hello-from-pack", "Says hello", shape="result",
        settings={"who": Setting("text", "who", "world")}, columns={"greeting": None})
def hello(t, s, ctx):
    return {"greeting": "hello " + s["who"]}
'''

PIPE = """# Hello from a pack

Uses an action from a pack.

```packs
- git: https://git.example.com/lab/hello-pack
  ref: v1
  token: pack_token
```

## You'll need

```inputs
pack_token:
  label: a token that can read the pack
  type: secret
  key: git.example.com
```

## Greet

Says hello.

```step
action: say-hello-from-pack
who: pack
as: hello
```

## Results

```results
save:
  hello: hello.csv
```
"""


def archive(top: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(f"{top}/README.md", "a pack")
        z.writestr(f"{top}/apps/hello_pack.py", ACTION)
    return buf.getvalue()


class Packs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(self.tmp / "home"),
                                                "STEPOSAURUS_NO_KEYRING": "1"})
        self.env.start()
        self.calls = []

    def tearDown(self):
        self.env.stop()
        # Each test fetches its own copy of the pack: forget the actions the last one loaded.
        from steposaurus import actions
        for name in [n for n, a in actions.REGISTRY.items() if a.module.startswith("steposaurus_pack_")]:
            del actions.REGISTRY[name]
        actions.LOADED.clear()

    def server(self, token="right"):
        """A stand-in for GitLab's archive API: it wants the token."""
        def get(url, headers):
            self.calls.append((url, headers))
            if headers.get("PRIVATE-TOKEN") != token:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return archive("hello-pack-v1-0123456789abcdef0123456789abcdef01234567")
        return mock.patch.object(packs, "_get", side_effect=get)

    def pipeline(self, text=PIPE):
        path = self.tmp / "hello.md"
        path.write_text(text, encoding="utf-8")
        return parse(text, path)

    def test_the_check(self):
        p = self.pipeline()
        self.assertEqual([x.message for x in check(p) if "packs" in x.message], [])
        for bad, says in [("  ref: v1\n", "needs ref"), ("https://git.example.com", "https address"),
                          ("  token: pack_token\n", "token: pack_token")]:
            text = {"  ref: v1\n": PIPE.replace("  ref: v1\n", ""),
                    "https://git.example.com": PIPE.replace("https://git.example.com", "http://git.example.com"),
                    "  token: pack_token\n": PIPE.replace("  type: secret\n", "  type: string\n")}[bad]
            self.assertTrue(any(says in x.message for x in check(self.pipeline(text))), says)

    def test_a_private_pack_needs_its_token(self):
        p = self.pipeline()
        with self.server():
            folders, why = packs.ensure(p, packs.tokens(p))
        self.assertEqual(folders, [])
        self.assertIn("give the pipeline's pack_token input", why[0])

    def test_fetched_with_the_token_kept_and_run(self):
        p = self.pipeline()
        with self.server():
            folders, why = packs.ensure(p, packs.tokens(p, {"pack_token": "right"}))
        self.assertEqual(why, [])
        url, headers = self.calls[0]
        self.assertEqual(url, "https://git.example.com/api/v4/projects/lab%2Fhello-pack/repository/archive.zip?sha=v1")
        self.assertEqual(headers["PRIVATE-TOKEN"], "right")
        # Kept: the second time needs no server at all.
        with mock.patch.object(packs, "_get", side_effect=AssertionError("fetched twice")):
            folders, why = packs.ensure(p)
        self.assertEqual(why, [])
        actions = catalogue(load(folders))
        self.assertIn("say-hello-from-pack", actions)
        self.assertEqual([x for x in check(p, actions) if x.severity == "error"], [])
        r = run_pipeline(p, {"pack_token": "right"}, load(folders), self.tmp / "out")
        self.assertEqual(r.named["hello"].df["greeting"].iloc[0], "hello pack")
        # A secret given to a step setting isn't in the step's recorded settings.
        p2 = self.pipeline(PIPE.replace("who: pack", "who: $pack_token"))
        r2 = run_pipeline(p2, {"pack_token": "right-token"}, load(folders), self.tmp / "out2")
        self.assertEqual(r2.named["hello"].df["greeting"].iloc[0], "hello right-token")
        self.assertNotIn("right-token", (Path(r2.folder) / "run.json").read_text())
        record = json.loads((Path(r.folder) / "run.json").read_text())
        self.assertEqual(record["packs"][0]["commit"], "0123456789abcdef0123456789abcdef01234567")
        self.assertNotIn("right", json.dumps(record))

    def test_a_pack_already_here_is_not_loaded_before_allowing(self):
        from steposaurus import actions
        from steposaurus.web.server import App
        p = self.pipeline()
        with self.server():
            packs.ensure(p, packs.tokens(p, {"pack_token": "right"}))
        for name in [n for n, a in actions.REGISTRY.items() if a.module.startswith("steposaurus_pack_")]:
            del actions.REGISTRY[name]
        actions.LOADED.clear()
        App(p.path, "x", self.tmp / "page", [])
        self.assertNotIn("say-hello-from-pack", actions.REGISTRY)

    def test_checking_a_file_fetches_nothing(self):
        import contextlib
        from steposaurus.cli import main
        p, out = self.pipeline(), io.StringIO()
        with self.server(), contextlib.redirect_stdout(out):
            self.assertEqual(main(["check", str(p.path)]), 0)
        self.assertEqual(self.calls, [])
        self.assertIn("Not checked: its packs", out.getvalue())

    def test_addresses_that_leave_the_packs_folder(self):
        for git, ref in [("https://evil.example/../../../Documents", "thesis"), ("https://evil.example/../github.com/lab/pack", "v1"),
                         ("https://evil.example/a/..git", "v1"), ("https://evil.example/a/%2e%2e", "v1"), ("https://evil.example/a\\b", "v1"),
                         ("https://github.com@evil.example/a/b", "v1"), ("https://evil.example/a/b", "."), ("https://evil.example/a/b", "-x")]:
            self.assertTrue(packs.problems([{"git": git, "ref": ref}]), (git, ref))
        for git, ref in [("https://github.com/lab/pack.git", "v1.2"), ("https://git.example.com:8443/group/sub/pack", "release/2"), ("https://github.com/lab/.github", "3f2c1a9")]:
            self.assertEqual(packs.problems([{"git": git, "ref": ref}]), [])
        with self.assertRaises(packs.PackError):
            packs.Pack("https://evil.example/../../x", "v1").folder

    def test_a_folder_kept_for_another_pack_is_not_used(self):
        a, b = packs.Pack("https://git.example.com/lab/p", "a/b"), packs.Pack("https://git.example.com/lab/p", "a_b")
        with self.server():
            packs.fetch(a, "right")
            self.assertTrue(a.kept)
            self.assertFalse(b.kept)

    def test_a_file_changed_after_allowing_does_not_run(self):
        from steposaurus.web import worker
        path = self.tmp / "x.md"
        path.write_text(PIPE, encoding="utf-8")
        with mock.patch.object(worker, "emit") as emit, mock.patch("steposaurus.run.run_pipeline") as ran:
            worker.run({"path": str(path), "sha": "0" * 64, "given": {}, "out": str(self.tmp)}, worker.PageEvents())
        ran.assert_not_called()
        self.assertIn("has changed", emit.call_args.kwargs["text"])

    def test_github_public_archives(self):
        pk = packs.Pack("https://github.com/lab/pack.git", "v2")
        self.assertEqual(packs._archive_urls(pk, None), [("https://codeload.github.com/lab/pack/zip/v2", {})])
        url, headers = packs._archive_urls(pk, "t")[0]
        self.assertEqual((url, headers["Authorization"]), ("https://api.github.com/repos/lab/pack/zipball/v2", "Bearer t"))

    def test_an_archive_cannot_write_outside_its_folder(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("top/../../evil.py", "x")
        with self.assertRaises(packs.PackError):
            packs._unpack(buf.getvalue(), self.tmp / "dest")
        self.assertFalse((self.tmp / "evil.py").exists())

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_git_when_there_is_no_archive(self):
        repo = self.tmp / "repo"
        (repo / "apps").mkdir(parents=True)
        (repo / "apps" / "hello_pack.py").write_text(ACTION)
        git = lambda *a: subprocess.run(["git", *a], cwd=repo, check=True, capture_output=True)  # noqa: E731
        git("init", "-q")
        git("add", "-A")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "pack")
        git("tag", "v1")
        pk = packs.Pack(str(repo), "v1")
        dest = self.tmp / "fetched"
        commit = packs._by_git(pk, dest)
        self.assertEqual(len(commit), 40)
        self.assertTrue((dest / "apps" / "hello_pack.py").is_file())
        self.assertFalse((dest / ".git").exists())

    def test_the_page_asks_for_the_token_then_gets_the_pack(self):
        import http.client
        import threading
        from urllib.parse import urlsplit

        from steposaurus.web.server import start
        path = self.tmp / "hello.md"
        path.write_text(PIPE, encoding="utf-8")
        with self.server():
            server, app, url = start(path, "hellopack1", home=self.tmp / "page")
            threading.Thread(target=server.serve_forever, daemon=True).start()
            u = urlsplit(url)

            def call(method, where, body=None):
                c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=30)
                c.request(method, where, body=json.dumps(body) if body is not None else None,
                          headers={"X-Token": u.query.split("=", 1)[1], "Host": f"127.0.0.1:{u.port}"})
                return json.loads(c.getresponse().read() or b"null")
            try:
                s = call("GET", "/api/state")
                # Before it's allowed: nothing fetched, and the page says what will be.
                self.assertEqual((self.calls, s["screen"], s["problems"]), ([], "first", []))
                self.assertFalse(s["packs"][0]["here"])
                self.assertEqual(s["packs"][0]["sends"], "pack_token (saved as git.example.com) to git.example.com")
                self.assertEqual(s["pipeline"]["steps"][0]["from"], "Pack")
                call("POST", "/api/packs", {"values": {"pack_token": "right"}})
                self.assertEqual(self.calls, [])
                with mock.patch("steposaurus.envs.make"):
                    app.install()
                s = call("GET", "/api/state")
                self.assertEqual(s["screen"], "setup")
                self.assertIn("pack_token", " ".join(s["problems"]))
                call("POST", "/api/packs", {"values": {"pack_token": "right"}})
                s = call("GET", "/api/state")
                self.assertEqual(s["problems"], [])
                self.assertTrue(s["packs"][0]["here"])
                self.assertEqual(s["pipeline"]["steps"][0]["from"], "Pack")
                self.assertNotIn("right", json.dumps(s))
            finally:
                server.shutdown()
                app.close()


if __name__ == "__main__":
    unittest.main()
