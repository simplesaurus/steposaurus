"""Formulas, units and the table steps, using the five test pipelines' cases."""

import math
import unittest

import numpy as np

from steposaurus import formula as fm
from steposaurus.table import Table, calculate, filter_rows, summarise
from steposaurus.units import Quantity, quantity, show, unit


def colonies():
    t = Table.from_records([
        {"plate": 1, "strain": "A", "colonies": 120, "dilution": 1000},
        {"plate": 2, "strain": "A", "colonies": 140, "dilution": 1000},
        {"plate": 3, "strain": "B", "colonies": 350, "dilution": 1000},
        {"plate": 4, "strain": "B", "colonies": 80, "dilution": 10000},
    ])
    return t, {"volume_plated": quantity(0.1, "mL")}


class Formulas(unittest.TestCase):
    def test_reads_names_inputs_and_functions(self):
        f = fm.parse("gap_left = gap_area / first(gap_area) * $scale", assignment=True)
        self.assertEqual(f.target, "gap_left")
        self.assertEqual(f.columns, {"gap_area"})
        self.assertEqual(f.refs, {"scale"})
        self.assertEqual(f.aggregates, {"first"})

    def test_dollar_inside_text_is_text(self):
        f = fm.parse('label == "costs $5"', assignment=False)
        self.assertEqual(f.refs, set())

    def test_refuses_anything_but_arithmetic(self):
        for bad in ["__import__('os').system('x')", "colonies.__class__", "[1, 2]", "lambda: 1",
                    "open('x')", "x if y else z", "colonies[0]", "a = b = c", "f'{x}'"]:
            with self.assertRaises(fm.FormulaError, msg=bad):
                fm.parse(bad)

    def test_at_sign_gets_a_hint(self):
        with self.assertRaisesRegex(fm.FormulaError, r"\$"):
            fm.parse("x = a * @b")

    def test_assignment_rules(self):
        with self.assertRaisesRegex(fm.FormulaError, "name for the result"):
            fm.parse("colonies * 2", assignment=True)
        with self.assertRaisesRegex(fm.FormulaError, "is a test"):
            fm.parse("x = colonies > 2", assignment=False)

    def test_huge_power_refused(self):
        f = fm.parse("y = x ** 1000")
        with self.assertRaisesRegex(fm.FormulaError, "64"):
            fm.evaluate(f, {"x": Quantity(np.array([2.0]), "")}, {})


class Units(unittest.TestCase):
    def test_lab_spellings(self):
        self.assertEqual(show(unit("uL")), "μL")
        self.assertEqual(show(unit("µm²")), "μm²")
        self.assertEqual(show(unit("px")), "px")
        self.assertEqual(quantity("0.3 mm").to("µm").magnitude, 300)

    def test_pixels_are_not_lengths(self):
        with self.assertRaises(Exception):
            quantity("2048 px").to("mm")

    def test_ml_and_ul_combine_ml_and_mm_dont(self):
        cols = {"a": Quantity(np.array([1.0]), "mL"), "b": Quantity(np.array([500.0]), "uL"),
                "c": Quantity(np.array([1.0]), "mm")}
        self.assertAlmostEqual(float(fm.evaluate(fm.parse("x = a + b"), cols, {}).to("mL").magnitude[0]), 1.5)
        with self.assertRaisesRegex(fm.FormulaError, "can't add mL and mm"):
            fm.evaluate(fm.parse("x = a + c"), cols, {})

    def test_log_needs_a_plain_number(self):
        with self.assertRaisesRegex(fm.FormulaError, "plain number"):
            fm.evaluate(fm.parse("y = log(a)"), {"a": Quantity(np.array([2.0]), "mL")}, {})


class Steps(unittest.TestCase):
    def test_colony_pipeline(self):
        t, refs = colonies()
        t = filter_rows(t, "skip", "colonies > 300", "too many colonies to count reliably", refs, step="skip")
        self.assertEqual(len(t.df), 3)
        self.assertEqual(t.left_out[0]["row"]["plate"], 3)
        self.assertEqual(t.left_out[0]["reason"], "too many colonies to count reliably")

        t = calculate(t, "cfu_per_ml = colonies * dilution / $volume_plated", refs)
        self.assertEqual(show(t.units["cfu_per_ml"]), "1/mL")
        self.assertEqual(list(t.df["cfu_per_ml"]), [1_200_000.0, 1_400_000.0, 8_000_000.0])

        s = summarise(t, "cfu_per_ml = mean(cfu_per_ml)", refs, for_each="strain")
        self.assertEqual(list(s.df["strain"]), ["A", "B"])
        self.assertEqual(list(s.df["cfu_per_ml"]), [1_300_000.0, 8_000_000.0])
        self.assertEqual(show(s.units["cfu_per_ml"]), "1/mL")
        self.assertEqual(len(s.left_out), 1)  # still listed after summarising

    def test_volume_in_microlitres_gives_the_same_answer(self):
        t, _ = colonies()
        t = calculate(t, "cfu_per_ml = colonies * dilution / $volume_plated", {"volume_plated": quantity("100 µL")})
        cfu = Quantity(t.df["cfu_per_ml"].to_numpy(), t.units["cfu_per_ml"]).to("1/mL").magnitude
        self.assertAlmostEqual(cfu[0], 1_200_000.0)

    def test_wound_healing_first_within_each_well_in_time_order(self):
        t = Table.from_records([
            {"well": "B03", "time_point": 2, "gap_area": 50.0},
            {"well": "B03", "time_point": 0, "gap_area": 100.0},
            {"well": "B04", "time_point": 0, "gap_area": 80.0},
            {"well": "B04", "time_point": 1, "gap_area": 20.0},
        ], units={"gap_area": unit("µm²")})
        t = calculate(t, ["time = time_point * $interval", "gap_left = gap_area / first(gap_area)"],
                      {"interval": quantity("30 min")}, for_each="well", order_by="time")
        self.assertEqual(list(t.df["gap_left"]), [0.5, 1.0, 1.0, 0.25])
        self.assertEqual(show(t.units["time"]), "min")
        self.assertEqual(t.units["gap_left"], unit(""))

    def test_where_runs_on_some_rows_only(self):
        t = Table.from_records([{"label": "standard", "od": 1.0}, {"label": "sample", "od": 2.0}])
        t = calculate(t, "double = od * 2", {}, where='label == "standard"')
        self.assertEqual(t.df["double"].iloc[0], 2.0)
        self.assertTrue(math.isnan(t.df["double"].iloc[1]))

    def test_flag_keeps_rows_and_says_why(self):
        t = Table.from_records([{"c": 1.0}, {"c": 9.0}])
        t = filter_rows(t, "flag", "c > $curve.highest", "outside the standards' range", {"curve": {"highest": Quantity(5.0, "")}})
        self.assertEqual(list(t.df["flag"]), ["", "outside the standards' range"])

    def test_divide_by_zero_is_blank(self):
        t = Table.from_records([{"a": 1.0, "b": 0.0}])
        self.assertTrue(math.isnan(calculate(t, "c = a / b", {}).df["c"].iloc[0]))

    def test_summarise_needs_one_value_per_group(self):
        t, refs = colonies()
        with self.assertRaisesRegex(fm.FormulaError, "one value for each group"):
            summarise(t, "x = colonies * 2", refs, for_each="strain")

    def test_keep_only(self):
        t = Table.from_records([{"stars": 1}, {"stars": 4}])
        t = filter_rows(t, "keep-only", "stars >= $fewest_stars", "rated below the fewest stars", {"fewest_stars": quantity(3)})
        self.assertEqual(list(t.df["stars"]), [4])


if __name__ == "__main__":
    unittest.main()
