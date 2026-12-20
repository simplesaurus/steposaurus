"""The built-in actions, run through the five test pipelines on made-up data
whose right answers are known.

Needs the optional packages: uv run --all-extras python -m unittest
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from steposaurus.pipeline import read
from steposaurus.run import RunError, run_pipeline

PIPELINES = Path(__file__).parent / "pipelines"
HAVE = {m: importlib.util.find_spec(m) is not None for m in ("skimage", "scipy", "tifffile", "PIL", "rawpy", "exifread")}
needs_images = unittest.skipUnless(HAVE["skimage"] and HAVE["tifffile"] and HAVE["PIL"], "needs --extra images")
needs_photos = unittest.skipUnless(HAVE["skimage"] and HAVE["PIL"] and HAVE["exifread"], "needs --extra photos")
needs_curves = unittest.skipUnless(HAVE["scipy"], "needs --extra curves")


def logistic(x, a, b, c, d):
    return d + (a - d) / (1 + (x / c) ** b)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rng = np.random.default_rng(7)

    def pipeline(self, name, change=None):
        text = (PIPELINES / name).read_text(encoding="utf-8")
        for old, new in (change or {}).items():
            assert old in text, old
            text = text.replace(old, new)
        f = self.tmp / name
        f.write_text(text, encoding="utf-8")
        return read(f)


@needs_curves
class Elisa(Base):
    A, B, C, D = 0.0, 1.3, 180.0, 2.6
    BACKGROUND = 0.08
    SAMPLES = {"S1": 75.0, "S2": 320.0, "S3": 9000.0}   # S3 is beyond the standards

    def make_plate(self):
        rows, plate_map = {}, []
        standards = [1000, 500, 250, 125, 62.5, 31.25, 15.625]
        for i, conc in enumerate(standards):          # columns 1-2: standards, duplicates
            for col in (1, 2):
                well = f"{'ABCDEFGH'[i]}{col}"
                rows[well] = logistic(conc, self.A, self.B, self.C, self.D) + self.BACKGROUND
                plate_map.append({"well": well, "label": "standard", "concentration": conc})
        for col in (1, 2):                              # H1, H2: blanks
            rows[f"H{col}"] = self.BACKGROUND
            plate_map.append({"well": f"H{col}", "label": "blank"})
        for i, (name, conc) in enumerate(self.SAMPLES.items()):  # columns 3-4: samples, duplicates
            for col in (3, 4):
                well = f"{'ABCDEFGH'[i]}{col}"
                rows[well] = logistic(conc, self.A, self.B, self.C, self.D) + self.BACKGROUND + (0.002 if col == 4 else -0.002)
                plate_map.append({"well": f"{'ABCDEFGH'[i]}0{col}", "label": "sample", "sample": name})
        # As a plate reader exports it: details above, then the grid.
        blank = [None] * 13
        sheet = [["Plate reader export"] + blank[1:], ["Wavelength: 450 nm"] + blank[1:], blank,
                 [None] + list(range(1, 13))]
        for letter in "ABCDEFGH":
            sheet.append([letter] + [round(rows.get(f"{letter}{n}", np.nan), 4) if f"{letter}{n}" in rows else None
                                     for n in range(1, 13)])
        pd.DataFrame(sheet).to_excel(self.tmp / "reading.xlsx", header=False, index=False)
        pd.DataFrame(plate_map).to_csv(self.tmp / "plate-map.csv", index=False)
        return {"reading": str(self.tmp / "reading.xlsx"), "plate_map": str(self.tmp / "plate-map.csv")}

    def test_concentrations(self):
        asked = []
        r = run_pipeline(self.pipeline("elisa.md"), self.make_plate(), {}, self.tmp / "results",
                         ask=lambda q, show: asked.append((q, show)) or True)
        self.assertEqual(asked, [("Does the curve look right?", "curve")])
        curve = r.named["curve"].df.iloc[0]
        self.assertGreater(curve["r_squared"], 0.999)
        self.assertAlmostEqual(curve["c"], self.C, delta=self.C * 0.02)
        by = r.table.df.set_index("sample")
        self.assertAlmostEqual(by.loc["S1", "concentration"], 75, delta=75 * 0.02)
        self.assertAlmostEqual(by.loc["S2", "concentration"], 320, delta=320 * 0.02)
        flagged = by["flag"].fillna("")
        self.assertIn("outside the standards' range", flagged["S3"])
        self.assertEqual(flagged["S1"], "")
        self.assertEqual(set(by.index), set(self.SAMPLES))   # no row for wells without a sample
        self.assertTrue((r.folder / "concentrations.xlsx").exists())
        if HAVE.get("matplotlib", importlib.util.find_spec("matplotlib") is not None):
            self.assertTrue((r.folder / "standard-curve.png").exists())

    def test_read_off_needs_a_curve(self):
        p = self.pipeline("elisa.md", {"curve: $curve": "curve: $units"})
        with self.assertRaisesRegex(RunError, "curve: should be a result"):
            run_pipeline(p, self.make_plate(), {}, self.tmp / "results", ask=lambda q, s: True)


@needs_images
class WoundHealing(Base):
    SIZE = (240, 320)
    GAPS = {"A1": [140, 100, 60], "A2": [140, 130, 120]}   # gap width in px at each time

    def make_images(self):
        import tifffile
        folder = self.tmp / "images"
        folder.mkdir()
        h, w = self.SIZE
        for well, widths in self.GAPS.items():
            for t, width in enumerate(widths):
                cells = 0.5 + 0.25 * self.rng.standard_normal((h, w))
                image = np.clip(cells, 0, 1)
                top = (h - width) // 2
                image[top:top + width] = 0.5 + 0.01 * self.rng.standard_normal((width, w))
                tifffile.imwrite(folder / f"{well[0]}0{well[1]}_t{t}.tif", (image * 65535).astype("uint16"))
        pd.DataFrame({"well": ["A1", "A2"], "treatment": ["control", "drug"]}).to_csv(self.tmp / "map.csv", index=False)
        return {"images": str(folder), "plate_map": str(self.tmp / "map.csv"), "interval": "30 min"}

    def test_gap_and_speed(self):
        r = run_pipeline(self.pipeline("wound-healing.md"), self.make_images(), {}, self.tmp / "results")
        gaps = r.named["gap_area"].df.sort_values(["well", "time_point"])
        h, w = self.SIZE
        for (well, widths) in self.GAPS.items():
            got = gaps[gaps["well"] == f"{well[0]}0{well[1]}"]["gap_area"].to_numpy()   # files say A01
            for want, area in zip(widths, got):
                self.assertAlmostEqual(area, want * w, delta=want * w * 0.12)
        self.assertEqual(str(r.named["gap_area"].units["gap_area"]), "image_pixel ** 2")
        speed = r.table.df.set_index("treatment")["closing_speed"]
        self.assertGreater(speed["control"], 2 * speed["drug"])
        self.assertEqual(f"{r.table.units['closing_speed']:~P}", "1/min")
        chart = json.loads((r.folder / "chart-1.vl.json").read_text())
        self.assertEqual(len(chart["data"]["values"]), 6)             # gap_left for every image
        self.assertTrue((r.folder / "gaps.xlsx").exists() and (r.folder / "closing-speed.xlsx").exists())


@needs_images
class Colonies(Base):
    COUNTS = {1: 12, 2: 30, 3: 4}

    def plate(self, n_colonies, touching=False):
        from PIL import Image
        h = w = 640
        yy, xx = np.mgrid[:h, :w]
        cy, cx, r = 320, 316, 290                       # 90 mm across = 580 px
        image = np.full((h, w), 0.15)
        dish = (yy - cy) ** 2 + (xx - cx) ** 2 < r ** 2
        image[dish] = 0.75 + 0.05 * (xx[dish] - cx) / r  # a slight slope across the agar
        ring = np.abs(np.hypot(yy - cy, xx - cx) - r) < 3
        image[ring] = 0.95
        placed = []
        while len(placed) < n_colonies:
            y, x = self.rng.uniform(-0.75, 0.75, 2) * r + (cy, cx)
            if all(np.hypot(y - py, x - px) > 22 for py, px in placed):
                placed.append((y, x))
        if touching:
            placed.append((placed[0][0], placed[0][1] + 11))
        for y, x in placed:
            image[(yy - y) ** 2 + (xx - x) ** 2 < 6 ** 2] = 0.4    # colonies, 12 px = about 1.9 mm
        for _ in range(15):                                         # specks of one pixel
            y, x = (self.rng.uniform(-0.7, 0.7, 2) * r + (cy, cx)).astype(int)
            image[y, x] = 0.4
        image = np.clip(image + 0.01 * self.rng.standard_normal(image.shape), 0, 1)
        rgb = np.stack([image * 0.95, image * 0.9, image * 0.7], axis=2)
        return Image.fromarray((rgb * 255).astype("uint8"))

    def test_counts(self):
        photos = self.tmp / "photos"
        photos.mkdir()
        for plate, n in self.COUNTS.items():
            self.plate(n, touching=plate == 1).save(photos / f"plate{plate:02d}.jpg", quality=92)
        pd.DataFrame({"plate": [1, 2, 3], "strain": ["A", "A", "B"], "dilution": [1e4, 1e4, 1e3]}
                     ).to_csv(self.tmp / "sheet.csv", index=False)
        r = run_pipeline(self.pipeline("colonies.md"), {"photos": str(photos), "sample_sheet": str(self.tmp / "sheet.csv")},
                         {}, self.tmp / "results")
        counts = pd.read_excel(r.folder / "colonies.xlsx").set_index("plate")["colonies"]
        self.assertEqual(counts[1], 13)          # 12 and a touching pair split in two
        self.assertEqual(counts[2], 30)
        self.assertEqual(counts[3], 4)
        cfu = r.table.df.set_index("strain")["cfu_per_ml"]
        self.assertAlmostEqual(cfu["A"], (13 + 30) / 2 * 1e4 / 0.1)
        pictures = list(pd.read_excel(r.folder / "colonies.xlsx")["circled"])
        self.assertEqual(len(set(pictures)), 3)          # a picture of each plate, none overwritten
        self.assertTrue(all(Path(f).exists() for f in pictures))


@needs_photos
class Photos(Base):
    def photo(self, path, tilt=0.0, stars=None, taken="2026:11:12 12:43:20"):
        from PIL import Image
        from skimage import transform
        h, w = 400, 600
        image = np.full((h, w, 3), 0.35)
        for x in range(30, w, 60):
            image[:, x:x + 4] = 0.9                      # upright lines, like a building's edges
        image = transform.rotate(image, tilt, mode="edge")
        im = Image.fromarray((image * 255).astype("uint8"))
        exif = Image.Exif()
        exif.get_ifd(0x8769)[0x9003] = taken
        im.save(path, exif=exif, quality=95)
        if stars is not None:
            path.with_suffix(".xmp").write_text(
                f'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description xmp:Rating="{stars}"/></rdf:RDF></x:xmpmeta>')

    def test_photos_for_the_web(self):
        folder = self.tmp / "photos"
        folder.mkdir()
        self.photo(folder / "P1.jpg", tilt=2.0, stars=4)
        self.photo(folder / "P2.jpg", stars=1)
        self.photo(folder / "P3.jpg", tilt=-1.5, stars=5, taken="2026:11:13 09:00:00")
        p = self.pipeline("photos-for-the-web.md", {
            "  format: orf\n": "  format: [jpg]\n",
            "```step\naction: develop-raw\ncolours: camera\n```\n": "",
        })
        r = run_pipeline(p, {"photos": str(folder), "web_size": "300 px", "watermark": "© Test"}, {}, self.tmp / "results")
        self.assertEqual(sorted(r.table.df["file_name"]), ["P1.jpg", "P3.jpg"])    # P2 has one star
        tilts = r.table.df.set_index("file_name")["tilt"]
        self.assertAlmostEqual(abs(tilts["P1.jpg"]), 2.0, delta=0.3)
        self.assertAlmostEqual(abs(tilts["P3.jpg"]), 1.5, delta=0.3)
        self.assertLess(tilts["P1.jpg"] * tilts["P3.jpg"], 0)                     # opposite ways
        saved = sorted(f.relative_to(r.folder).as_posix() for f in (r.folder / "web").iterdir())
        self.assertEqual(saved, ["web/2026-11-12_001.jpg", "web/2026-11-13_002.jpg"])
        from PIL import Image
        with Image.open(r.folder / saved[0]) as im:
            self.assertEqual(max(im.size), 300)
        left = pd.read_csv(r.folder / "left-out.csv")
        self.assertEqual(list(left["file_name"]), ["P2.jpg"])

    def test_straightening_makes_lines_upright(self):
        from steposaurus.actions import Item
        from steposaurus.actions.images import read_image
        from steposaurus.actions.photos import straighten
        self.photo(self.tmp / "t.jpg", tilt=2.5)
        out = straighten(Item(self.tmp / "t.jpg", {}, self.tmp / "out", 1), {"largest_tilt": 3.0})
        image, _ = read_image(out["file"])
        columns = image[..., 0].mean(axis=0)
        self.assertGreater(columns.max() - np.median(columns), 0.25)    # sharp upright lines again

    @unittest.skipUnless(HAVE["rawpy"] and Path("/data/photos/2026/PB120803.ORF").exists(),
                         "only on the computer with the OM-5 II raw photos")
    def test_develop_a_real_raw(self):
        from steposaurus.actions import Item
        from steposaurus.actions.photos import develop_raw
        from steposaurus.details import read as details
        raw = Path("/data/photos/2026/PB120803.ORF")
        self.assertEqual(str(details(raw)["date_taken"]), "2026-11-12 12:43:20")
        out = develop_raw(Item(raw, {}, self.tmp / "out", 1), {"colours": "camera"})
        import tifffile
        image = tifffile.imread(out["file"])
        self.assertEqual(image.dtype, np.uint16)
        self.assertEqual(image.shape[2], 3)


if __name__ == "__main__":
    unittest.main()
