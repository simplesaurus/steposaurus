"""The browser page's server: a whole run through its API, and its locks."""

import http.client
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from steposaurus.envs import has_all
from steposaurus.web.server import start

HERE = Path(__file__).parent
os.environ.setdefault("STEPOSAURUS_WORKER_DEBUG", "20")


@unittest.skipUnless(has_all(["curves"]), "needs --extra curves")
class Server(unittest.TestCase):
    def setUp(self):
        from tests.test_actions import Elisa
        self.tmp = Path(tempfile.mkdtemp())
        e = Elisa("test_concentrations")
        e.tmp, e.rng = self.tmp, None
        self.values = e.make_plate()
        self.pipeline = self.tmp / "elisa.md"
        self.pipeline.write_text((HERE / "pipelines" / "elisa.md").read_text(encoding="utf-8"), encoding="utf-8")
        self.server, self.app, url = start(self.pipeline, "testelisa1", home=self.tmp / "home")
        u = urlsplit(url)
        self.host, self.port, self.token = u.hostname, u.port, u.query.split("=", 1)[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.app.close()

    def call(self, method, path, body=None, token=None, host=None):
        c = http.client.HTTPConnection(self.host, self.port, timeout=30)
        headers = {"X-Token": self.token if token is None else token, "Host": host or f"127.0.0.1:{self.port}"}
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = c.getresponse()
        data = r.read()
        return r.status, (json.loads(data) if r.getheader("Content-Type", "").startswith("application/json") else data)

    def state(self):
        return self.call("GET", "/api/state")[1]

    def wait(self, test, what, seconds=120):
        end = time.time() + seconds
        while time.time() < end:
            s = self.state()
            if test(s):
                return s
            time.sleep(0.2)
        worker = self.app.worker
        self.fail(f"waited for {what}; run: {json.dumps(s.get('run'))[:1500]}\nlog: {s.get('log')}\n"
                  f"worker: {worker and worker.poll()}, stderr: {self.app.stderr[-30:]}")

    def test_locks(self):
        self.assertEqual(self.call("GET", "/api/state", token="wrong")[0], 403)
        self.assertEqual(self.call("GET", "/api/state", host="evil.example:80")[0], 403)
        self.assertEqual(self.call("GET", "/", token="")[0], 403)
        status, page = self.call("GET", "/")
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/picture?p=" + str(HERE / "test_web.py"))[0], 404)

    def test_reload(self):
        c = http.client.HTTPConnection(self.host, self.port, timeout=30)
        c.request("GET", f"/?t={self.token}", headers={"Host": f"127.0.0.1:{self.port}"})
        r = c.getresponse()
        r.read()
        cookie = r.getheader("Set-Cookie").split(";")[0]
        self.assertIn("HttpOnly", r.getheader("Set-Cookie"))
        c.request("GET", "/", headers={"Host": f"127.0.0.1:{self.port}", "Cookie": cookie})   # the reload
        self.assertEqual(c.getresponse().status, 200)
        c.close()
        c = http.client.HTTPConnection(self.host, self.port, timeout=30)
        c.request("POST", "/api/allow", body="{}", headers={"Host": f"127.0.0.1:{self.port}", "Cookie": cookie})
        self.assertEqual(c.getresponse().status, 403)       # changes still need the page's own key

    def test_a_run_that_cannot_start_is_not_left_going(self):
        from unittest import mock
        self.call("POST", "/api/allow", {})
        self.wait(lambda s: s["screen"] == "setup", "allowing")
        with mock.patch("steposaurus.envs.ready", return_value=self.tmp / "gone" / "python"):
            status, r = self.call("POST", "/api/run", {"values": self.values, "out": str(self.tmp / "out")})
        self.assertEqual(status, 400)
        self.assertIn("couldn't start", r["error"])
        self.assertEqual(self.state()["run"]["state"], "error")
        self.assertFalse(self.app.busy())

    def test_thumbnails(self):
        from PIL import Image
        photo = self.tmp / "photo.jpg"
        Image.new("RGB", (2000, 1500), "blue").save(photo)
        self.assertEqual(self.call("GET", "/thumb?p=" + str(photo))[0], 404)    # not one of the items
        self.app.s["items"] = [{"row": "0", "name": "photo", "values": {"file": str(photo)}, "pictures": []}]
        status, data = self.call("GET", "/thumb?p=" + str(photo))
        self.assertEqual(status, 200)
        import io
        self.assertLessEqual(max(Image.open(io.BytesIO(data)).size), 160)

    def test_a_whole_run(self):
        s = self.state()
        self.assertEqual(s["screen"], "first")
        self.assertEqual([x["name"] for x in s["pipeline"]["steps"]][:2], ["Take away the background", "Make the standard curve"])
        self.assertEqual(s["problems"], [])
        self.assertEqual(self.call("POST", "/api/run", {"values": self.values, "out": str(self.tmp / "out")})[0], 400)

        self.call("POST", "/api/allow", {})
        self.wait(lambda s: s["screen"] == "setup", "allowing")
        self.call("POST", "/api/scan", {"values": self.values})
        s = self.state()
        self.assertEqual(s["scan_error"], "")
        self.assertEqual(len(s["items"]), 22)                        # every well with a reading
        self.assertIn("label", s["columns"])

        off = [it["row"] for it in s["items"] if it["values"].get("well") == "C4"]
        self.assertEqual(len(off), 1)
        status, r = self.call("POST", "/api/run", {"values": self.values, "out": str(self.tmp / "out"), "off": off, "operator": "Test"})
        self.assertEqual(status, 200, r)
        s = self.wait(lambda s: s["run"] and s["run"]["state"] == "ask", "the curve question")
        self.assertEqual(s["run"]["ask"]["question"], "Does the curve look right?")
        show = s["run"]["ask"]["show"]
        self.assertEqual(show["name"], "curve")
        self.assertTrue(show["pictures"][0].endswith("standard-curve.png"))
        status, png = self.call("GET", "/picture?p=" + show["pictures"][0])
        self.assertEqual(status, 200)
        self.assertTrue(png.startswith(b"\x89PNG"))

        self.call("POST", "/api/control", {"do": "yes", "left": {}})
        s = self.wait(lambda s: s["run"]["state"] in ("done", "error"), "the end of the run")
        self.assertEqual(s["run"]["state"], "done", s["run"].get("error"))
        self.assertEqual([x["status"] for x in s["pipeline"]["steps"]], ["done"] * len(s["pipeline"]["steps"]))
        res = s["results"]
        self.assertEqual(res["status"], "Complete")
        names = [t["name"] for t in res["tables"]]
        self.assertIn("concentrations.xlsx", names)
        self.assertIn("left-out.csv", names)
        left = next(t for t in res["tables"] if t["name"] == "left-out.csv")
        self.assertIn("Not selected at setup", json.dumps(left["rows"]))
        self.assertTrue(any(p["name"] == "standard-curve.png" for p in res["pictures"]))
        last = json.loads((self.tmp / "home" / "last.json").read_text())
        self.assertEqual(last["_operator"], "Test")
        self.assertIn("testelisa1", json.loads((self.tmp / "home" / "allowed.json").read_text()))


@unittest.skipUnless(has_all(["photos"]), "needs --extra photos")
class Choices(Server):
    """What the person decides during a run: leaving out a failed item, stopping."""

    def setUp(self):
        from tests.test_actions import Photos
        self.tmp = Path(tempfile.mkdtemp())
        ph = Photos("test_photos_for_the_web")
        ph.setUp()
        folder = self.tmp / "photos"
        folder.mkdir()
        ph.photo(folder / "P1.jpg", stars=4)
        (folder / "P2.jpg").write_bytes(b"not a photo" * 50)
        (folder / "P2.xmp").write_text('xmp:Rating="5"')
        text = (HERE / "pipelines" / "photos-for-the-web.md").read_text(encoding="utf-8")
        text = text.replace("  format: orf\n", "  format: [jpg]\n").replace(
            "```step\naction: develop-raw\ncolours: camera\n```\n", "")
        self.pipeline = self.tmp / "photos.md"
        self.pipeline.write_text(text, encoding="utf-8")
        self.values = {"photos": str(folder), "web_size": "300"}
        self.server, self.app, url = start(self.pipeline, "testphotos1", home=self.tmp / "home")
        u = urlsplit(url)
        self.host, self.port, self.token = u.hostname, u.port, u.query.split("=", 1)[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def begin(self):
        self.call("POST", "/api/allow", {})
        self.wait(lambda s: s["screen"] == "setup", "allowing")
        self.call("POST", "/api/scan", {"values": self.values})
        status, r = self.call("POST", "/api/run", {"values": self.values, "out": str(self.tmp / "out")})
        self.assertEqual(status, 200, r)
        return self.wait(lambda s: s["run"]["state"] == "failed", "the broken photo")

    def test_leave_out_a_failed_item(self):
        s = self.begin()
        self.assertEqual(s["run"]["failed"]["item"], "P2")
        self.assertIn("can't be read as an image", s["run"]["failed"]["text"])
        self.call("POST", "/api/control", {"do": "leave"})
        s = self.wait(lambda s: s["run"]["state"] in ("done", "error"), "the end")
        self.assertEqual(s["run"]["state"], "done", s["run"].get("error"))
        left = next(t for t in s["results"]["tables"] if t["name"] == "left-out.csv")
        self.assertEqual(len(left["rows"]), 1)
        self.assertTrue(any(str(v).startswith("fix-exposure on P2") for v in left["rows"][0]))
        self.assertEqual(len([f for f in s["results"]["files"] if f.startswith("web/")]), 1)

    def test_stop(self):
        self.begin()
        self.call("POST", "/api/control", {"do": "stop"})
        s = self.wait(lambda s: s["run"]["state"] == "stopped", "stopping")
        self.assertIn("incomplete", s["results"]["status"])
        self.assertIn("run.json", s["results"]["files"])

    test_locks = test_a_whole_run = None


if __name__ == "__main__":
    unittest.main()


class PageScripts(unittest.TestCase):
    """The pages' scripts parse: a mistake in one leaves a blank page."""

    @unittest.skipUnless(__import__("shutil").which("node"), "needs Node.js")
    def test_scripts_parse(self):
        import subprocess
        web = HERE.parent / "src" / "steposaurus" / "web"
        code = ("const fs = require('fs');"
                "for (const f of process.argv.slice(1)) for (const m of fs.readFileSync(f, 'utf8')"
                ".matchAll(/<script>([\\s\\S]*?)<\\/script>/g)) new Function(m[1]);")
        r = subprocess.run(["node", "-e", code, str(web / "ui.html"), str(web / "phone.html")],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
