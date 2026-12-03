import unittest,json,os,tempfile
from unittest.mock import patch
from krx_capture import parse,request_one,day_key
class KRXCaptureTests(unittest.TestCase):
    def setUp(self):
        self.row=dict(BAS_DD="20261130",ISU_CD="000001",MKT_NM="KOSPI",TDD_OPNPRC="1,000",TDD_HGPRC="1,100",TDD_LWPRC="900",TDD_CLSPRC="1,020",ACC_TRDVOL="2,000")
    def runparse(self,*rows):return parse(json.dumps({"OutBlock_1":rows}).encode(),"KOSPI","2026-11-30")
    def test_valid(self):
        self.assertEqual(self.runparse(self.row)[0]["close"],1020)
    def test_halt_preserved(self):
        r={**self.row,"TDD_OPNPRC":"-","ACC_TRDVOL":"0"}
        self.assertEqual(self.runparse(r)[0]["state"],"QUARANTINED")
    def test_wrong_day(self):
        with self.assertRaisesRegex(ValueError,"SESSION_MISMATCH"):self.runparse({**self.row,"BAS_DD":"20261129"})
    def test_duplicate(self):
        with self.assertRaisesRegex(ValueError,"DUPLICATE"):self.runparse(self.row,self.row)
    def test_invalid_price(self):
        with self.assertRaisesRegex(ValueError,"INVALID_OHLC"):self.runparse({**self.row,"TDD_HGPRC":"1"})
    def test_empty(self):
        with self.assertRaisesRegex(ValueError,"EMPTY"):self.runparse()
    def test_market(self):
        with self.assertRaisesRegex(ValueError,"MARKET_MISMATCH"):self.runparse({**self.row,"MKT_NM":"KOSDAQ"})
    def test_missing_key_blocks(self):
        with patch.dict(os.environ,{"QT_KRX_AUTH_KEY":""}),tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,"KEY_NOT_CONFIGURED"):
                request_one("KOSPI","2026-11-30",approval_ref="fixture",rights_ref="fixture",storage_ref="fixture",method="GET",private_dir=d)
    def test_invalid_date(self):
        with self.assertRaises(ValueError):day_key("2009-01-01")
if __name__=="__main__":unittest.main()
