"""Photos from a phone: the upload server's rules, over the real network address."""

import http.client
import json
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote, urlsplit

from steposaurus.web.phone import PhoneError, PhoneUpload, local_address, qr_matrix

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 500

try:
    local_address()
    NETWORK = True
except PhoneError:
    NETWORK = False


@unittest.skipUnless(NETWORK, "this computer isn't on a network")
class Phone(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.up = PhoneUpload(self.tmp / "photos", "photos of the plates", "plate{plate}.jpg")
        u = urlsplit(self.up.start())
        self.host, self.port, self.path = u.hostname, u.port, u.path

    def tearDown(self):
        self.up.stop()

    def send(self, data, name="IMG_0001.JPG", path=None, **fields):
        c = http.client.HTTPConnection(self.host, self.port, timeout=10)
        q = "&".join(f"{k}={quote(str(v))}" for k, v in {"name": name, **fields}.items())
        c.request("POST", f"{path or self.path}/file?{q}", body=data)
        r = c.getresponse()
        return r.status, r.read()

    def get(self, path):
        c = http.client.HTTPConnection(self.host, self.port, timeout=10)
        c.request("GET", path)
        r = c.getresponse()
        return r.status, r.read()

    def test_not_on_this_computer_only(self):
        self.assertFalse(self.host.startswith("127."))

    def test_page_and_info(self):
        status, page = self.get(self.path)
        self.assertEqual(status, 200)
        self.assertIn(b"Take a photo", page)
        info = json.loads(self.get(self.path + "/info")[1])
        self.assertEqual(info["parts"], ["plate"])

    def test_named_by_the_pattern_and_never_overwritten(self):
        self.assertEqual(self.send(JPEG, plate="07")[0], 200)
        self.assertEqual(self.send(JPEG, plate="07")[0], 200)
        self.assertEqual(self.send(PNG, name="screen.png", plate="8")[0], 200)
        names = sorted(f.name for f in (self.tmp / "photos").iterdir())
        self.assertEqual(names, ["plate07.jpg", "plate07_2.jpg", "plate8.png"])
        self.assertEqual([f["name"] for f in self.up.state()["files"]], ["plate07.jpg", "plate07_2.jpg", "plate8.png"])

    def test_refusals(self):
        self.assertEqual(self.send(JPEG, path="/u/wrong-secret", plate="1")[0], 404)
        self.assertEqual(self.get("/u/wrong-secret")[0], 404)
        self.assertEqual(self.get("/")[0], 404)
        self.assertEqual(self.send(JPEG)[0], 400)                                       # no plate number
        self.assertEqual(self.send(b"#!/bin/sh\necho hi\n" * 10, plate="2")[0], 400)    # not a picture
        self.assertEqual(self.send(JPEG, name="evil.sh", plate="2")[0], 400)
        self.assertEqual(self.send(JPEG, plate="../../x")[0], 200)                      # made safe
        self.assertTrue(all(f.parent == self.tmp / "photos" for f in (self.tmp / "photos").iterdir()))
        self.assertFalse(list((self.tmp / "photos").glob("*.part")))

    def test_closed_means_closed(self):
        self.up.stop()
        import time
        time.sleep(0.5)
        with self.assertRaises(OSError):
            self.send(JPEG, plate="3")

    def test_qr(self):
        rows = qr_matrix(self.up.url)
        self.assertEqual(len(rows), len(rows[0]))
        self.assertTrue(set("".join(rows)) <= {"0", "1"})


if __name__ == "__main__":
    unittest.main()
