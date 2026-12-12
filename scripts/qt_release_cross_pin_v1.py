"""Cross-pin v1 transport proof only; no live network, accounts or deployment.
CI retrieves exact historical Git objects before executing this harness.
Old modules are isolated names; both request and response HMAC are exercised.
Does not prove historical archive consumers or browser/session interoperability.
"""
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"verification/private-office"))
sys.path.insert(0,str(ROOT/"scripts"))
import qt_release_offline
import daily_pull as new
qt_release_offline.restrict_network()
PINS={
"471b2597f29b321469ff86c540012dbb33923976":"dc475a8f3dac9a98c3bd52b22cc3d8803c84c745",
"04f26fb6868f6200531d64c312188f3cef5b916e":"566fba503b1b8f64faf17f45a506b0f6f37365ca",
"cf477961bf59717964234d486b466ad6b773f8fc":"75bcd96d38a7730a1edd2c9eed1804242a4f9426",
"4f19b711e24077b2cf1306a46be9c04577424eac":"75bcd96d38a7730a1edd2c9eed1804242a4f9426"}
PATH="verification/private-office/daily_pull.py"
KEY="a"*64
REPORT={"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31","metric_unit":"KRW_TRILLION",
"filing_ref":"20260310002820","publication_date_eod":"2026-03-10T23:59:59+09:00","observed_at":"2026-12-07T10:30:00+00:00",
"metrics":{"assets":"300.000","liabilities":"100.000","equity":"200.000","revenue":"150.000","operating_income":"30.000","net_income":"15.000"},
"ratios":{"operating_margin_pct":"20.00","net_margin_pct":"10.00","liabilities_to_equity_pct":"50.00"},
"independent_review":"PENDING","accounting_identity_check":"PASS_WITHIN_1000_KRW",
"cash_flow_reference":{"sentinel":"not a v1 field"},"comparative_reference":{"sentinel":"not a v1 field"}}
class Reply:
    status=200
    def __init__(self,url,body,sig):self.url=url;self.body=body;self.headers={"X-QT-Response-Signature":sig}
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def geturl(self):return self.url
    def read(self,n):return self.body[:n]
class Opener:
    def __init__(self,server,packet):self.server=server;self.packet=packet
    def open(self,req,timeout):
        h={k.lower():v for k,v in req.header_items()}
        assert req.full_url==self.server.URL
        stamp,nonce,sig=(h["x-qt-"+k] for k in ("time","nonce","signature"))
        v=self.server.Verifier(KEY,clock=lambda:int(stamp))
        assert v.check(stamp,nonce,sig)=="PASS"
        b=self.server.canonical(self.packet)
        return Reply(req.full_url,b,self.server.mac(self.server.key_bytes(KEY),self.server.reply_message(stamp,nonce,b)))
def check(old):
    a=old.envelope(REPORT);b=new.envelope(REPORT)
    assert old.canonical(a)==new.canonical(b)
    for client,server,packet in ((old,new,b),(new,old,a)):
        with patch.object(client,"build_opener",return_value=Opener(server,packet)):
            raw,read=client.fetch(KEY)
            assert raw==new.canonical(b) and read==b
    assert old.PATH==new.PATH and old.MAX==new.MAX
    assert "cash_flow_reference" not in b["fundamental"] and "comparative_reference" not in b["fundamental"]
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as td:
        for pin,blob in PINS.items():
            got=subprocess.check_output(["git","rev-parse",pin+":"+PATH],cwd=ROOT,text=True).strip()
            assert got==blob
            raw=subprocess.check_output(["git","show",pin+":"+PATH],cwd=ROOT)
            p=Path(td)/(pin+".py");p.write_bytes(raw)
            spec=importlib.util.spec_from_file_location("qt_old_"+pin,p)
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            check(module)
            print("QT_V1_CROSS_PIN_PASS",pin,blob,flush=True)
