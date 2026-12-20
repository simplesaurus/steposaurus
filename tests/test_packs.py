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

    def test_github_public_archives(self):
        pk = packs.Pack("https://github.com/lab/pack.git", "v2")
        self.assertEqual(packs._archive_urls(pk, None), [("https://codeload.github.com/lab/pack/zip/v2", {})])
        url, headers = packs._archive_urls(pk, "t")[0]
        self.assertEqual((url, headers["Authorization"]), ("https://api.github.com/repos/lab/pack/zipball/v2", "Bearer t"))

    def test_host_says_what_kind_of_server(self):
        bad = PIPE.replace("  token: pack_token\n", "  token: pack_token\n  host: gitea\n", 1)
        self.assertTrue(any("host is gitlab, github or git" in x.message for x in check(self.pipeline(bad))))
        ok = PIPE.replace("  token: pack_token\n", "  token: pack_token\n  host: git\n", 1)
        self.assertEqual([x.message for x in check(self.pipeline(ok)) if "packs" in x.message], [])
        self.assertEqual(packs.read(self.pipeline(ok).packs)[0].server, "git")
        # GitHub Enterprise: its API is on its own host.
        ghe = packs.Pack("https://github.example.com/lab/pack", "v2", kind="github")
        self.assertEqual(packs._archive_urls(ghe, "t")[0][0], "https://github.example.com/api/v3/repos/lab/pack/zipball/v2")
        # Left out: github.com is GitHub, anything else GitLab, as before.
        self.assertEqual(packs.Pack("https://github.com/a/b", "v1").server, "github")
        self.assertEqual(packs.Pack("https://git.example.com/a/b", "v1").server, "gitlab")
        # host: git asks for no archive: git fetches it.
        self.assertEqual(packs._archive_urls(packs.Pack("https://git.example.com/a/b", "v1", kind="git"), "t"), [])

    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_host_git_sends_the_token_as_a_header_not_an_argument(self):
        import http.server
        import threading
        seen = []

        class Refuse(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.headers.get("Authorization"))
                self.send_response(404)
                self.end_headers()

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(("127.0.0.1", 0), Refuse)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            pk = packs.Pack(f"http://127.0.0.1:{srv.server_port}/lab/pack", "v1", kind="git")
            real_run = subprocess.run
            argv = []

            def run(args, **kw):
                argv.append(args)
                return real_run(args, **kw)
            with mock.patch.object(packs.subprocess, "run", side_effect=run), self.assertRaises(packs.PackError) as e:
                packs._by_git(pk, self.tmp / "dest", "tok-12345")
        finally:
            srv.shutdown()
        self.assertIn("Bearer tok-12345", seen)
        self.assertNotIn("tok-12345", json.dumps(argv))
        self.assertNotIn("tok-12345", str(e.exception))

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
                self.assertIn("pack_token", " ".join(s["problems"]))
                self.assertFalse(s["packs"][0]["here"])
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
