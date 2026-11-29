import unittest,json,copy
from pathlib import Path
from annual_filing_compare import compare
P=Path(__file__).with_name("annual_filing_pilot_nvda_amd.json")
class AnnualTests(unittest.TestCase):
    def setUp(self):self.b=json.loads(P.read_text())
    def test_filing_pilot(self):
        r=compare(self.b);a,n=r["companies"]
        self.assertEqual(a["metrics"]["simple_fcf_usd"],"5519000000")
        self.assertEqual(n["metrics"]["simple_fcf_usd"],"96676000000")
        self.assertAlmostEqual(n["metrics"]["revenue_yoy_pct"],(215938/130497-1)*100)
        self.assertEqual(r["pairwise"][0]["fcf_comparison"],"BLOCKED_CAPEX_OR_PERIOD_MISMATCH")
        self.assertEqual(r["pairwise"][0]["operating_comparison"],"DESCRIPTIVE_ONLY")
    def test_asof(self):
        self.b["as_of"]="2026-02-06";r=compare(self.b);self.assertEqual(len(r["companies"]),1);self.assertEqual(len(r["blocked"]),2)
    def test_annual_duration(self):
        self.b["rows"][0]["start"]="2024-10-01"
        with self.assertRaisesRegex(ValueError,"INVALID_ANNUAL_PERIOD"):compare(self.b)
    def test_cfo_scope(self):
        self.b["rows"][2]["cfo_scope"]="CONSOLIDATED_NO_DISCONTINUED"
        with self.assertRaisesRegex(ValueError,"CASH_FLOW_SCOPE_MISMATCH"):compare(self.b)
    def test_negative_capex(self):
        self.b["rows"][1]["facts"]["capex"]["value"]="-6042"
        with self.assertRaisesRegex(ValueError,"CAPEX_MUST_BE_POSITIVE_OUTFLOW"):compare(self.b)
    def test_missing_is_not_zero(self):
        self.b["rows"][1]["facts"]["capex"]=None;r=compare(self.b)["companies"][1]["metrics"]
        self.assertIsNone(r["simple_fcf_usd"]);self.assertIsNone(r["simple_fcf_yoy_pct"])
    def test_units(self):
        self.b["rows"][1]["currency"]="KRW"
        with self.assertRaisesRegex(ValueError,"UNIT_UNSUPPORTED"):compare(self.b)
    def test_duplicate(self):
        self.b["rows"].append(copy.deepcopy(self.b["rows"][0]))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_OR_REVISED_PERIOD_UNRESOLVED"):compare(self.b)
    def test_nonpositive_base(self):
        self.b["rows"][0]["facts"]["operating_income"]["value"]="-5";self.assertIsNone(compare(self.b)["companies"][1]["metrics"]["operating_income_yoy_pct"])
    def test_missing_source(self):
        self.b["rows"][0]["source"]="https://example.com/"
        with self.assertRaisesRegex(ValueError,"SOURCE_BINDING_REQUIRED"):compare(self.b)
    def test_different_filing_no_growth(self):
        r=self.b["rows"][0];r["accession"]="0001045810-25-000023";r["source"]="https://www.sec.gov/Archives/edgar/data/1045810/000104581025000023/nvda-20250126.htm";r["filed"]="2025-02-26"
        self.assertIsNone(compare(self.b)["companies"][1]["metrics"]["revenue_yoy_pct"])
    def test_scope(self):
        self.b["rows"][0]["scope"]="SEGMENT"
        with self.assertRaisesRegex(ValueError,"SCOPE_OR_ACCOUNTING_UNSUPPORTED"):compare(self.b)
if __name__=="__main__":unittest.main(verbosity=2)
