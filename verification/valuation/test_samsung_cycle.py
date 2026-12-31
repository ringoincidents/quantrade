import unittest
from samsung_cycle import evaluate,reference,quantile
from decimal import Decimal
from method_gate import digest
NOW="2026-11-29T10:00:00+09:00"
def run():return evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT")
class Tests(unittest.TestCase):
    def test_full_history(self):
        r=run()["report"];self.assertEqual([x["year"] for x in r["annual"]],list(range(2016,2026)))
        self.assertEqual(r["historical_margin_pct"]["median"],"14.418938")
        self.assertEqual(r["historical_margin_pct"]["max"],"24.158018")
    def test_ttm(self):
        r=run()["report"];self.assertEqual(r["ttm_margin_pct"],"46.132244")
        self.assertTrue(r["ttm_above_historical_max"])
    def test_sensitivity(self):
        r=run()["report"];self.assertEqual(r["constant_ttm_revenue_sensitivity_ebit_trillion"]["median"],"85.715324")
        self.assertFalse(r["sensitivity_is_forecast"])
    def test_common_years_and_cutoffs(self):
        r=run()["report"];rs=r["retrospective_annual_margin_diagnostic"]
        self.assertEqual([x["target_year"] for x in rs],list(range(2021,2026)))
        for x,p in zip(rs,reference()[4:9]):
            self.assertEqual(x["information_cutoff_eod_kst"][:10],p.published_date)
            self.assertEqual(set(x["predictions"]),set(r["mae_pp"]))
        self.assertEqual(rs[0]["predictions"]["LAST_YEAR"],"15.197838")
    def test_quantile(self):
        self.assertEqual(quantile([Decimal(1),Decimal(3)],Decimal(".25")),Decimal("1.5"))
    def test_no_approval(self):
        r=run()["report"]
        for k in ("rules_preregistered","holdout_validated","segment_history_available","current_cycle_peak_verified","valuation_target_approved","trade_authorized"):self.assertFalse(r[k])
        self.assertIsNone(r["model_selected"]);self.assertIsNone(r["normalized_ebit_approved"])
    def test_time(self):
        with self.assertRaisesRegex(ValueError,"REFERENCE_OBSERVED_LATER"):evaluate(as_of="2026-11-28T00:00:00Z",scope="DATED_PUBLIC_REFERENCE_AUDIT")
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):evaluate(as_of=NOW,scope="LIVE")
    def test_repeatable(self):
        a=run();self.assertEqual(a,run());self.assertEqual(a["sha256"],digest(a["report"]))
if __name__=="__main__":unittest.main()
