"""Details files carry, as columns: a photo's star rating and when it was taken.

Stars come from an XMP sidecar (photo.xmp or photo.ORF.xmp, as digiKam and
Lightroom write them) when there is one, else from the XMP inside the file.
The date comes from EXIF (exifread reads raw files too, when installed).
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import re
from pathlib import Path

PHOTOS = {".jpg", ".jpeg", ".tif", ".tiff", ".png", ".heic", ".orf", ".cr2", ".cr3", ".nef", ".arw",
          ".dng", ".rw2", ".raf", ".pef", ".srw"}
RATING = re.compile(rb'xmp:Rating(?:="|>)\s*(-?\d+)')
EXIF_DATE = re.compile(r"^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})")


def read(path: Path) -> dict:
    if path.suffix.lower() not in PHOTOS:
        return {}
    out = {}
    stars = _stars(path)
    if stars is not None:
        out["stars"] = stars
    taken = _date(path)
    if taken is not None:
        out["date_taken"] = taken
    return out


def _stars(path: Path):
    for side in (path.with_suffix(".xmp"), path.with_name(path.name + ".xmp"),
                 path.with_suffix(".XMP"), path.with_name(path.name + ".XMP")):
        if side.is_file():
            m = RATING.search(side.read_bytes())
            if m:
                return max(0, int(m[1]))
    try:
        with open(path, "rb") as f:
            m = RATING.search(f.read(262_144))   # XMP sits near the start
    except OSError:
        return None
    return max(0, int(m[1])) if m else None


def _date(path: Path):
    text = None
    if importlib.util.find_spec("exifread"):
        import logging

        import exifread
        logging.getLogger("exifread").setLevel(logging.ERROR)
        try:
            with open(path, "rb") as f:
                tags = exifread.process_file(f, details=False, stop_tag="DateTimeOriginal")
            tag = tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime")
            text = str(tag) if tag else None
        except Exception:  # exifread raises many kinds on odd files
            text = None
    elif path.suffix.lower() in (".jpg", ".jpeg", ".tif", ".tiff") and importlib.util.find_spec("PIL"):
        from PIL import Image
        try:
            with Image.open(path) as im:
                exif = im.getexif()
                text = exif.get_ifd(0x8769).get(0x9003) or exif.get(0x0132)
        except OSError:
            text = None
    m = EXIF_DATE.match(str(text or ""))
    return dt.datetime(*map(int, m.groups())) if m else None
