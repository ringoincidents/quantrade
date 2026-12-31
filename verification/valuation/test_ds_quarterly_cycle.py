import unittest
from dataclasses import replace
from ds_quarterly_cycle import reference,validate,evaluate
from method_gate import digest
NOW="2026-11-29T10:00:00+09:00"
def run():return evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT")
class Tests(unittest.TestCase):
    def test_history(self):
        b=run()["report"];self.assertEqual(len(b["quarterly"]),15);self.assertEqual(len(b["rolling_four_quarters"]),12)
        self.assertEqual(b["calendar_years"]["2023"]["ebit_trillion"],"-14.870000")
        self.assertEqual(b["calendar_years"]["2024"]["ebit_trillion"],"15.120000")
        self.assertEqual(b["calendar_years"]["2025"]["ebit_trillion"],"24.900000")
    def test_ttm(self):
        b=run()["report"];r=b["latest_ttm"]
        self.assertEqual(r["end"],"2026Q3")
        self.assertEqual(r["revenue_trillion"],"400.300000")
        self.assertEqual(r["ebit_trillion"],"265.800000")
        self.assertEqual(r["margin_pct"],"66.400200")
        self.assertTrue(b["latest_ttm_margin_above_reference_range"])
    def test_scope(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"SEGMENT_SCOPE"):validate((replace(a[0],scope="DS_INCLUDING_SDC"),*a[1:]),NOW)
    def test_gap(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"QUARTER_COVERAGE"):validate((a[1],a[1],*a[2:]),NOW)
    def test_publication(self):
        with self.assertRaisesRegex(ValueError,"PUBLICATION_TIME"):validate(reference(),"2026-10-29T12:00:00+09:00")
    def test_tamper(self):
        a=reference()
        with self.assertRaisesRegex(ValueError,"REFERENCE_CHANGED"):evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT",rows=(replace(a[0],revenue="100"),*a[1:]))
    def test_forecast_distinction(self):
        b=run()["report"]
        self.assertEqual(len(b["missing_independent_series"]),6)
        self.assertIn("forward_guidance",b["management_commentary"][-1])
        for k in ("independent_industry_cycle_verified","structural_break_validated","peak_timing_predicted","valuation_target_approved","trade_authorized"):self.assertFalse(b[k])
        self.assertIsNone(b["normalized_ebit_approved"])
    def test_no_live(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):evaluate(as_of=NOW,scope="LIVE")
    def test_reproducible(self):
        r=run();self.assertEqual(r,run());self.assertEqual(r["sha256"],digest(r["report"]))
if __name__=="__main__":unittest.main()
