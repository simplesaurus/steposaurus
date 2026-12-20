"""Take the documentation's screenshots from real runs, into docs/images/.

    uv run --all-extras --with playwright python scripts/docs-screenshots.py [CHROMIUM]

CHROMIUM is a Chromium to use, if Playwright's own isn't installed.
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import http.client
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
IMAGES = ROOT / "docs" / "images"
SIZE = {"width": 1280, "height": 760}


class Page:
    def __init__(self, md: Path, pid: str, home: Path):
        from steposaurus.web.server import start
        self.server, self.app, self.url = start(md, pid, home=home)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        u = urlsplit(self.url)
        self.host, self.port, self.token = u.hostname, u.port, u.query.split("=", 1)[1]

    def call(self, method, path, body=None):
        c = http.client.HTTPConnection(self.host, self.port, timeout=60)
        c.request(method, path, json.dumps(body) if body is not None else None,
                  {"X-Token": self.token, "Host": f"127.0.0.1:{self.port}"})
        return json.loads(c.getresponse().read() or b"{}")

    def wait(self, test, seconds=300):
        end = time.time() + seconds
        while time.time() < end:
            s = self.call("GET", "/api/state")
            if test(s):
                return s
            time.sleep(0.2)
        raise TimeoutError

    def close(self):
        self.server.shutdown()
        self.app.close()


def shot(pg, name):
    time.sleep(1.2)
    pg.screenshot(path=str(IMAGES / f"{name}.png"))
    print("took", name)


def elisa(browser, tmp: Path):
    from tests.test_actions import Elisa
    e = Elisa("test_concentrations")
    e.tmp, e.rng = tmp, None
    values = e.make_plate()
    md = tmp / "elisa.md"
    md.write_text((ROOT / "tests" / "pipelines" / "elisa.md").read_text(encoding="utf-8"), encoding="utf-8")
    page = Page(md, "docselisa1", tmp / "home")
    pg = browser.new_page(viewport=SIZE)
    pg.goto(page.url)
    shot(pg, "allow")
    pg.get_by_role("button", name="Allow and continue").click()
    page.wait(lambda s: s["screen"] == "setup")
    pg.fill("#in-reading", values["reading"])
    pg.press("#in-reading", "Tab")
    pg.fill("#in-plate_map", values["plate_map"])
    pg.press("#in-plate_map", "Tab")
    pg.fill("#out", str(tmp / "results"))
    page.wait(lambda s: len(s["items"]) > 0)
    shot(pg, "setup")
    pg.locator("button.b.main", has_text="Run").click()
    page.wait(lambda s: s["run"] and s["run"]["state"] == "ask")
    shot(pg, "check")
    pg.get_by_role("button", name="Yes, continue").click()
    page.wait(lambda s: s["run"]["state"] == "done")
    shot(pg, "results")
    page.close()


def photos(browser, tmp: Path):
    from tests.test_actions import Photos
    ph = Photos("test_photos_for_the_web")
    ph.setUp()
    folder = tmp / "photos"
    folder.mkdir()
    for i in range(40):
        ph.photo(folder / f"P{i + 1:03d}.jpg", stars=4)
    text = (ROOT / "tests" / "pipelines" / "photos-for-the-web.md").read_text(encoding="utf-8")
    text = text.replace("  format: orf\n", "  format: [jpg]\n").replace("```step\naction: develop-raw\ncolours: camera\n```\n", "")
    md = tmp / "photos.md"
    md.write_text(text, encoding="utf-8")
    page = Page(md, "docsphotos1", tmp / "home")
    page.call("POST", "/api/allow", {})
    page.wait(lambda s: s["screen"] == "setup")
    pg = browser.new_page(viewport=SIZE)
    pg.goto(page.url)
    pg.fill("#in-photos", str(folder))
    pg.press("#in-photos", "Tab")
    pg.fill("#out", str(tmp / "results"))
    page.wait(lambda s: len(s["items"]) > 0)
    pg.locator("button.b.main", has_text="Run").click()
    page.wait(lambda s: s["run"] and s["run"]["step"] >= 2 and (s["run"]["progress"] or [0])[0] >= 25)
    pg.screenshot(path=str(IMAGES / "run.png"))
    print("took run")
    page.wait(lambda s: s["run"]["state"] in ("done", "error"))
    page.close()


if __name__ == "__main__":
    from playwright.sync_api import sync_playwright
    IMAGES.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(**({"executable_path": sys.argv[1]} if len(sys.argv) > 1 else {}))
        elisa(browser, Path(tempfile.mkdtemp()))
        photos(browser, Path(tempfile.mkdtemp()))
        browser.close()
