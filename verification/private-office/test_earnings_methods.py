from copy import deepcopy
import json
from pathlib import Path
import unittest

from earnings_methods import benchmarks, driver_estimate


class NormalizationMethodTests(unittest.TestCase):
    def setUp(self):
        case = json.loads((Path(__file__).resolve().parents[2] / "research/valuation-inputs/samsung.json").read_text())
        self.rows = case["annual"]
        self.kw = dict(issuer=case["issuer"], currency="KRW", unit="MILLION_MAJOR", as_of=case["as_of"])

    def test_actual_filed_diagnostics(self):
        result = benchmarks(self.rows, **self.kw)
        self.assertEqual(result["windows"]["5"]["median"], "39243791")
        self.assertEqual(result["windows"]["10"]["median"], "36432577")
        self.assertEqual(result["windows"]["3"]["median"], "33621363")
        self.assertIsNone(result["adopted_normal_earnings"])
        with self.assertRaisesRegex(ValueError, "NO_AFTER_TAX"):
            benchmarks(self.rows, adjusted=True, **self.kw)

    def test_window_gaps_future_duplicate_and_units(self):
        for rows in (self.rows[:3] + self.rows[4:], self.rows + self.rows[-1:],
                     [dict(self.rows[-1], currency="USD")], [dict(self.rows[-1], unit="MAJOR")],
                     [dict(self.rows[-1], available_date=self.kw["as_of"])]):
            with self.assertRaises(ValueError):
                benchmarks(rows, **self.kw)
        self.assertEqual(benchmarks(self.rows[-3:], **self.kw)["windows"]["5"]["state"], "INSUFFICIENT_HISTORY")

    def test_large_gain_loss_adjustment_and_trim(self):
        rows = deepcopy(self.rows[-5:])
        for i, row in enumerate(rows):
            effect = 1000 if i == 0 else -1000 if i == 4 else 0
            row.update(unit="MAJOR", profit=str(-50 + effect), adjustment_review=dict(
                available_date=self.rows[-1]["available_date"], source_ref="review",
                items=[dict(item_id="disposal", source_ref="note", basis="AFTER_TAX_PARENT_ATTRIBUTED",
                            signed_effect_krw=str(effect), cash_character="NONCASH", recurrence="NONRECURRING")]))
        kw = dict(self.kw, unit="MAJOR")
        result = benchmarks(rows, **kw, adjusted=True)["windows"]["5"]
        self.assertEqual((result["median"], result["mean"], result["trimmed_mean"]), ("-50", "-50", "-50"))
        driver = dict(rows=rows, issuer=kw["issuer"], currency="KRW", unit="MAJOR",
                      available_date=rows[-1]["available_date"], source_ref="assessment", cycle_start_ref="start",
                      cycle_end_ref="end", industry_indicators_ref="capacity", structural_comparability_ref="history")
        self.assertEqual(driver_estimate("FULL_CYCLE", industry="ENERGY", driver=driver,
                                         as_of=kw["as_of"])["estimate"], "-50")
        rows[1]["adjustment_review"]["items"][0]["recurrence"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            benchmarks(rows, **kw, adjusted=True)

    def test_sector_methods_and_basis(self):
        d = dict(source_ref="scenario", available_date="2026-01-01", unit="MAJOR", currency="KRW",
                 structural_comparability_ref="same scope and purchasing power review", revenue="1000",
                 sales_to_invested_capital="2", normalized_roic_pct="12", normalized_ebit_margin_pct="10",
                 operating_tax_pct="25", after_tax_nonoperating_net_of_financing="-5", nci_income="10",
                 parent_common_equity="300", normalized_roe_pct="10")
        def run(method, sector):
            return driver_estimate(method, industry=sector, driver=d, as_of=self.kw["as_of"])["estimate"]
        self.assertEqual(run("ROIC", "SOFTWARE"), "45")
        self.assertEqual(run("OPERATING_MARGIN", "MANUFACTURING"), "60.00")
        self.assertEqual(run("RETURN_ON_EQUITY", "BANK"), "30")
        for sector in ("BANK", "INSURANCE"):
            with self.assertRaises(ValueError):
                run("ROIC", sector)
