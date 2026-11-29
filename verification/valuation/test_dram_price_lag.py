import unittest
from decimal import Decimal
from dram_price_lag import evaluate,monthly,pearson
from method_gate import digest
NOW="2026-11-29T11:00:00+09:00"
def run():return evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT")
class Tests(unittest.TestCase):
    def test_months(self):
        a=monthly()
        self.assertEqual(len(a),65)
        self.assertEqual(a[0],{"month":"2021-01","level":"86.81"})
        self.assertEqual(a[-1],{"month":"2026-05","level":"106.89"})
    def test_quarter_mean(self):
        b=run()["report"]
        self.assertEqual(len(b["quarterly_means"]),21)
        self.assertEqual(b["quarterly_means"]["2026Q1"],"95.483333")
        self.assertNotIn("2026Q2",b["quarterly_means"])
    def test_equal_targets(self):
        b=run()["report"];a=b["observations"]
        self.assertEqual(len(a),10)
        self.assertEqual(a[0]["target"],"2023Q4")
        self.assertEqual(a[-1]["target"],"2026Q1")
        self.assertTrue(all(v["n"]==10 for v in b["metrics"].values()))
        self.assertEqual(sum(b["actual_direction_counts"].values()),10)
    def test_baseline(self):
        b=run()["report"]
        self.assertEqual(b["metrics"]["ALWAYS_UP"]["hits"],b["actual_direction_counts"]["up"])
        self.assertIsNone(b["metrics"]["ALWAYS_UP"]["pearson_r"])
    def test_pearson(self):
        self.assertEqual(pearson(list(map(Decimal,[1,2,3])),list(map(Decimal,[3,2,1]))),Decimal(-1))
        self.assertIsNone(pearson(list(map(Decimal,[1,1,1])),list(map(Decimal,[3,2,1]))))
    def test_vintage(self):
        with self.assertRaisesRegex(ValueError,"VINTAGE_UNAVAILABLE"):evaluate(as_of="2025-01-01T00:00:00Z",scope="DATED_PUBLIC_REFERENCE_AUDIT")
    def test_no_live(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):evaluate(as_of=NOW,scope="LIVE")
    def test_no_promotion(self):
        b=run()["report"]
        for k in ("first_release_vintages_verified","point_in_time_backtest","rules_blind_preregistered","source_rights_verified","prospective_validation_completed","valuation_target_approved","trade_authorized"):self.assertFalse(b[k])
        self.assertIsNone(b["selected_signal"])
        self.assertEqual(len(b["blocked_tests"]),4)
    def test_digest(self):
        r=run();self.assertEqual(r,run());self.assertEqual(r["sha256"],digest(r["report"]))
if __name__=="__main__":unittest.main()
