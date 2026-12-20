"""Small pictures of photos and images for the page's lists, made with Pillow
and kept in memory only (nothing is written to disk)."""

from __future__ import annotations

import io
import threading
from collections import OrderedDict
from pathlib import Path

SIZE = 160          # longest side, in pixels
KEEP = 600          # thumbnails kept in memory, about 10 KB each

_cache: OrderedDict = OrderedDict()
_lock = threading.Lock()


def thumbnail(path: Path) -> bytes | None:
    """A JPEG thumbnail, or None if Pillow can't read the file."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    data = _make(path)
    with _lock:
        _cache[key] = data
        while len(_cache) > KEEP:
            _cache.popitem(last=False)
    return data


def _make(path: Path) -> bytes | None:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            im.draft("RGB", (SIZE * 2, SIZE * 2))        # JPEGs: decode small, much faster
            im = ImageOps.exif_transpose(im)
            if im.mode in ("I;16", "I;16B", "I;16L", "I"):  # 16-bit greyscale (microscope TIFFs)
                im = im.point(lambda v: v / 256).convert("L")
            elif im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.thumbnail((SIZE, SIZE))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80)
            return out.getvalue()
    except Exception:
        return None
