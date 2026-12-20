"""Built-in actions for photos: develop raw files, fix exposure, straighten,
resize, and add text. Each passes on a 16-bit TIFF (add-text an 8-bit PNG),
so nothing is lost between steps; saving makes the JPEG at the end.
"""

from __future__ import annotations

from pathlib import Path

from . import ActionError, Item, Setting, action
from .images import read_image

RAW = {".orf", ".cr2", ".cr3", ".nef", ".arw", ".dng", ".rw2", ".raf", ".pef", ".srw", ".nrw", ".orf"}
CORNERS = ("bottom-right", "bottom-left", "top-right", "top-left")


def write16(path: Path, rgb):
    import numpy as np
    import tifffile
    tifffile.imwrite(path, (np.clip(rgb, 0, 1) * 65535 + 0.5).astype("uint16"), photometric="rgb",
                     compression="zlib")
    return path


def _rgb(item: Item):
    import numpy as np
    image, _ = read_image(item.file)
    return image[..., :3] if image.shape[2] >= 3 else np.repeat(image, 3, axis=2)


@action("develop-raw", "Develop raw photos", needs="photos",
        settings={"colours": Setting("choice", "colours", "camera", choices=("camera", "auto", "daylight"))},
        columns={"file": None})
def develop_raw(item: Item, s):
    import numpy as np
    import rawpy
    if item.file.suffix.lower() not in RAW:
        raise ActionError(f"{item.file.name} isn't a raw photo")
    try:
        with rawpy.imread(str(item.file)) as raw:
            rgb = raw.postprocess(use_camera_wb=s["colours"] == "camera", use_auto_wb=s["colours"] == "auto",
                                  output_bps=16, no_auto_bright=False)
    except (rawpy.LibRawError, OSError) as e:
        raise ActionError(f"{item.file.name} couldn't be developed ({type(e).__name__}); "
                          f"the camera may be newer than this version of LibRaw") from None
    return {"file": write16(item.output(item.file.stem + ".tif"), rgb.astype("float32") / 65535)}


@action("fix-exposure", "Lighten or darken each photo", needs="photos",
        settings={"strength": Setting("choice", "how much", "gentle", choices=("gentle", "strong"))},
        columns={"file": None, "exposure_change": None})
def fix_exposure(item: Item, s):
    import numpy as np
    rgb = _rgb(item)
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype="float32")
    lo, hi = np.percentile(lum, [0.5, 99.7])
    stretched = np.clip((rgb - lo) / max(hi - lo, 1e-3), 0, 1)
    mid = float(np.median(np.clip((lum - lo) / max(hi - lo, 1e-3), 1e-4, 1)))
    gamma = np.clip(np.log(0.45) / np.log(mid), 0.5, 2.0)   # middle grey to 45%
    fixed = stretched ** gamma
    amount = 0.5 if s["strength"] == "gentle" else 1.0
    out = rgb * (1 - amount) + fixed * amount
    return {"file": write16(item.output(item.file.stem + ".tif"), out),
            "exposure_change": round(float(np.log2(np.median(out @ [0.2126, 0.7152, 0.0722]) /
                                                   max(np.median(lum), 1e-4))), 2)}


@action("straighten", "Straighten tilted photos", needs="photos",
        settings={"largest_tilt": Setting("number", "the largest tilt to fix", 3, unit="deg")},
        columns={"file": None, "tilt": None})
def straighten(item: Item, s):
    import numpy as np
    from skimage import feature, transform
    rgb = _rgb(item)
    limit = float(s["largest_tilt"])
    lum = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype="float32")
    scale = 800 / max(lum.shape)
    small = transform.rescale(lum, scale, anti_aliasing=True) if scale < 1 else lum
    edges = feature.canny(small, sigma=2)
    # Lines near upright or level, within the limit either way.
    near = np.deg2rad(np.linspace(-limit, limit, int(limit * 20) + 1))
    angles = np.concatenate([near, near + np.pi / 2])
    hspace, thetas, distances = transform.hough_line(edges, theta=angles)
    _, peaks, _ = transform.hough_line_peaks(hspace, thetas, distances, num_peaks=12)
    if not len(peaks):
        return {"file": item.file, "tilt": 0.0}
    # A line's angle from upright (or level); the photo's tilt, anticlockwise
    # positive, is the other way round.
    tilts = [-np.rad2deg(a if abs(a) <= np.deg2rad(limit) + 1e-9 else a - np.pi / 2) for a in peaks]
    tilt = float(np.median(tilts))
    # Only when several lines agree (a building, a horizon), not grass or
    # leaves pointing every way; and not for turns too small to see.
    agree = [a for a in tilts if abs(a - tilt) < 0.3]
    if len(agree) < 3 or len(agree) < len(tilts) / 2 or abs(tilt) < 0.3:
        return {"file": item.file, "tilt": 0.0}
    rotated = transform.rotate(rgb, -tilt, resize=False, mode="edge", order=3)
    # Crop to the largest upright rectangle with no filled-in corners.
    h, w = rgb.shape[:2]
    a = np.deg2rad(abs(tilt))
    keep = 1 / (np.cos(a) + np.sin(a) * max(h, w) / min(h, w))
    ch, cw = int(h * keep), int(w * keep)
    y0, x0 = (h - ch) // 2, (w - cw) // 2
    return {"file": write16(item.output(item.file.stem + ".tif"), rotated[y0:y0 + ch, x0:x0 + cw]),
            "tilt": round(tilt, 2)}


@action("resize", "Shrink each photo", needs="photos",
        settings={"longest_side": Setting("whole-number", "length of the longest side", 2048, unit="px")},
        columns={"file": None, "width": None, "height": None})
def resize(item: Item, s):
    from skimage import transform
    rgb = _rgb(item)
    h, w = rgb.shape[:2]
    longest = int(s["longest_side"])
    if longest < 1:
        raise ActionError("longest_side: needs to be at least 1 px")
    if max(h, w) > longest:
        k = longest / max(h, w)
        rgb = transform.resize(rgb, (round(h * k), round(w * k)), anti_aliasing=True, order=3)
    h, w = rgb.shape[:2]
    return {"file": write16(item.output(item.file.stem + ".tif"), rgb), "width": w, "height": h}


@action("add-text", "Add text to a corner of each photo", needs="photos",
        settings={
            "text": Setting("text", "the text", required=True),
            "corner": Setting("choice", "which corner", "bottom-right", choices=CORNERS),
            "size": Setting("number", "text height, as a share of the photo's shorter side", 3, unit="percent"),
        },
        columns={"file": None})
def add_text(item: Item, s):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    rgb = _rgb(item)
    im = Image.fromarray((np.clip(rgb, 0, 1) * 255 + 0.5).astype("uint8"))
    px = max(8, int(min(im.size) * float(s["size"]) / 100))
    font = ImageFont.load_default(size=px)
    draw = ImageDraw.Draw(im)
    text = str(s["text"])
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    tw, th, margin = right - left, bottom - top, px
    x = margin if "left" in s["corner"] else im.width - tw - margin
    y = margin if "top" in s["corner"] else im.height - th - margin
    draw.text((x - left, y - top), text, font=font, fill=(255, 255, 255),
              stroke_width=max(1, px // 14), stroke_fill=(0, 0, 0))
    out = item.output(item.file.stem + ".png")
    im.save(out)
    return {"file": out}
