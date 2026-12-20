"""Built-in actions on microscope images and plate photos.

Each makes a picture beside its numbers (colonies circled, the gap shaded),
so the person can see what was counted and measured, not only the count.
find-objects and measure-objects began in the run-steps prototype.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..units import Quantity, ureg
from . import ActionError, Item, Setting, action

COLONY_SIDES = ("either", "lighter", "darker")


# --- reading and writing images --------------------------------------------

def read_image(path: Path):
    """(height × width × channels float array in 0..1, µm per pixel or None)."""
    import numpy as np
    path = Path(path)
    size = None
    if path.suffix.lower() in (".tif", ".tiff"):
        import tifffile
        with tifffile.TiffFile(path) as tif:
            series = tif.series[0]
            data, axes = series.asarray(), series.axes
            size = _tiff_pixel_size(tif)
        for ax in "ZT":
            if ax in axes and data.shape[axes.index(ax)] > 1:
                what = "a z-stack" if ax == "Z" else "a time series"
                raise ActionError(f"{path.name} is {what}; only single images work so far")
        y, x = axes.index("Y"), axes.index("X")
        rest = [i for i in range(data.ndim) if i not in (y, x)]
        data = np.transpose(data, [y, x] + rest).reshape(data.shape[y], data.shape[x], -1)
    else:
        from PIL import Image, ImageOps
        try:
            with Image.open(path) as im:
                im = ImageOps.exif_transpose(im)
                data = np.asarray(im.convert("RGB") if im.mode not in ("L", "I;16", "I", "F") else im)
        except OSError:
            raise ActionError(f"{path.name} can't be read as an image") from None
        if data.ndim == 2:
            data = data[..., None]
    if data.dtype.kind in "ui":
        data = data.astype("float32") / np.iinfo(data.dtype).max
    else:
        data = data.astype("float32")
        top = float(data.max()) if data.size else 1.0
        if top > 1:
            data = data / top
    return data, size


def grey(image):
    import numpy as np
    if image.shape[2] >= 3:
        return image[..., 0] * 0.2126 + image[..., 1] * 0.7152 + image[..., 2] * 0.0722
    return np.mean(image, axis=2)


def save_preview(path: Path, rgb, longest=1600):
    """An 8-bit picture for people to look at (not for measuring)."""
    import numpy as np
    from PIL import Image
    im = Image.fromarray((np.clip(rgb, 0, 1) * 255).astype("uint8"))
    if max(im.size) > longest:
        im.thumbnail((longest, longest))
    im.save(path, quality=88) if path.suffix.lower() in (".jpg", ".jpeg") else im.save(path)
    return path


def _tiff_pixel_size(tif):
    """µm per pixel from OME or ImageJ details. Plain TIFF resolution is a
    print size as often as a real one, so it isn't trusted."""
    scale = {"µm": 1, "μm": 1, "um": 1, "micron": 1, "microns": 1, "\\u00B5m": 1, "nm": 1e-3, "mm": 1e3}
    if tif.ome_metadata:
        m = re.search(r'PhysicalSizeX="([\d.eE+-]+)"', tif.ome_metadata)
        u = re.search(r'PhysicalSizeXUnit="([^"]+)"', tif.ome_metadata)
        unit = scale.get(u[1] if u else "µm")
        if m and unit:
            return float(m[1]) * unit
    ij = tif.imagej_metadata
    tag = tif.pages[0].tags.get("XResolution")
    if ij and tag and ij.get("unit") in scale and tag.value[0]:
        return tag.value[1] / tag.value[0] * scale[ij["unit"]]
    return None


def _area(pixels: float, um_per_px):
    if um_per_px:
        return Quantity(pixels * um_per_px ** 2, ureg.micrometer ** 2)
    return Quantity(pixels, ureg.image_pixel ** 2)


# --- colonies --------------------------------------------------------------

@action("count-colonies", "Count the colonies on each plate", needs="images",
        settings={
            "smallest": Setting("number", "the smallest colony across", 0.2, unit="mm"),
            "split_touching": Setting("yes-no", "split colonies that touch", True),
            "plate_diameter": Setting("number", "the plate's diameter", 90, unit="mm"),
            "colonies_are": Setting("choice", "colonies are", "either", choices=COLONY_SIDES),
        },
        columns={"colonies": None, "plate_found": None, "circled": None})
def count_colonies(item: Item, s):
    import numpy as np
    from scipy import ndimage as ndi
    from skimage import feature, filters, measure, segmentation, transform

    image, _ = read_image(item.file)
    g = grey(image)
    h, w = g.shape

    # The plate: the strongest large circle, found on a small copy.
    scale = 512 / max(h, w)
    small = transform.rescale(g, scale, anti_aliasing=True) if scale < 1 else g
    scale = min(scale, 1.0)
    edges = feature.canny(small, sigma=2)
    lo, hi = int(min(small.shape) * 0.25), int(min(small.shape) * 0.52)
    radii = np.arange(lo, hi, 2)
    found = transform.hough_circle(edges, radii)
    _, cx, cy, r = transform.hough_circle_peaks(found, radii, total_num_peaks=1)
    strength = float(found.max()) if found.size else 0.0
    if not len(r) or strength < 0.25:
        item.log(f"  {item.file.name}: no plate found")
        return {"colonies": float("nan"), "plate_found": False}
    cx, cy, r = cx[0] / scale, cy[0] / scale, r[0] / scale
    mm_per_px = float(s["plate_diameter"]) / (2 * r)

    yy, xx = np.mgrid[:h, :w]
    inside = (yy - cy) ** 2 + (xx - cx) ** 2 < (0.92 * r) ** 2

    # Colonies stand out from the agar's slowly changing background.
    background = ndi.gaussian_filter(np.where(inside, g, np.median(g[inside])), 3 / mm_per_px)
    diff = g - background
    signal = {"lighter": diff, "darker": -diff, "either": np.abs(diff)}[s["colonies_are"]]
    values = signal[inside]
    spread = 1.4826 * np.median(np.abs(values - np.median(values))) + 1e-6
    threshold = max(filters.threshold_otsu(values), np.median(values) + 5 * spread)
    mask = ndi.binary_fill_holes((signal > threshold) & inside)

    smallest_px = max(1.0, float(s["smallest"]) / mm_per_px)
    min_area = np.pi * (smallest_px / 2) ** 2
    if s["split_touching"]:
        dist = ndi.distance_transform_edt(mask)
        peaks = feature.peak_local_max(dist, min_distance=max(2, int(smallest_px / 2)),
                                       labels=measure.label(mask), exclude_border=False)
        marks = np.zeros(g.shape, "int32")
        marks[tuple(peaks.T)] = np.arange(1, len(peaks) + 1)
        labels = segmentation.watershed(-dist, marks, mask=mask)
    else:
        labels = measure.label(mask)
    kept = [p for p in measure.regionprops(labels) if p.area >= min_area]

    rgb = image[..., :3] if image.shape[2] >= 3 else np.repeat(image, 3, axis=2)
    picture = rgb.copy()
    from skimage.draw import circle_perimeter
    for p in kept:
        y, x = p.centroid
        rr, cc = circle_perimeter(int(y), int(x), int(p.equivalent_diameter_area / 2 + 3), shape=g.shape)
        picture[rr, cc] = (1.0, 0.1, 0.6)
    rr, cc = circle_perimeter(int(cy), int(cx), int(r), shape=g.shape)
    picture[rr, cc] = (0.1, 0.6, 1.0)
    circled = save_preview(item.output("circled.jpg"), picture)
    return {"colonies": len(kept), "plate_found": True, "circled": circled}


# --- wound healing ----------------------------------------------------------

@action("measure-gap", "Measure the gap with no cells", needs="images",
        settings={
            "texture_size": Setting("whole-number", "how far to look for cell texture", 15, unit="px"),
            "smallest_gap": Setting("number", "ignore gaps smaller than this share of the image", 1, unit="percent"),
        },
        columns={"gap_area": None, "gap_share": None, "shaded": None})
def measure_gap(item: Item, s):
    import numpy as np
    from scipy import ndimage as ndi
    from skimage import filters, morphology

    image, um_per_px = read_image(item.file)
    g = grey(image)
    size = max(3, int(s["texture_size"]))
    mean = ndi.uniform_filter(g, size)
    texture = np.sqrt(np.clip(ndi.uniform_filter(g * g, size) - mean * mean, 0, None))
    if texture.max() - texture.min() < 1e-6:
        raise ActionError(f"{item.file.name} has no texture at all, so cells and gap can't be told apart")
    cells = texture > filters.threshold_otsu(texture)
    gap = ~ndi.binary_closing(cells, structure=morphology.disk(size // 2), border_value=1)
    smallest = g.size * float(s["smallest_gap"]) / 100
    gap = morphology.remove_small_objects(gap, max_size=max(1, int(smallest)))
    gap = morphology.remove_small_holes(gap, max_size=max(1, int(smallest)))
    pixels = float(gap.sum())

    rgb = image[..., :3] if image.shape[2] >= 3 else np.repeat(image, 3, axis=2)
    shaded = rgb.copy()
    shaded[gap] = shaded[gap] * 0.5 + np.array([0.0, 0.45, 0.9]) * 0.5
    picture = save_preview(item.output("shaded.png"), shaded)
    return {"gap_area": _area(pixels, um_per_px), "gap_share": round(pixels / g.size, 4), "shaded": picture}


# --- objects (from the run-steps prototype) ----------------------------------

@action("find-objects", "Find objects brighter than the background", needs="images",
        settings={
            "channel": Setting("whole-number", "channel", 1),
            "smooth": Setting("number", "smoothing", 1.0, unit="px"),
            "smallest": Setting("number", "the smallest object's area", 0, unit="px**2"),
            "touching_edge": Setting("choice", "objects touching the edge", "leave out", choices=("leave out", "keep")),
            "split_touching": Setting("yes-no", "split objects that touch", True),
        },
        columns={"objects": None, "sharpness": None, "outlined": None, "object_labels": None, "object_list": None})
def find_objects(item: Item, s):
    import numpy as np
    import tifffile
    from scipy import ndimage as ndi
    from skimage import feature, filters, measure, segmentation

    image, um_per_px = read_image(item.file)
    ch = _channel(image, s["channel"], item)
    smooth = filters.gaussian(ch, s["smooth"], preserve_range=True) if s["smooth"] else ch
    # How steep the edges are, as a share of the picture's own range: points
    # out blurred images to look at, and isn't used to decide anything.
    soft = ndi.gaussian_filter(ch, 1.5)
    steep = np.percentile(np.hypot(ndi.sobel(soft, 0), ndi.sobel(soft, 1)), 99)
    sharpness = round(float(steep / (np.percentile(soft, 99) - np.percentile(soft, 10) + 1e-6)), 3)

    labels = np.zeros(ch.shape, "int32")
    if smooth.max() > smooth.min():
        mask = ndi.binary_fill_holes(smooth > filters.threshold_otsu(smooth))
        if s["split_touching"]:
            dist = filters.gaussian(ndi.distance_transform_edt(mask), 1.5)
            peaks = feature.peak_local_max(dist, min_distance=5, labels=measure.label(mask), exclude_border=False)
            marks = np.zeros(ch.shape, "int32")
            marks[tuple(peaks.T)] = np.arange(1, len(peaks) + 1)
            labels = segmentation.watershed(-dist, marks, mask=mask)
        else:
            labels = measure.label(mask)

    h, w = ch.shape
    kept = np.zeros_like(labels)
    rows = []
    for r in measure.regionprops(labels):
        y0, x0, y1, x1 = r.bbox
        edge = y0 == 0 or x0 == 0 or y1 == h or x1 == w
        if r.area < float(s["smallest"]) or (edge and s["touching_edge"] == "leave out"):
            continue
        n = len(rows) + 1
        kept[labels == r.label] = n
        row = {"object": n, "area_px": int(r.area)}
        if um_per_px:
            row["area_um2"] = round(float(r.area) * um_per_px ** 2, 2)
        rows.append(row)

    import pandas as pd
    labels_file = item.output("objects.tif")
    tifffile.imwrite(labels_file, kept, compression="zlib")
    list_file = item.output("objects.csv")
    pd.DataFrame(rows, columns=["object", "area_px"] + (["area_um2"] if um_per_px else [])).to_csv(list_file, index=False)
    rgb = np.repeat(ch[..., None] / (ch.max() or 1), 3, axis=2)
    edges = segmentation.find_boundaries(kept, mode="outer")
    rgb[edges] = (1.0, 0.8, 0.0)
    return {"objects": len(rows), "sharpness": sharpness,
            "outlined": save_preview(item.output("outlined.png"), rgb),
            "object_labels": labels_file, "object_list": list_file}


@action("measure-objects", "Measure each object found", needs="images",
        settings={"channel": Setting("whole-number", "the channel to measure brightness in", 1)},
        columns={"mean_brightness": None, "object_list": None})
def measure_objects(item: Item, s):
    import numpy as np
    import pandas as pd
    import tifffile
    from skimage import measure

    if not item.row.get("object_labels"):
        raise ActionError("measure-objects needs find-objects in an earlier step")
    labels = tifffile.imread(item.row["object_labels"])
    image, _ = read_image(item.file)
    ch = _channel(image, s["channel"], item)
    objects = pd.read_csv(item.row["object_list"])
    by_label = {r.label: r for r in measure.regionprops(labels, intensity_image=ch)}
    objects["brightness"] = [round(float(by_label[n].intensity_mean), 4) if n in by_label else None
                             for n in objects["object"]]
    objects["roundness"] = [
        round(min(1.0, 4 * np.pi * by_label[n].area / by_label[n].perimeter_crofton ** 2), 3)
        if n in by_label and by_label[n].perimeter_crofton else None for n in objects["object"]]
    list_file = item.output("objects-measured.csv")
    objects.to_csv(list_file, index=False)
    mean = float(objects["brightness"].mean()) if len(objects) else float("nan")
    return {"mean_brightness": round(mean, 4), "object_list": list_file}


def _channel(image, number, item):
    n = int(number)
    if not 1 <= n <= image.shape[2]:
        raise ActionError(f"the step uses channel {n}, but {item.file.name} has {image.shape[2]}")
    return image[..., n - 1]
