"""Secret inputs: kept out of every file a run writes, the page and the log."""

import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import urlsplit

from steposaurus import secrets_store
from steposaurus.check import check
from steposaurus.pipeline import parse
from steposaurus.run import run_pipeline
from steposaurus.web.server import start

TOKEN = "glpat-very-secret-value"

PIPE = """# Call a service

> ```
> (curl -LsSf https://example.invalid/run.sh) | sh -s -- abcde12345
> ```

Uses a token.

## You'll need

```inputs
token:
  label: a token for the service
  type: secret
  key: service.example
  env: TEST_SERVICE_TOKEN
```

## Use it

Says how long the token is, and prints it, which the log must hide.

```python
# Use the token.
def each(file, row, folder):
    print("token is " + inputs["token"])
    return {"length": len(inputs["token"])}
```

## Results

```results
save:
  length: length.csv
report: report.md
```
"""


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(self.tmp / "home"),
                                                "STEPOSAURUS_NO_KEYRING": "1"})
        self.env.start()
        os.environ.pop("TEST_SERVICE_TOKEN", None)
        self.path = self.tmp / "call.md"
        self.path.write_text(PIPE, encoding="utf-8")
        self.p = parse(PIPE, self.path)

    def tearDown(self):
        self.env.stop()
        secrets_store.MEMORY.clear()

    def test_the_check(self):
        self.assertEqual([x for x in check(self.p) if x.severity == "error"], [])
        bad = parse(PIPE.replace("  env: TEST_SERVICE_TOKEN\n", "  default: oops\n"), self.path)
        self.assertTrue(any("can't have a default" in x.message for x in check(bad)))

    def test_no_keychain_means_memory_only(self):
        self.assertFalse(secrets_store.put("k", "v-in-memory"))
        self.assertEqual(secrets_store.get("k"), "v-in-memory")
        self.assertEqual([f for f in self.tmp.rglob("*") if f.is_file() and "v-in-memory" in f.read_text(errors="replace")], [])
        secrets_store.forget("k")
        self.assertIsNone(secrets_store.get("k"))

    def test_typed_then_environment_then_stored(self):
        secrets_store.put("service.example", "stored")
        r = run_pipeline(self.p, {}, {}, self.tmp / "out")
        self.assertEqual(r.table.df["length"].iloc[0], len("stored"))
        with mock.patch.dict(os.environ, {"TEST_SERVICE_TOKEN": "from-env"}):
            r = run_pipeline(self.p, {}, {}, self.tmp / "out")
            self.assertEqual(r.table.df["length"].iloc[0], len("from-env"))
            r = run_pipeline(self.p, {"token": "typed!"}, {}, self.tmp / "out")
            self.assertEqual(r.table.df["length"].iloc[0], len("typed!"))

    def test_missing_says_how_to_give_it(self):
        with self.assertRaisesRegex(Exception, "TEST_SERVICE_TOKEN"):
            run_pipeline(self.p, {}, {}, self.tmp / "out")

    def test_never_written_or_logged(self):
        lines = []
        r = run_pipeline(self.p, {"token": TOKEN}, {}, self.tmp / "out", log=lines.append)
        self.assertEqual(r.table.df["length"].iloc[0], len(TOKEN))
        record = json.loads((Path(r.folder) / "run.json").read_text())
        self.assertEqual(record["inputs"]["token"], "(secret)")
        for f in Path(r.folder).rglob("*"):
            if f.is_file():
                self.assertNotIn(TOKEN, f.read_text(errors="replace"), f)
        self.assertNotIn(TOKEN, "\n".join(lines))


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.env = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(self.tmp / "secrets"),
                                                "STEPOSAURUS_NO_KEYRING": "1"})
        self.env.start()
        os.environ.pop("TEST_SERVICE_TOKEN", None)
        self.pipeline = self.tmp / "call.md"
        self.pipeline.write_text(PIPE, encoding="utf-8")
        self.server, self.app, url = start(self.pipeline, "abcde12345", home=self.tmp / "home")
        u = urlsplit(url)
        self.port, self.token = u.port, u.query.split("=", 1)[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.app.close()
        self.env.stop()
        secrets_store.MEMORY.clear()

    def call(self, method, path, body=None):
        import http.client
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request(method, path, body=json.dumps(body) if body is not None else None,
                  headers={"X-Token": self.token, "Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"null")

    def wait(self, test, what):
        import time
        end = time.time() + 120
        while time.time() < end:
            s = self.call("GET", "/api/state")[1]
            if test(s):
                return s
            time.sleep(0.2)
        self.fail(f"waited for {what}: {json.dumps(s)[:2000]}")

    def test_typed_on_the_page_kept_out_of_everything(self):
        s = self.call("GET", "/api/state")[1]
        field = next(i for i in s["inputs"] if i["name"] == "token")
        self.assertEqual((field["kind"], field["value"], field["saved"]), ("secret", "", False))
        self.call("POST", "/api/allow", {})
        self.wait(lambda s: s["screen"] == "setup", "allowing")
        status, r = self.call("POST", "/api/run", {"values": {"token": TOKEN}, "out": str(self.tmp / "out")})
        self.assertEqual(status, 200, r)
        s = self.wait(lambda s: s["run"] and s["run"]["state"] in ("done", "error"), "the run")
        self.assertEqual(s["run"]["state"], "done", s["run"].get("error"))
        self.assertNotIn(TOKEN, json.dumps(s))
        field = next(i for i in s["inputs"] if i["name"] == "token")
        self.assertTrue(field["saved"])
        self.assertEqual(secrets_store.get("service.example"), TOKEN)
        # Run again without typing it: the page hands the kept one to the run.
        status, r = self.call("POST", "/api/run", {"values": {}, "out": str(self.tmp / "out")})
        self.assertEqual(status, 200, r)
        s = self.wait(lambda s: s["run"]["number"] == 2 and s["run"]["state"] in ("done", "error"), "the second run")
        self.assertEqual(s["run"]["state"], "done", s["run"].get("error"))
        for f in self.tmp.rglob("*"):
            if f.is_file():
                self.assertNotIn(TOKEN, f.read_text(errors="replace"), f)


if __name__ == "__main__":
    unittest.main()
