import copy,unittest
from decimal import localcontext
from public_input_audit import run,AVAILABLE,FACTS,BASE
from method_gate import digest

# Selected prior report, not a new API response. Railway verification deployment
# 17f11cf6-2425-4c42-9b06-cdd0d1620faf, CASE_REPORT, observed 2026-11-28.
def fixture():
    return {"accounting_identity_check":"PASS_WITHIN_1000_KRW","asset_id":"KRX:005930","filing_ref":"20260310002820","independent_review":"PENDING","metric_unit":"KRW_TRILLION","metrics":{"assets":"566.942","equity":"436.320","liabilities":"130.622","net_income":"45.207","operating_income":"43.601","revenue":"333.606"},"period":"2025-12-31","portfolio_authority":False,"publication_date_eod":AVAILABLE,"ratios":{"liabilities_to_equity_pct":"29.94","net_margin_pct":"13.55","operating_margin_pct":"13.07"},"state":"REPORT_READY","trade_authority":False,"valuation_authority":False}
def audit(s=None,**kwargs):
    return run(fixture() if s is None else s,**({"as_of":"2026-11-28T12:00:00Z","scope":"DATED_PUBLIC_FILING_AUDIT"}|kwargs))
class Tests(unittest.TestCase):
    def test_real_reference_case(self):
        r=audit();b=r["report"]
        self.assertEqual(len(b["crosscheck"]),6)
        self.assertTrue(all(x["status"]=="MATCH_AT_DART_DISPLAY_PRECISION" for x in b["crosscheck"]))
        self.assertEqual(b["diagnostics"]["historical_diluted_eps_reported_krw"],6603)
        self.assertAlmostEqual(float(b["diagnostics"]["historical_diluted_eps_recalculated_krw"]),6603.4,delta=.5)
        self.assertEqual(b["diagnostics"]["da_krw_million"],"46926592")
        self.assertEqual(b["diagnostics"]["cash_acquisition_capex_krw_million"],"52153149")
        self.assertEqual(b["diagnostics"]["cfo_less_cash_acquisition_capex_krw_million"],"33161999")
        self.assertEqual(b["diagnostics"]["ebit_plus_reported_da_krw_million"],"90527643")
        self.assertEqual(b["state"],"BLOCKED_REAL_VALUATION")
        self.assertEqual(r["report_sha256"],digest(b))
    def test_wrong_eps(self):
        d=audit()["report"]["diagnostics"]
        self.assertGreater(float(d["wrong_total_net_income_over_ordinary_shares_krw"]),float(d["historical_diluted_eps_recalculated_krw"]))
    def test_valuation_block(self):
        b=audit()["report"]
        self.assertEqual(len(b["methods"]),4)
        self.assertTrue(all(m["state"].startswith("BLOCKED") and "CURRENT_QUOTE" in m["missing"] for m in b["methods"]))
        self.assertIn("CFO_MINUS_CAPEX_IS_NOT_FCFE_OR_FCFF",b["non_substitution_rules"])
        for k in ("fresh_dart_request","raw_source_verified_by_code","latest_period_claimed","valuation_target_approved","portfolio_authorized","trade_authorized"):self.assertFalse(b[k])
    def test_tampered_summary(self):
        s=fixture();s["metrics"]["assets"]="566.943"
        with self.assertRaisesRegex(ValueError,"DART_IR_ROUNDING_MISMATCH"):audit(s)
    def test_wrong_identity(self):
        for k,v in (("asset_id","KRX:005935"),("period","2024-12-31"),("filing_ref","20260310002821")):
            s=fixture();s[k]=v
            with self.subTest(k=k),self.assertRaisesRegex(ValueError,"DART_IDENTITY"):audit(s)
    def test_wrong_unit(self):
        s=fixture();s["metric_unit"]="KRW"
        with self.assertRaisesRegex(ValueError,"DART_UNIT_OR_DATE"):audit(s)
    def test_wrong_date(self):
        s=fixture();s["publication_date_eod"]="2026-03-11T23:59:59+09:00"
        with self.assertRaisesRegex(ValueError,"DART_UNIT_OR_DATE"):audit(s)
    def test_before_filing(self):
        with self.assertRaisesRegex(ValueError,"BEFORE_FILING_AVAILABLE"):audit(as_of="2026-03-10T00:00:00+09:00")
    def test_missing_metric(self):
        s=fixture();del s["metrics"]["revenue"]
        with self.assertRaisesRegex(ValueError,"DART_METRIC_COVERAGE"):audit(s)
    def test_injected_authority(self):
        s=fixture();s["valuation_authority"]=True
        with self.assertRaisesRegex(ValueError,"DART_AUTHORITY"):audit(s)
    def test_missing_accounting_check(self):
        s=fixture();del s["accounting_identity_check"]
        with self.assertRaisesRegex(ValueError,"DART_ACCOUNTING_CHECK"):audit(s)
    def test_not_ready(self):
        s=fixture();s["state"]="FAILED"
        with self.assertRaisesRegex(ValueError,"DART_SUMMARY_NOT_READY"):audit(s)
    def test_no_live(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):audit(scope="LIVE")
    def test_precision_and_repeatability(self):
        expected=audit()
        with localcontext() as c:
            c.prec=5
            self.assertEqual(audit(),expected)
if __name__=="__main__":unittest.main()
