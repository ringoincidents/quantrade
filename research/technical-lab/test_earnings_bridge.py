import unittest,json,copy
from pathlib import Path
from earnings_bridge import run
ROOT=Path(__file__).parent
class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.a=json.loads((ROOT/"annual_filing_pilot_nvda_amd.json").read_text())
        self.b=json.loads((ROOT/"earnings_bridge_pilot.json").read_text())
    def rows(self):return {r["cik"]:r for r in run(self.a,self.b)["companies"]}
    def test_historical_arithmetic(self):
        r=self.rows();n=r["0001045810"];a=r["0000002488"]
        self.assertEqual(n["fcf_less_sbc_cost_proxy_usd"],"90290000000")
        self.assertEqual(a["fcf_less_sbc_cost_proxy_usd"],"3881000000")
        self.assertAlmostEqual(n["dilutive_award_gap_pct"],155/24359*100)
        self.assertAlmostEqual(a["diluted_share_yoy_pct"],-1/1637*100)
        self.assertEqual(a["events"][0]["isolated_ebit_ex_charge_sensitivity_usd"],"4134000000")
        self.assertIsNone(n["events"][0]["isolated_ebit_ex_charge_sensitivity_usd"])
    def test_not_normalized(self):
        for r in self.rows().values():
            for k in ("normalized_ebit_usd","normalized_fcf_usd","maintenance_capex_usd"):self.assertIsNone(r[k])
    def test_no_addback(self):
        self.b["rows"][0]["events"][0]["treatment"]="ADD_BACK"
        with self.assertRaisesRegex(ValueError,"NO_AUTO_ADDBACK"):self.rows()
    def test_duplicate_event(self):
        r=self.b["rows"][0];r["events"].append(copy.deepcopy(r["events"][0]))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_EVENT"):self.rows()
    def test_sbc_missing_not_zero(self):
        self.b["rows"][0]["facts"]["sbc_cfo_addback"]=None
        self.assertIsNone(self.rows()["0001045810"]["fcf_less_sbc_cost_proxy_usd"])
    def test_bad_shares(self):
        self.b["rows"][0]["facts"]["diluted_shares"]["value"]="1"
        with self.assertRaisesRegex(ValueError,"DILUTED_BELOW_BASIC"):self.rows()
    def test_no_lookahead(self):
        self.a["as_of"]=self.b["as_of"]="2026-02-06"
        r=run(self.a,self.b);self.assertEqual(len(r["companies"]),1);self.assertEqual(len(r["blocked"]),1)
    def test_scope(self):
        self.b["rows"][1]["cash_flow_scope"]="TOTAL_CONSOLIDATED"
        with self.assertRaisesRegex(ValueError,"SCOPE_OR_UNIT_MISMATCH"):self.rows()
    def test_source_binding(self):
        self.b["rows"][0]["source"]="other"
        with self.assertRaisesRegex(ValueError,"FILING_BINDING_MISMATCH"):self.rows()
    def test_negative_fact(self):
        self.b["rows"][0]["facts"]["sbc_cfo_addback"]["value"]="-1"
        with self.assertRaisesRegex(ValueError,"NEGATIVE_FACT"):self.rows()
    def test_recurring_cost_retained(self):
        for r in self.rows().values():
            for e in r["events"]:
                self.assertEqual(e["base_treatment"],"RETAIN")
                if e["basis"]=="RECURRING_ACCOUNTING_EXPENSE":self.assertIsNone(e["isolated_ebit_ex_charge_sensitivity_usd"])
if __name__=="__main__":unittest.main(verbosity=2)
