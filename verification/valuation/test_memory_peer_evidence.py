import unittest
from dataclasses import replace
from memory_peer_evidence import evaluate,flows,pair,validate
from method_gate import time,digest
NOW="2026-11-29T11:00:00+09:00"
def run():return evaluate(as_of=NOW,scope="DATED_PUBLIC_REFERENCE_AUDIT")
class Tests(unittest.TestCase):
    def test_margins(self):
        b=run()["report"]
        self.assertEqual([r["margin_pct"] for r in b["quarterly_profitability"]],["72.399728","79.657251","80.678235"])
        self.assertTrue(b["observed_high_margin_across_three"])
    def test_capex(self):
        sk,mu=run()["report"]["within_issuer_capex"]
        self.assertEqual(sk["ppe_cash_change_pct"],"98.095275")
        self.assertEqual(mu["ppe_cash_change_pct"],"93.681024")
        self.assertEqual(sk["current"]["ppe_cash_to_revenue_pct"],"13.106665")
        self.assertEqual(mu["current"]["ppe_cash_to_revenue_pct"],"23.059134")
        self.assertEqual(mu["current"]["days"],371)
        self.assertEqual(mu["prior"]["days"],364)
    def test_inventory(self):
        sk,mu=run()["report"]["inventory"]
        self.assertIsNone(sk["prior_end_inventory_days_proxy"])
        self.assertEqual(sk["change_pct"],"35.455551")
        self.assertEqual(mu["current_end_inventory_days_proxy"],"149.821367")
        self.assertEqual(mu["prior_end_inventory_days_proxy"],"135.135303")
    def test_pair_identity(self):
        a,b,c,d=flows()
        with self.assertRaisesRegex(ValueError,"PAIR_IDENTITY"):pair(a,c,time(NOW))
    def test_scope_mismatch(self):
        a=flows()[0]
        with self.assertRaisesRegex(ValueError,"FLOW_SCOPE"):validate(replace(a,scope="SEGMENT"),time(NOW))
    def test_future(self):
        a=flows()[0]
        with self.assertRaisesRegex(ValueError,"PUBLICATION_TIME"):validate(a,time("2026-10-01T00:00:00Z"))
    def test_duration(self):
        a,b,_,_=flows()
        with self.assertRaisesRegex(ValueError,"PAIR_DURATION"):pair(a,replace(b,end="2026-10-10"),time(NOW))
    def test_bad_currency(self):
        a=flows()[0]
        with self.assertRaisesRegex(ValueError,"FLOW_IDENTITY"):validate(replace(a,currency="USD"),time(NOW))
    def test_forecast_no_promotion(self):
        b=run()["report"]
        self.assertEqual(len(b["external_forecasts"]),4)
        self.assertTrue(all("FORECAST" in x["kind"] for x in b["external_forecasts"]))
        for k in ("industry_peak_verified","supply_capacity_verified","forecast_validated","cross_currency_totals_computed","valuation_peer_universe_approved","trade_authorized","high_margin_cutoff_validated"):self.assertFalse(b[k])
    def test_live(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):evaluate(as_of=NOW,scope="LIVE")
    def test_reference_time(self):
        with self.assertRaisesRegex(ValueError,"REFERENCE_OBSERVED_LATER"):evaluate(as_of="2026-11-28T00:00:00Z",scope="DATED_PUBLIC_REFERENCE_AUDIT")
    def test_digest(self):
        r=run();self.assertEqual(r,run());self.assertEqual(r["sha256"],digest(r["report"]))
if __name__=="__main__":unittest.main()
