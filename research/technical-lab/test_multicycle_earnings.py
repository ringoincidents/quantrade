import copy,json,unittest
from pathlib import Path
from datetime import date
from multicycle_earnings import calc,majority_year
ROOT=Path(__file__).parent
class CycleTests(unittest.TestCase):
    def setUp(self):
        self.b=json.loads((ROOT/"multicycle_filing_facts.json").read_text())
        self.annual={y:100+(y-2014)*5 for y in range(2014,2026)}
    def run_calc(self):return {x["cik"]:x for x in calc(self.b,self.annual)["companies"]}
    def test_coverage(self):
        r=self.run_calc()
        self.assertEqual(r["0001045810"]["all"]["n"],11)
        self.assertEqual(r["0000002488"]["all"]["n"],10)
        self.assertEqual(r["0001045810"]["longest_consecutive"],11)
        self.assertEqual(r["0000002488"]["missing_years"],[])
    def test_fiscal_alignment(self):
        self.assertEqual(majority_year(date(2022,1,31),date(2023,1,29)),2022)
        self.assertEqual(majority_year(date(2021,12,26),date(2022,12,31)),2022)
    def test_loss_retained(self):
        r=self.run_calc()["0000002488"]
        self.assertAlmostEqual(r["all"]["min_margin_pct"],-372/4272*100)
    def test_missing_context_not_zero(self):
        del self.annual[2023]
        r=self.run_calc()["0001045810"]
        self.assertEqual(r["by_industry_growth"]["UNKNOWN"]["n"],2)
    def test_scope_break(self):
        r=self.run_calc()["0000002488"]["rows"]
        for x in r:
            if x["fiscal_year"] in (2018,2022,2025):self.assertIsNone(x["revenue_yoy_pct"])
    def test_third_party_accession(self):
        self.assertEqual(next(x for x in self.run_calc()["0000002488"]["rows"] if x["fiscal_year"]==2020)["accession"],"0001628280-21-001185")
    def test_future_blocked(self):
        self.b["as_of"]="2026-02-06"
        r=self.run_calc()["0001045810"]
        self.assertEqual(r["missing_years"],[2026])
    def test_duplicate(self):
        self.b["rows"].append(copy.deepcopy(self.b["rows"][0]))
        with self.assertRaisesRegex(ValueError,"DUPLICATE_YEAR"):self.run_calc()
    def test_overlap(self):
        self.b["rows"][1]["start"]="2016-01-31"
        with self.assertRaisesRegex(ValueError,"OVERLAPPING_YEARS"):self.run_calc()
    def test_bad_source(self):
        self.b["rows"][0]["source"]="https://example.com"
        with self.assertRaisesRegex(ValueError,"SOURCE_BINDING"):self.run_calc()
    def test_gate_does_not_normalize(self):
        r=self.run_calc()
        self.assertEqual(r["0001045810"]["sample_gate"],"BLOCKED_INSUFFICIENT_SAMPLE")
        self.annual={y:100 if y%2==0 else 90 for y in range(2014,2026)}
        r=self.run_calc()
        self.assertEqual(r["0001045810"]["sample_gate"],"REVIEW_ELIGIBLE_NOT_APPROVED")
        self.assertIsNone(r["0001045810"]["normalized_margin_pct"])
if __name__=="__main__":unittest.main(verbosity=2)
