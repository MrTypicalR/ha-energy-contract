"""Tests for tariffs.py. They need no Home Assistant.

Run: python tests/test_tariffs.py
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest

_PATH = Path(__file__).resolve().parents[1] / "custom_components" / "energy_contract" / "tariffs.py"
_SPEC = importlib.util.spec_from_file_location("contract_tariffs", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
T = importlib.util.module_from_spec(_SPEC)
sys.modules["contract_tariffs"] = T
_SPEC.loader.exec_module(T)

CONTRACT = T.clean_sheet(
    {
        "valid_from": "2026-11-30",
        "name": "Contract",
        "electricity_normal": 0.30,
        "electricity_low": 0.32,
        "electricity_single": 0.31,
        "return_compensation": 0.15,
        "return_costs": 0.10,
        "netting": "on",
        "gas": 1.40,
        "electricity_delivery_day": 0.30,
        "electricity_grid_day": 1.30,
        "gas_grid_day": 0.50,
        "gas_delivery_month": 9.30,
        "tax_reduction_day": 1.70,
    }
)
GRID_2027 = T.clean_sheet({"valid_from": "2027-01-01", "name": "Grid 2027", "electricity_grid_day": 1.50, "gas_grid_day": "0,70", "netting": "off"})


class CleanTests(unittest.TestCase):
    def test_empty_fields_carry_on(self):
        sheet = T.clean_sheet({"valid_from": "2027-01-01", "gas": "", "electricity_low": None, "electricity_normal": "abc", "netting": "maybe", "x": 1})
        self.assertEqual(sheet, {"valid_from": "2027-01-01"})

    def test_comma_and_name(self):
        self.assertEqual(GRID_2027["gas_grid_day"], 0.70)
        self.assertEqual(GRID_2027["name"], "Grid 2027")

    def test_bad_date(self):
        self.assertEqual(T.clean_sheet({"valid_from": "2027-02-30"})["valid_from"], "")


class EffectiveTests(unittest.TestCase):
    def test_before_first_sheet(self):
        self.assertIsNone(T.effective([CONTRACT], "2026-11-29"))

    def test_merge(self):
        prices = T.effective([GRID_2027, CONTRACT], "2027-01-01")
        self.assertEqual(prices["electricity_grid_day"], 1.50)
        self.assertEqual(prices["gas_grid_day"], 0.70)
        self.assertEqual(prices["electricity_normal"], 0.30)
        self.assertEqual(prices["netting"], "off")
        self.assertEqual((prices["valid_from"], prices["name"]), ("2027-01-01", "Grid 2027"))
        self.assertEqual(T.effective([GRID_2027, CONTRACT], "2026-12-31")["electricity_grid_day"], 1.30)

    def test_same_day_in_order_added(self):
        a = T.clean_sheet({"valid_from": "2027-01-01", "gas": 1.0})
        b = T.clean_sheet({"valid_from": "2027-01-01", "gas": 2.0})
        self.assertEqual(T.effective([a, b], "2027-01-01")["gas"], 2.0)

    def test_next_change(self):
        self.assertEqual(T.next_change([CONTRACT, GRID_2027], "2026-12-15"), "2027-01-01")
        self.assertIsNone(T.next_change([CONTRACT, GRID_2027], "2027-01-01"))


class PriceTests(unittest.TestCase):
    def test_electricity(self):
        prices = T.effective([CONTRACT], "2026-12-15")
        self.assertEqual(T.electricity_price(prices, True), 0.32)
        self.assertEqual(T.electricity_price(prices, False), 0.30)
        self.assertEqual(T.electricity_price(prices, None), 0.31)
        self.assertIsNone(T.electricity_price(None, False))

    def test_electricity_fallbacks(self):
        single = T.clean_sheet({"valid_from": "2026-01-01", "electricity_single": 0.25})
        self.assertEqual(T.electricity_price(T.effective([single], "2026-02-01"), True), 0.25)
        normal = T.clean_sheet({"valid_from": "2026-01-01", "electricity_normal": 0.28})
        self.assertEqual(T.electricity_price(T.effective([normal], "2026-02-01"), None), 0.28)

    def test_return_with_and_without_netting(self):
        self.assertAlmostEqual(T.return_price(T.effective([CONTRACT], "2026-12-15"), True), 0.22)
        self.assertAlmostEqual(T.return_price(T.effective([CONTRACT, GRID_2027], "2027-01-02"), True), 0.05)
        self.assertIsNone(T.return_price(T.effective([T.clean_sheet({"valid_from": "2026-01-01"})], "2026-02-01"), False))


class FixedCostTests(unittest.TestCase):
    def test_per_day(self):
        # 0.30 + 1.30 + 0.50 - 1.70 + 9.30 / 31
        self.assertAlmostEqual(T.fixed_per_day(T.effective([CONTRACT], "2026-12-15"), "2026-12-15"), 0.7, places=6)
        # February 2027: 0.30 + 1.50 + 0.70 - 1.70 + 9.30 / 28
        self.assertAlmostEqual(T.fixed_per_day(T.effective([CONTRACT, GRID_2027], "2027-02-10"), "2027-02-10"), 0.8 + 9.30 / 28, places=6)
        self.assertIsNone(T.fixed_per_day(None, "2026-12-15"))

    def test_month_to_date_starts_with_first_sheet(self):
        # Only 30 November counts in November.
        self.assertAlmostEqual(T.fixed_month_to_date([CONTRACT], "2026-11-30"), round(0.4 + 9.30 / 30, 2))
        self.assertIsNone(T.fixed_month_to_date([CONTRACT], "2026-11-29"))

    def test_month_to_date_across_a_change(self):
        mid = T.clean_sheet({"valid_from": "2027-01-11", "electricity_grid_day": 2.50})
        sheets = [CONTRACT, GRID_2027, mid]
        expected = 10 * (0.8 + 9.30 / 31) + 5 * (1.8 + 9.30 / 31)
        self.assertAlmostEqual(T.fixed_month_to_date(sheets, "2027-01-15"), round(expected, 2))

    def test_gas_part_of_the_fixed_costs(self):
        day = "2026-12-15"
        prices = {"electricity_grid_day": 1.3, "tax_reduction_day": 1.7, "gas_grid_day": 0.5, "gas_delivery_month": 9.3}
        self.assertAlmostEqual(T.gas_fixed_per_day(prices, day), 0.8, places=6)
        self.assertAlmostEqual(T.fixed_per_day(prices, day), 0.4, places=6)
        self.assertEqual(T.gas_fixed_per_day({"electricity_grid_day": 1.3}, day), 0)
        self.assertIsNone(T.gas_fixed_per_day(None, day))
        sheet = T.clean_sheet({"valid_from": "2026-12-01", **prices})
        self.assertAlmostEqual(T.fixed_month_to_date([sheet], day, T.gas_fixed_per_day), 12.0)
        self.assertAlmostEqual(T.fixed_month_to_date([sheet], day), 6.0)
        self.assertIsNone(T.fixed_month_to_date([], day, T.gas_fixed_per_day))


if __name__ == "__main__":
    unittest.main(verbosity=1)
