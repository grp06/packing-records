"""Controls for the geometry, threshold and clock. No numerical packages needed."""

import copy
import unittest
from fractions import Fraction

from lab import integer_check, neighbor_search, spin_check
from lab.base import strict
from run import ROOT, check, read


class Controls(unittest.TestCase):
    def test_single_l(self):
        layout = dict(m=0, rotation="0", count=1, d=2, pieces=[[0, 0, 1, 1, "0"]])
        self.assertEqual(check(layout)[0], Fraction(5, 2))

    def test_reject_overlap(self):
        layout = read(ROOT / "layouts/46.json")
        layout["pieces"][1] = copy.copy(layout["pieces"][0])
        for verifier in (spin_check.verify, integer_check.radii):
            with self.assertRaises(ValueError):
                verifier(layout)

    def test_touch_vs_one_unit_overlap(self):
        layout = dict(
            m=0,
            rotation="0",
            count=2,
            d=10**20,
            pieces=[[0, 0, 1, 1, "0"], [2 * 10**20, 0, 1, 1, "0"]],
        )
        check(layout)
        layout["pieces"][1][0] -= 1
        for verifier in (spin_check.verify, integer_check.radii):
            with self.assertRaises(ValueError):
                verifier(layout)

    def test_tight_bound(self):
        for n in (25, 40, 46):
            sq, upper = check(read(ROOT / f"layouts/{n}.json"))
            self.assertLess((Fraction(upper) - Fraction(1, 10**12)) ** 2, sq)
            self.assertGreaterEqual(Fraction(upper) ** 2, sq)

    def test_data(self):
        for bad in ('{"n":3,"n":4}', "[NaN]", "[Infinity]"):
            with self.assertRaises(ValueError):
                strict(bad)

    def test_budget(self):
        trials = {"a": {"ns": 3}, "b": {"ns": 5}, "c": {"ns": 1}}
        self.assertEqual(
            neighbor_search.inside(list(trials), trials, 10, 2), ["a", "b"]
        )
        self.assertEqual(neighbor_search.inside(list(trials), trials, 9, 2), ["a"])
        self.assertEqual(neighbor_search.inside(list(trials), trials, 2, 2), [])

    def test_circle_threshold(self):
        u = neighbor_search.UNIT
        points = [[-u // 4, 0], [u // 4, 0]]
        row = dict(height=10, points=points, bar="1/4")
        self.assertTrue(neighbor_search.fits(row, points, u // 4))
        self.assertFalse(neighbor_search.fits(row, points, u // 4 + 1))
        self.assertEqual(neighbor_search.threshold(row), u // 4 + 10**6 + 1)
