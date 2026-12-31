import unittest,json,copy
from pathlib import Path
from balance_quality import describe
ROOT=Path(__file__).parent
class QualityTests(unittest.TestCase):
    def setUp(self):
        self.a=json.loads((ROOT/"annual_filing_pilot_nvda_amd.json").read_text())
        self.b=json.loads((ROOT/"balance_quality_pilot.json").read_text())
    def run_metrics(self):return {x["cik"]:x for x in describe(self.a,self.b)["companies"]}
    def test_real_pilot_arithmetic(self):
        r=self.run_metrics();n=r["0001045810"];a=r["0000002488"]
        self.assertAlmostEqual(n["metrics"]["roe_total_pct"],120067/((79327+157293)/2)*100)
        self.assertAlmostEqual(n["metrics"]["inventory_turns"],62475/((10080+21403)/2))
        self.assertEqual(n["amounts_usd"]["net_liquid_financial_assets_proxy"],"54088000000")
        self.assertAlmostEqual(a["metrics"]["roe_total_pct"],4335/((57568+62999)/2)*100)
        self.assertIsNone(a["metrics"]["roic_scenario_proxy_pct"])
    def test_balance_mismatch(self):
        self.b["rows"][0]["closing"]["assets"]["value"]="1"
        with self.assertRaisesRegex(ValueError,"BALANCE_EQUATION_MISMATCH"):self.run_metrics()
    def test_gross_reconciliation(self):
        self.b["rows"][0]["flow"]["cost_of_sales"]["value"]="1"
        with self.assertRaisesRegex(ValueError,"GROSS_PROFIT_RECONCILIATION"):self.run_metrics()
    def test_missing_inventory(self):
        self.b["rows"][0]["opening"]["inventory"]=None
        self.assertIsNone(self.run_metrics()["0001045810"]["metrics"]["inventory_days"])
    def test_mismatched_period(self):
        self.b["rows"][0]["opening_date"]="2025-01-25"
        with self.assertRaisesRegex(ValueError,"OPENING_DATE_MISMATCH"):self.run_metrics()
    def test_basis(self):
        self.b["rows"][0]["debt_basis"]="UNKNOWN"
        with self.assertRaisesRegex(ValueError,"BASIS_MISMATCH"):self.run_metrics()
    def test_no_lookahead(self):
        self.a["as_of"]=self.b["as_of"]="2026-02-06"
        r=describe(self.a,self.b);self.assertEqual(len(r["companies"]),1);self.assertEqual(len(r["blocked"]),1)
    def test_duplicate(self):
        self.b["rows"].append(copy.deepcopy(self.b["rows"][0]))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_ISSUER"):self.run_metrics()
    def test_tax_scenario(self):
        self.b["tax_scenario"]="0"
        with self.assertRaisesRegex(ValueError,"FIXED_TAX_SCENARIO_REQUIRED"):self.run_metrics()
    def test_source_binding(self):
        self.b["rows"][0]["accession"]="other"
        with self.assertRaisesRegex(ValueError,"FILING_BINDING_MISMATCH"):self.run_metrics()
    def test_negative_balance(self):
        self.b["rows"][0]["closing"]["inventory"]["value"]="-1"
        with self.assertRaisesRegex(ValueError,"NEGATIVE_BALANCE"):self.run_metrics()
if __name__=="__main__":unittest.main(verbosity=2)
