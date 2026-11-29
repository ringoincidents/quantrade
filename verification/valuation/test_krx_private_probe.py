import io,json,unittest
from contextlib import redirect_stdout
from copy import deepcopy
from unittest.mock import patch,MagicMock
import krx_private_probe as p

NOW="2026-11-29T01:00:00Z"
def fixture():
    def row(symbol,price,shares):
        return {"ISU_CD":symbol,"BAS_DD":p.SESSION,"MKT_NM":"KOSPI","TDD_CLSPRC":str(price),"TDD_OPNPRC":str(price-100),"TDD_HGPRC":str(price+100),"TDD_LWPRC":str(price-200),"LIST_SHRS":str(shares),"MKTCAP":str(price*shares)}
    return {"OutBlock_1":[row("005930",10000,1000),row("005935",8000,200)]}
class Tests(unittest.TestCase):
    def test_both_classes(self):
        a,b=p.parse(fixture())
        self.assertEqual(a["listed_market_cap_krw"],10000000)
        self.assertEqual(b["listed_shares"],200)
    def test_no_value_export(self):
        r=p.status_report(fixture(),retrieved_at=NOW)
        self.assertEqual(r["rows_validated"],2)
        self.assertFalse(r["candidate_match_results_exported"])
        self.assertFalse(r["current_share_count_verified"])
        self.assertFalse(r["rights_verified"])
        self.assertFalse(r["valuation_authorized"])
        self.assertFalse(r["trade_authorized"])
        self.assertNotIn("10000000",json.dumps(r))
    def test_duplicate(self):
        f=fixture();f["OutBlock_1"].append(f["OutBlock_1"][0])
        with self.assertRaisesRegex(ValueError,"TARGET_ROW_COUNT"):p.parse(f)
    def test_missing_preferred(self):
        f=fixture();f["OutBlock_1"].pop()
        with self.assertRaisesRegex(ValueError,"TARGET_ROW_COUNT"):p.parse(f)
    def test_date(self):
        f=fixture();f["OutBlock_1"][0]["BAS_DD"]="20261124"
        with self.assertRaisesRegex(ValueError,"SESSION_OR_MARKET"):p.parse(f)
    def test_market(self):
        f=fixture();f["OutBlock_1"][0]["MKT_NM"]="KOSDAQ"
        with self.assertRaisesRegex(ValueError,"SESSION_OR_MARKET"):p.parse(f)
    def test_cap_identity(self):
        f=fixture();f["OutBlock_1"][0]["MKTCAP"]="9999999"
        with self.assertRaisesRegex(ValueError,"MARKET_CAP_IDENTITY"):p.parse(f)
    def test_ohlc(self):
        f=fixture();f["OutBlock_1"][0]["TDD_HGPRC"]="9999"
        with self.assertRaisesRegex(ValueError,"OHLC_ENVELOPE"):p.parse(f)
    def test_integer(self):
        self.assertEqual(p.integer("1,234"),1234)
        for n in ("0","-1","1,23","1.0","1e3","NaN",True,100):
            with self.subTest(n=n),self.assertRaises(ValueError):p.integer(n)
    def test_before_session_complete(self):
        with self.assertRaisesRegex(ValueError,"SESSION_NOT_COMPLETE"):p.status_report(fixture(),retrieved_at="2026-11-25T10:00:00+09:00")
    def test_default_no_network(self):
        with patch.dict(p.os.environ,{},clear=True),patch.object(p,"fetch_once") as f,redirect_stdout(io.StringIO()):
            self.assertEqual(p.main([]),2);f.assert_not_called()
    def test_approval_without_key(self):
        with patch.dict(p.os.environ,{"QT_KRX_PRIVATE_PROBE":"APPROVED_NONCOMMERCIAL_PRIVATE"},clear=True),patch.object(p,"fetch_once") as f,redirect_stdout(io.StringIO()):
            self.assertEqual(p.main(["--one-shot"]),2);f.assert_not_called()
    def test_one_request_header_only(self):
        op=MagicMock();res=op.open.return_value.__enter__.return_value
        res.status=200;res.read.return_value=json.dumps(fixture()).encode()
        self.assertEqual(p.fetch_once("fixture-secret",opener=op),fixture())
        op.open.assert_called_once()
        req=op.open.call_args.args[0]
        self.assertEqual(req.full_url,p.URL)
        self.assertNotIn("fixture-secret",req.full_url)
        self.assertEqual(req.get_header("Auth_key"),"fixture-secret")
        res.read.assert_called_once_with(p.MAX_BYTES+1)
    def test_oversized_response(self):
        op=MagicMock();res=op.open.return_value.__enter__.return_value
        res.status=200;res.read.return_value=b"x"*(p.MAX_BYTES+1)
        with self.assertRaisesRegex(ValueError,"BODY_LIMIT"):p.fetch_once("fixture-secret",opener=op)
    def test_runtime_status_sanitized(self):
        env={"QT_KRX_PRIVATE_PROBE":"APPROVED_NONCOMMERCIAL_PRIVATE","KRX_API_KEY":"fixture-secret"}
        with patch.dict(p.os.environ,env,clear=True),patch.object(p,"fetch_once",return_value=fixture()) as f,redirect_stdout(io.StringIO()) as out:
            self.assertEqual(p.main(["--one-shot"]),0)
            f.assert_called_once_with("fixture-secret")
            s=out.getvalue()
            self.assertIn("PASS_SCHEMA_AND_ARITHMETIC",s)
            self.assertNotIn("fixture-secret",s)
            self.assertNotIn("10000000",s)
if __name__=="__main__":unittest.main()
