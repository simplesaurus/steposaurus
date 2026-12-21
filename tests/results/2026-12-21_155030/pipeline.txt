"""steposaurus run --watch: a run from the command line, shown in the page."""
import contextlib
import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

PIPE = """# Count to three

```inputs
upto:
  label: how far to count
  type: int
  default: 3
```

## Check

```step
ask: Count now?
```

## Count

```python
# Count.
def each(file, row, folder):
    return {"counted": int(inputs["upto"])}
```

## Results

```results
save:
  counted: counted.csv
```
"""


class Watch(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="steposaurus-watch-"))
        self.env = mock.patch.dict(os.environ, {"STEPOSAURUS_HOME": str(self.tmp / "home"),
                                                "STEPOSAURUS_NO_KEYRING": "1"})
        self.env.start()
        self.path = self.tmp / "count.md"
        self.path.write_text(PIPE, encoding="utf-8")

    def tearDown(self):
        self.env.stop()

    def watch(self, **kw):
        from steposaurus.web.server import watch
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = watch(self.path, {"upto": "7"}, self.tmp / "out", home=self.tmp / "page", browser=False, **kw)
        return code, out.getvalue()

    def test_yes_runs_it_through(self):
        code, said = self.watch(yes=True, linger=0)
        self.assertEqual(code, 0, said)
        self.assertIn("Count now? yes (--yes)", said)
        self.assertIn("Watch it here: http://127.0.0.1:", said)
        self.assertIn("counted.csv", said)
        csv = next((self.tmp / "out").glob("*/counted.csv")).read_text()
        self.assertIn("7", csv)

    def test_the_question_is_answered_on_the_page(self):
        import http.client
        import re
        from urllib.parse import urlsplit
        result = {}

        def run():
            result["code"], result["said"] = self.watch(linger=0)
        # The page's address is printed first; answer as the page does.
        printed = io.StringIO()
        real = print

        def spy(*a, **k):
            real(*a, **k)
            if k.get("file") is None:
                printed.write(" ".join(map(str, a)) + "\n")
        with mock.patch("builtins.print", side_effect=spy):
            t = threading.Thread(target=run)
            t.start()
            for _ in range(200):
                m = re.search(r"(http://127\.0\.0\.1:\d+/\?t=\S+)", printed.getvalue())
                if m and "Waiting for an answer" in printed.getvalue():
                    break
                time.sleep(0.05)
            u = urlsplit(m.group(1))
            c = http.client.HTTPConnection("127.0.0.1", u.port, timeout=10)
            c.request("POST", "/api/control", body='{"do": "yes", "left": {}}',
                      headers={"X-Token": u.query.split("=", 1)[1], "Host": f"127.0.0.1:{u.port}"})
            self.assertEqual(c.getresponse().status, 200)
            t.join(60)
        self.assertEqual(result["code"], 0, result["said"])


if __name__ == "__main__":
    unittest.main()
