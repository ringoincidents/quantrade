import unittest,json,copy
from pathlib import Path
from segment_bridge import calculate
ROOT=Path(__file__).parent
class SegmentTests(unittest.TestCase):
    def setUp(self):
        self.a=json.loads((ROOT/"multicycle_filing_facts.json").read_text())
        self.b=json.loads((ROOT/"segment_bridge_pilot.json").read_text())
    def result(self):return {x["cik"]:x for x in calculate(self.b,self.a)["companies"]}
    def test_reconciliation(self):
        r=self.result();n=r["0001045810"]["rows"][-1];a=r["0000002488"]["rows"][-1]
        self.assertEqual((n["segment_ebit_total"],n["unallocated_cost_total"],n["consolidated_ebit"]),(139297,8910,130387))
        self.assertEqual((a["segment_ebit_total"],a["unallocated_cost_total"],a["consolidated_ebit"]),(7701,4007,3694))
        self.assertEqual(len(r["0000002488"]["rows"]),3)
    def test_no_submarket_profit(self):
        for x in self.result().values():
            self.assertIsNone(x["sotp_value"])
            for r in x["rows"]:
                for c in r["submarket"]["children"]+(r["end_markets"] or []):self.assertIsNone(c["ebit"])
    def test_growth_bridge(self):
        for x in self.result().values():
            r=x["rows"][-1];b=r["ebit_change_reconciliation"]
            self.assertEqual(b["segment_ebit_change"]-b["unallocated_cost_change"],b["consolidated_ebit_change"])
            self.assertAlmostEqual(sum(s["revenue_change_contribution_pct"] for s in r["segments"]),100)
    def test_revenue_mismatch(self):
        self.b["rows"][0]["segments"][0]["revenue"]+=1
        with self.assertRaisesRegex(ValueError,"SEGMENT_REVENUE_MISMATCH"):self.result()
    def test_ebit_mismatch(self):
        self.b["rows"][0]["unallocated_costs"][0]["amount"]+=1
        with self.assertRaisesRegex(ValueError,"EBIT_BRIDGE_MISMATCH"):self.result()
    def test_market_mismatch(self):
        self.b["rows"][0]["end_markets"][0]["revenue"]+=1
        with self.assertRaisesRegex(ValueError,"MARKET_REVENUE_MISMATCH"):self.result()
    def test_child_mismatch(self):
        self.b["rows"][0]["submarkets"][0]["children"][0]["revenue"]+=1
        with self.assertRaisesRegex(ValueError,"SUBMARKET_SUM_MISMATCH"):self.result()
    def test_dimension_mismatch(self):
        self.b["rows"][0]["submarkets"][0]["dimension"]="SEGMENT"
        with self.assertRaisesRegex(ValueError,"SUBMARKET_PARENT_MISMATCH"):self.result()
    def test_recast_no_lookahead(self):
        self.a["as_of"]=self.b["as_of"]="2026-02-06"
        r=calculate(self.b,self.a);self.assertEqual(len(r["blocked"]),3);self.assertEqual(len(r["companies"]),1)
    def test_duplicate_period(self):
        self.b["rows"].append(copy.deepcopy(self.b["rows"][0]))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_PERIOD"):self.result()
    def test_source_binding(self):
        self.b["rows"][0]["source"]="https://example.com"
        with self.assertRaisesRegex(ValueError,"FILING_BINDING_MISMATCH"):self.result()
    def test_original_total_mismatch(self):
        self.b["rows"][0]["consolidated_ebit"]+=1
        with self.assertRaisesRegex(ValueError,"ORIGINAL_TOTAL_MISMATCH"):self.result()
    def test_credits_preserved(self):
        a=self.result()["0000002488"]["rows"][-1]
        self.assertEqual(a["unallocated_costs"]["Licensing gain"],-67)
if __name__=="__main__":unittest.main(verbosity=2)
