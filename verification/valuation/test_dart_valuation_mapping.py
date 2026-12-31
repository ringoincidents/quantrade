import unittest
from copy import deepcopy
from dart_valuation_mapping import evaluate,SPECS,integer_amount
from public_input_audit import FACTS,RECEIPT

NOW="2026-11-28T12:00:00+00:00"
class FixtureTransport:
    def __init__(self):
        self.rows=[]
        for name,(account,divs,base) in SPECS.items():
            self.rows.append({"rcept_no":RECEIPT,"corp_code":"00126380","bsns_year":"2025","reprt_code":"11011","fs_div":"CFS","sj_div":divs[0],"account_id":account,"account_nm":name,"account_detail":"-","currency":"KRW","thstrm_amount":str(FACTS[name][0]*10**6),"thstrm_add_amount":""})
        self.calls=[]
    def get_json(self,endpoint,params):
        self.calls.append(endpoint)
        if endpoint=="list.json":
            return {"status":"000","total_page":1,"list":[{"rcept_no":RECEIPT,"corp_code":"00126380","stock_code":"005930","report_nm":"사업보고서 (2025.12)","rcept_dt":"20260310"}]}
        if endpoint=="fnlttSinglAcntAll.json":
            return {"status":"000","list":deepcopy(self.rows)}
        raise AssertionError(endpoint)
    def get_bytes(self,*args):raise AssertionError("no archive")
def run(t=None,**kwargs):
    return evaluate(t or FixtureTransport(),**({"api_key":"fixture-not-a-key","as_of":NOW,"retrieved_at":NOW,"scope":"FIXED_FILING_MAPPING_VERIFICATION"}|kwargs))
class Tests(unittest.TestCase):
    def test_complete_fixture(self):
        t=FixtureTransport();r=run(t);b=r["report"]
        self.assertEqual(b["matched_count"],12)
        self.assertEqual(b["request_count"],2)
        self.assertEqual(b["diagnostics"]["cfo_less_cash_acquisition_capex_krw"],"33161999000000")
        self.assertEqual(b["state"],"BLOCKED_REAL_VALUATION")
        self.assertEqual(t.calls,["list.json","fnlttSinglAcntAll.json"])
    def test_missing_exact_id(self):
        t=FixtureTransport();t.rows[8]["account_id"]="custom_Unknown"
        b=run(t)["report"];self.assertEqual(b["rows"][8]["state"],"MISSING_EXACT_ACCOUNT")
        self.assertNotIn("cfo_less_cash_acquisition_capex_krw",b["diagnostics"])
    def test_no_name_fallback(self):
        t=FixtureTransport();t.rows[0]["account_id"]="-표준계정코드 미사용-";t.rows[0]["account_nm"]="자산총계"
        self.assertEqual(run(t)["report"]["rows"][0]["state"],"MISSING_EXACT_ACCOUNT")
    def test_dimensions_not_summed(self):
        t=FixtureTransport();t.rows[8]["account_detail"]="Member A"
        self.assertEqual(run(t)["report"]["rows"][8]["state"],"MISSING_EXACT_ACCOUNT")
    def test_cis(self):
        t=FixtureTransport();t.rows[3]["sj_div"]="CIS"
        self.assertEqual(run(t)["report"]["matched_count"],12)
    def test_ambiguous_is_cis(self):
        t=FixtureTransport();row=dict(t.rows[3],sj_div="CIS");t.rows.append(row)
        self.assertEqual(run(t)["report"]["rows"][3]["state"],"AMBIGUOUS_ACCOUNT")
    def test_duplicate_same_key(self):
        t=FixtureTransport();t.rows.append(dict(t.rows[0]))
        with self.assertRaisesRegex(ValueError,"ambiguous duplicate"):run(t)
    def test_raw_float_precision(self):
        t=FixtureTransport();t.rows[0]["thstrm_amount"]="9007199254740993"
        with self.assertRaisesRegex(ValueError,"PROVIDER_PRECISION_OR_UNIT"):run(t)
    def test_bad_amount(self):
        for x in ("1,23","1.2","1e3","NaN","(100)",1):
            with self.subTest(x=x),self.assertRaises(ValueError):integer_amount(x)
        self.assertEqual(integer_amount("-1,234"),-1234)
    def test_mismatch_ir(self):
        t=FixtureTransport();t.rows[4]["thstrm_amount"]="12345"
        self.assertEqual(run(t)["report"]["rows"][4]["state"],"REFERENCE_MISMATCH")
    def test_wrong_currency(self):
        t=FixtureTransport();t.rows[0]["currency"]="USD"
        with self.assertRaisesRegex(ValueError,"ROW_CURRENCY"):run(t)
    def test_wrong_corp(self):
        t=FixtureTransport();t.rows[0]["corp_code"]="99999999"
        with self.assertRaisesRegex(ValueError,"ROW_IDENTITY"):run(t)
    def test_wrong_scope(self):
        t=FixtureTransport();t.rows[0]["fs_div"]="OFS"
        with self.assertRaisesRegex(ValueError,"ROW_SCOPE"):run(t)
    def test_absent_scope_disclosed(self):
        t=FixtureTransport();del t.rows[0]["fs_div"]
        self.assertFalse(run(t)["report"]["rows"][0]["scope_explicit_in_row"])
    def test_wrong_receipt(self):
        t=FixtureTransport();t.rows[0]["rcept_no"]="20260310002821"
        with self.assertRaisesRegex(ValueError,"ROW_IDENTITY"):run(t)
    def test_negative_capex(self):
        t=FixtureTransport();t.rows[9]["thstrm_amount"]="-1234"
        with self.assertRaisesRegex(ValueError,"SIGN_CONVENTION"):run(t)
    def test_exact_balance(self):
        t=FixtureTransport();t.rows[0]["thstrm_amount"]=str(int(t.rows[0]["thstrm_amount"])+1)
        with self.assertRaisesRegex(ValueError,"ACCOUNTING_IDENTITY"):run(t)
    def test_before_available(self):
        with self.assertRaisesRegex(ValueError,"TIME_BOUND"):run(as_of="2026-03-10T00:00:00+09:00")
    def test_no_authority(self):
        b=run()["report"]
        for k in ("transport_authenticity_verified_by_code","raw_rows_persisted","source_rights_verified","valuation_target_approved","portfolio_authorized","trade_authorized"):self.assertFalse(b[k])
        self.assertTrue(all(m["state"]=="BLOCKED" for m in b["methods"]))
    def test_scope(self):
        with self.assertRaisesRegex(ValueError,"SCOPE"):run(scope="LIVE")
if __name__=="__main__":unittest.main()
