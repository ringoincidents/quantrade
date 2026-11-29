import unittest
from dataclasses import replace
from micron_capacity_pipeline import reference,validate,evaluate
from method_gate import digest
NOW="2026-11-29T11:00:00+09:00"
def run():return evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT")
class Tests(unittest.TestCase):
    def test_reference(self):
        b=run()["report"];self.assertEqual(len(b["annual"]),6)
        self.assertEqual(b["annual"][-1]["days"],371)
        self.assertEqual(b["annual"][-1]["cash_ppe"],30712)
        self.assertEqual(b["annual"][-1]["construction"],11424)
        self.assertEqual(b["annual"][-1]["ending_inventory_days_proxy"],"149.821367")
    def test_targets(self):
        b=run()["report"];self.assertEqual([x["target_fy"] for x in b["one_year_lag_samples"]],[2023,2024,2025,2026])
        self.assertTrue(all(v["n"]==4 for v in b["lag_diagnostics"].values()))
    def test_period(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"FY_LENGTH"):validate((*a[:-1],replace(a[-1],end="2026-09-04")))
    def test_order(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"YEAR_COVERAGE"):validate(tuple(reversed(a)))
    def test_amount(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"AMOUNT_DOMAIN"):validate((*a[:-1],replace(a[-1],inventory=0)))
    def test_flags(self):
        b=run()["report"]
        self.assertIn("2023_INVENTORY_NRV_WRITEDOWN_1831_USD_MILLION",b["accounting_flags"])
        for k in ("physical_capacity_observed","price_series_fiscal_aligned","capacity_activation_lag_identified","point_in_time_backtest","causality_verified","forecast_validated","trade_authorized"):self.assertFalse(b[k])
        self.assertIsNone(b["selected_signal"])
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):evaluate(as_of=NOW,scope="LIVE")
    def test_time(self):
        with self.assertRaisesRegex(ValueError,"REFERENCE_OBSERVED_LATER"):evaluate(as_of="2025-11-29T00:00:00Z",scope="DATED_PUBLIC_REFERENCE_AUDIT")
    def test_repeatability(self):
        r=run();self.assertEqual(r,run());self.assertEqual(r["sha256"],digest(r["report"]))
if __name__=="__main__":unittest.main()
