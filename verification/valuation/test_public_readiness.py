import unittest
from dataclasses import replace
from public_readiness import flow_reference,ttm,run,KEYS
from method_gate import digest

ASOF="2026-11-29T09:00:00+09:00"
class Tests(unittest.TestCase):
    def test_ttm(self):
        r=ttm(flow_reference(),as_of=ASOF)
        self.assertEqual(r["revenue"],594463494)
        self.assertEqual(r["operating_income"],274239351)
        self.assertEqual(r["net_income"],213627616)
        self.assertEqual(r["operating_cash_flow"],272741768)
        self.assertEqual(r["cash_acquisition_capex"],71719301)
        self.assertEqual(r["cfo_less_cash_acquisition_capex"],201022467)
        self.assertEqual(r["parent_income"]+r["nci_income"],r["net_income"])
        self.assertNotIn("eps",r)
        self.assertNotIn("assets",r)
    def test_asof(self):
        with self.assertRaisesRegex(ValueError,"PUBLICATION_TIME"):ttm(flow_reference(),as_of="2026-11-16T12:00:00+09:00")
    def test_wrong_period(self):
        f=flow_reference()
        with self.assertRaisesRegex(ValueError,"PERIOD_ALIGNMENT"):ttm((f[0],replace(f[1],period_end="2025-06-30"),f[2]),as_of=ASOF)
    def test_wrong_scope(self):
        f=flow_reference()
        with self.assertRaisesRegex(ValueError,"SCOPE_OR_UNIT"):ttm((f[0],replace(f[1],scope="OFS"),f[2]),as_of=ASOF)
    def test_wrong_unit(self):
        f=flow_reference()
        with self.assertRaisesRegex(ValueError,"SCOPE_OR_UNIT"):ttm((f[0],replace(f[1],unit="KRW"),f[2]),as_of=ASOF)
    def test_attribution(self):
        f=flow_reference();v=list(f[2].values);v[KEYS.index("parent_income")]+=1
        with self.assertRaisesRegex(ValueError,"PROFIT_ATTRIBUTION"):ttm((f[0],f[1],replace(f[2],values=tuple(v))),as_of=ASOF)
    def test_capex_sign(self):
        f=flow_reference();v=list(f[2].values);v[-1]=-1
        with self.assertRaisesRegex(ValueError,"FLOW_SIGN"):ttm((f[0],f[1],replace(f[2],values=tuple(v))),as_of=ASOF)
    def test_no_backdated_web_reference(self):
        with self.assertRaisesRegex(ValueError,"REFERENCE_OBSERVED_LATER"):run(scope="DATED_PUBLIC_REFERENCE_AUDIT",as_of="2026-11-25T23:59:59+09:00")
    def test_share_class(self):
        b=run(scope="DATED_PUBLIC_REFERENCE_AUDIT",as_of=ASOF)["report"]["shares_2026_09_30"]
        self.assertEqual(b["common_excluding_treasury"],5718607814)
        self.assertEqual(b["preferred_excluding_treasury"],802371203)
        self.assertIsNone(b["current_diluted_share_count"])
        self.assertTrue(all(not e["event_coverage_complete"] for e in b["known_events"]))
    def test_market_sources_blocked(self):
        b=run(scope="DATED_PUBLIC_REFERENCE_AUDIT",as_of=ASOF)["report"]
        self.assertNotEqual(*[r["value"] for r in b["quotes"]["common_candidates_krw"]])
        self.assertIsNone(b["quotes"]["selected_common"]);self.assertIsNone(b["quotes"]["selected_preferred"])
        self.assertIsNone(b["risk_free"]["selected_10y_pct"])
        self.assertIsNone(b["market_cap_krw"]);self.assertIsNone(b["wacc_pct"]);self.assertIsNone(b["fair_value_krw"])
    def test_report_and_authority(self):
        r=run(scope="DATED_PUBLIC_REFERENCE_AUDIT",as_of=ASOF);b=r["report"]
        self.assertEqual(r["sha256"],digest(b))
        self.assertEqual(b["state"],"BLOCKED_REAL_VALUATION")
        self.assertEqual(len(b["source_acceptance"]),10)
        self.assertTrue(all(m["state"]=="BLOCKED" for m in b["methods"]))
        for k in ("ttm_is_normalized_earnings","cfo_less_capex_is_fcff","source_rights_verified","live_collection_performed_by_code","valuation_target_approved","trade_authorized"):self.assertFalse(b[k])
    def test_no_live(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):run(scope="LIVE",as_of=ASOF)
if __name__=="__main__":unittest.main()
