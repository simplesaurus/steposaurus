"""Small pictures of photos and images for the page's lists, made with Pillow
and kept in memory only (nothing is written to disk)."""

from __future__ import annotations

import io
import threading
from collections import OrderedDict
from pathlib import Path

SIZE = 160          # longest side, in pixels
KEEP = 600          # thumbnails kept in memory, about 10 KB each
PREVIEW = 1200      # a preview's longest side, for pictures browsers can't show (TIFFs, raws)
KEEP_PREVIEWS = 30  # about 150 KB each

_cache: OrderedDict = OrderedDict()
_lock = threading.Lock()


def thumbnail(path: Path, size: int = SIZE) -> bytes | None:
    """A JPEG thumbnail (or, with size=PREVIEW, a preview), or None if Pillow can't read the file."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size, size)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    data = _make(path, size)
    with _lock:
        _cache[key] = data
        previews = [k for k in _cache if k[3] > SIZE]       # oldest first
        for k in previews[:max(0, len(previews) - KEEP_PREVIEWS)]:
            del _cache[k]
        while len(_cache) > KEEP:
            _cache.popitem(last=False)
    return data


def _make(path: Path, size: int) -> bytes | None:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            im.draft("RGB", (size * 2, size * 2))        # JPEGs: decode small, much faster
            im = ImageOps.exif_transpose(im)
            if im.mode in ("I;16", "I;16B", "I;16L", "I"):  # 16-bit greyscale (microscope TIFFs)
                im = im.point(lambda v: v / 256).convert("L")
            elif im.mode not in ("RGB", "L"):
                im = im.convert("RGB")
            im.thumbnail((size, size))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=80)
            return out.getvalue()
    except Exception:
        return None
