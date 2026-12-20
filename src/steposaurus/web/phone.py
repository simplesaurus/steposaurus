"""Taking photos with a phone: a QR code on the page opens an upload page on
the phone, over the local network, that saves pictures into a folder here.

This is the only part of Steposaurus reachable from another device, so it
does as little as it can:

- it starts only when the person asks, for one folder, and stops when they
  press Done, or after 30 minutes with no uploads;
- it listens on this computer's local network address, and every request
  must carry its own secret (in the QR code), not the page's;
- it only receives pictures: image types, checked by their first bytes,
  up to a size limit; it never overwrites or serves back a file.

The phone and the computer must be on the same network, and the upload is
plain HTTP, so anyone on that network who can see its traffic could see the
pictures: fine for plates and gels on a lab network, not for patients.
"""

from __future__ import annotations

import json
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from ..check import TEMPLATE_PART

KINDS = {".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"], ".png": [b"\x89PNG"],
         ".tif": [b"II*\x00", b"MM\x00*"], ".tiff": [b"II*\x00", b"MM\x00*"], ".webp": [b"RIFF"],
         ".heic": [b"ftyp"], ".heif": [b"ftyp"], ".dng": [b"II*\x00", b"MM\x00*"]}
LARGEST = 60 * 1024 * 1024      # one photo
MOST_FILES = 1000
IDLE = 30 * 60


class PhoneError(RuntimeError):
    """Why phone upload can't start, in words for the person."""


def local_address() -> str:
    """This computer's address on its local network (no packet is sent)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    if not ip or ip.startswith("127."):
        raise PhoneError("This computer isn't on a network a phone could reach. Connect it to Wi-Fi "
                         "or a network cable, on the same network as the phone.")
    return ip


def qr_matrix(text: str) -> list[str]:
    """The QR code as rows of 0 and 1, for the page to draw (quiet zone included)."""
    import segno
    q = segno.make(text, error="m", micro=False)
    return ["".join("1" if c else "0" for c in row) for row in q.matrix_iter(border=4)]


class PhoneUpload:
    def __init__(self, folder: Path, label: str, template: str | None = None):
        self.folder = Path(folder)
        self.label = label
        self.template = template or ""
        self.parts = TEMPLATE_PART.findall(self.template)
        self.token = secrets.token_urlsafe(18)
        self.files: list[dict] = []
        self.lock = threading.Lock()
        self.last = time.time()
        self.server: ThreadingHTTPServer | None = None
        self.url = ""

    # ---- starting and stopping

    def start(self) -> str:
        ip = local_address()
        self.folder.mkdir(parents=True, exist_ok=True)
        try:
            self.server = ThreadingHTTPServer((ip, 0), _handler(self))
        except OSError as e:
            raise PhoneError(f"Phone upload couldn't start ({e}).") from None
        self.server.daemon_threads = True
        self.url = f"http://{ip}:{self.server.server_address[1]}/u/{self.token}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()
        return self.url

    def stop(self) -> None:
        if self.server:
            server, self.server = self.server, None
            threading.Thread(target=server.shutdown, daemon=True).start()

    @property
    def running(self) -> bool:
        return self.server is not None

    def _watch(self) -> None:
        while self.server:
            time.sleep(10)
            if time.time() - self.last > IDLE:
                self.stop()

    def state(self) -> dict:
        with self.lock:
            return {"url": self.url, "folder": str(self.folder), "label": self.label, "running": self.running,
                    "parts": self.parts, "qr": qr_matrix(self.url) if self.url else [], "files": list(self.files)}

    # ---- receiving

    def name_for(self, original: str, fields: dict) -> str:
        """The file's name here: the pipeline's pattern filled in, else the phone's name, made safe."""
        suffix = Path(original).suffix.lower()
        if suffix not in KINDS:
            raise ValueError("only photos and pictures can be sent (JPEG, PNG, TIFF, HEIC)")
        if self.template:
            missing = [p for p in self.parts if not str(fields.get(p, "")).strip()]
            if missing:
                raise ValueError(f"fill in {', '.join(missing)} first")
            values = {p: re.sub(r"[^A-Za-z0-9_.-]", "_", str(fields[p]).strip())[:40] for p in self.parts}
            name = TEMPLATE_PART.sub(lambda m: values[m.group(1)], self.template)
            # The pattern's own ending, unless the photo is another kind (a PNG isn't named .jpg).
            given = Path(name).suffix.lower()
            jpeg = (".jpg", ".jpeg")
            if given != suffix and not (given in jpeg and suffix in jpeg):
                name = Path(name).stem + suffix
        else:
            name = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(original).name)[:100] or "photo" + suffix
        if "/" in name or "\\" in name or name.startswith("."):
            raise ValueError("that name can't be used")
        return name

    def receive(self, original: str, fields: dict, stream, length: int) -> dict:
        if length <= 0 or length > LARGEST:
            raise ValueError(f"a photo can be at most {LARGEST // 1024 // 1024} MB")
        with self.lock:
            if len(self.files) >= MOST_FILES:
                raise ValueError("that's as many photos as one upload takes")
        name = self.name_for(original, fields)
        head = stream.read(min(length, 16))
        suffix = Path(name).suffix.lower()
        ok = any(head.startswith(m) or (m == b"ftyp" and head[4:8] == b"ftyp") for m in KINDS[suffix])
        if not ok:
            raise ValueError("that file isn't the kind of picture its name says")
        with self.lock:
            dest = self.folder / name
            n = 2
            while dest.exists():   # never overwrite: number a second photo of the same thing
                dest = self.folder / f"{Path(name).stem}_{n}{suffix}"
                n += 1
            part = dest.with_name(dest.name + ".part")
            part.touch(exist_ok=False)
        try:
            with open(part, "wb") as f:
                f.write(head)
                left = length - len(head)
                while left > 0:
                    chunk = stream.read(min(left, 1 << 20))
                    if not chunk:
                        raise ValueError("the upload stopped before the end")
                    f.write(chunk)
                    left -= len(chunk)
            part.rename(dest)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        entry = {"name": dest.name, "bytes": length, "time": time.strftime("%H:%M:%S")}
        with self.lock:
            self.files.append(entry)
            self.last = time.time()
        return entry


def _handler(up: PhoneUpload):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body: bytes, kind="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; img-src blob:; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def ours(self) -> str | None:
            """What's asked for after the secret ("", "/file" or "/info"); None if not ours."""
            u = urlsplit(self.path)
            m = re.fullmatch(r"/u/([A-Za-z0-9_-]+)(/file|/info)?", u.path)
            if not m or not up.running or not secrets.compare_digest(m[1].encode(), up.token.encode()):
                self.reply(404, b"Not found", "text/plain")
                return None
            return m[2] or ""

        def do_GET(self):
            what = self.ours()
            if what == "":
                page = (Path(__file__).parent / "phone.html").read_text(encoding="utf-8")
                self.reply(200, page.encode(), "text/html; charset=utf-8")
            elif what == "/info":
                with up.lock:
                    info = {"label": up.label, "parts": up.parts, "template": up.template, "received": len(up.files)}
                self.reply(200, json.dumps(info).encode())
            elif what is not None:
                self.reply(404, b"Not found", "text/plain")

        def do_POST(self):
            if self.ours() != "/file":
                return
            q = parse_qs(urlsplit(self.path).query)
            fields = {p: unquote(q.get(p, [""])[0]) for p in up.parts}
            try:
                entry = up.receive(unquote(q.get("name", [""])[0]), fields, self.rfile,
                                   int(self.headers.get("Content-Length") or 0))
            except ValueError as e:
                return self.reply(400, json.dumps({"error": str(e)}).encode())
            self.reply(200, json.dumps(entry).encode())

    return Handler
