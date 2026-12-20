"""Four pipelines from outside the first five, modelled on published lab
scripts: qPCR by ΔΔCt (rows compared with other rows), bacterial growth
curves from a plate reader's kinetic export (sliding-window growth rate),
fluorescence in nuclei, and field temperatures (dates, blanks, units).
They check the format and engine aren't fitted to the first five."""

import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from steposaurus.apps import load
from steposaurus.envs import has_all
from steposaurus.pipeline import read
from steposaurus.run import run_pipeline

HERE = Path(__file__).parent / "more"


class More(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rng = np.random.default_rng(1)

    def run_it(self, name, **inputs):
        p = read(HERE / name)
        r = run_pipeline(p, {k: str(v) for k, v in inputs.items()}, load([]), self.tmp / "out",
                         ask=lambda q, s: True)
        return Path(r.folder)

    def test_qpcr(self):
        rows = []
        for s, shift in [("untreated", 0), ("drugA", -2), ("drugB", 1)]:
            for g, base in [("GAPDH", 18), ("IL6", 27)]:
                for r in range(3):
                    rows.append({"well": f"A{len(rows) + 1}", "sample": s, "target": g,
                                 "ct": base + (shift if g != "GAPDH" else 0) + self.rng.normal(0, .05)})
        pd.DataFrame(rows).to_csv(self.tmp / "q.csv", index=False)
        out = pd.read_excel(self.run_it("qpcr.md", results=self.tmp / "q.csv") / "fold-change.xlsx")
        fold = out.set_index(["sample", "target"])["fold_change"]
        self.assertAlmostEqual(fold["drugA", "IL6"], 4, delta=0.4)
        self.assertAlmostEqual(fold["drugB", "IL6"], 0.5, delta=0.05)
        self.assertEqual(fold["untreated", "IL6"], 1)

    def test_growth_curves(self):
        t = np.arange(0, 16 * 60, 5)
        doubling = {"WT": 40, "dX": 60}
        strain = {"A1": "WT", "A2": "WT", "B1": "dX", "B2": "dX"}
        df = pd.DataFrame({"Time": [f"{m // 60}:{m % 60:02d}:00" for m in t], "T° 600": 37.0})
        for w, s in strain.items():
            r = np.log(2) / doubling[s]
            df[w] = 1.2 / (1 + (1.2 / 0.005 - 1) * np.exp(-r * t)) + self.rng.normal(0, 0.001, len(t))
        df.to_excel(self.tmp / "g.xlsx", index=False)
        pd.DataFrame({"well": list(strain), "strain": list(strain.values())}).to_csv(self.tmp / "m.csv", index=False)
        out = pd.read_excel(self.run_it("growth-curves.md", readings=self.tmp / "g.xlsx",
                                        plate_map=self.tmp / "m.csv") / "doubling-times.xlsx")
        got = dict(zip(out["strain"], out["doubling_time (min)"]))
        self.assertAlmostEqual(got["WT"], 40, delta=40 * 0.08)
        self.assertAlmostEqual(got["dX"], 60, delta=60 * 0.08)

    @unittest.skipUnless(has_all(["images"]), "needs --extra images")
    def test_nuclei(self):
        import tifffile
        folder = self.tmp / "img"
        folder.mkdir()
        treatment = {"A1": "control", "B1": "drug"}
        yy, xx = np.mgrid[:200, :200]
        for w, tr in treatment.items():
            blue, green = self.rng.normal(10, 2, (2, 200, 200))
            for cy, cx in [(40, 40), (40, 150), (150, 60), (120, 140)]:
                m = (yy - cy) ** 2 + (xx - cx) ** 2 < 100
                blue[m] += 120
                green[m] += 80 if tr == "drug" else 30
            tifffile.imwrite(folder / f"{w}.tif", np.stack([blue, green]).clip(0, 255).astype(np.uint8))
        pd.DataFrame({"well": list(treatment), "treatment": list(treatment.values())}).to_csv(self.tmp / "m.csv", index=False)
        out = pd.read_excel(self.run_it("nuclei.md", images=folder, plate_map=self.tmp / "m.csv") / "brightness.xlsx")
        b = dict(zip(out["treatment"], out["brightness"]))
        self.assertAlmostEqual(b["control"], 40 / 255, delta=0.02)
        self.assertAlmostEqual(b["drug"], 90 / 255, delta=0.02)
        self.assertEqual(list(out["nuclei"]), [4, 4])

    def test_field_temperatures(self):
        rows = []
        for st, base in [("Ridge", 50), ("Valley", 68)]:
            for d in pd.date_range("2026-06-01", "2026-07-31 18:00", freq="6h"):
                rows.append({"station": st, "date": d.strftime("%Y-%m-%d %H:%M"), "temp_f": base, "status": "ok"})
        rows[3]["status"] = "error"
        rows[3]["temp_f"] = 900
        rows[5]["temp_f"] = ""
        pd.DataFrame(rows).to_csv(self.tmp / "f.csv", index=False)
        folder = self.run_it("field-temperatures.md", logs=self.tmp / "f.csv")
        out = pd.read_excel(folder / "monthly.xlsx")
        self.assertEqual(len(out), 4)
        ridge_june = out[(out.station == "Ridge") & (out.month == 6)].iloc[0]
        self.assertAlmostEqual(ridge_june["mean_temp"], 10.0, places=6)     # 50 °F, the 900 left out
        self.assertEqual(ridge_june["readings"], 30 * 4 - 2)
        self.assertEqual(len(pd.read_csv(folder / "left-out.csv")), 2)


if __name__ == "__main__":
    unittest.main()
