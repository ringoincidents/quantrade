"""Synthetic archive compatibility and departmental replay, no real account."""
import copy
import json
import tempfile
import unittest
from datetime import date,datetime,timedelta,timezone
from pathlib import Path
from daily_pull import archive,archive_envelope,archived_short_reference,canonical,digest,MAX
from price_packet import pack,pack_short,LABELS,validate
from broker_daily_work import market_assessment,review
from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED

AT=datetime(2026,12,7,10,30,tzinfo=timezone.utc)

def short(last="2026-12-04",r20=.1):
    d=date.fromisoformat(last)
    days=[d-timedelta(days=i) for i in range(100)]
    first=[x for x in days if x.weekday()<5 and x not in ANNUAL_US_CLOSED][60].isoformat()
    return {"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":last,
            "features":{"close":100.0,"return20":r20,"return60":.2,"volatility20":.3,"drawdown60":-.1},
            "long_blocker":"LONG_SESSION_COVERAGE"}

def report():
    core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},AT)
    return {"price_reference":core,"price_partial_reference":pack_short(
        {"MASSIVE_SPY":short(),"MASSIVE_AAPL":short(r20=.21),"MASSIVE_IBM":short("2026-12-03")},core)}

def market(packet):
    return (0,digest(canonical(packet)),packet)

class ShortArchiveTests(unittest.TestCase):
    def test_archive_roundtrip(self):
        r=report()
        p=archive_envelope(r,now=AT)
        price=p["price_reference"]; core={k:v for k,v in price.items() if k!="assessment"}
        self.assertEqual(validate(core,AT),r["price_reference"])
        self.assertEqual(set(archived_short_reference(price,core)["rows"]),{"MASSIVE_SPY","MASSIVE_AAPL"})
        self.assertEqual(price["assessment"]["reference_cells"],0)
        self.assertLess(len(canonical(p)),MAX)
        with tempfile.TemporaryDirectory() as tmp:
            body=canonical(p); sha,state=archive(tmp,body)
            self.assertEqual(state,"ARCHIVED")
            self.assertEqual(archive(tmp,body),(sha,"ALREADY_PRESENT"))
            path=Path(tmp)/(sha+".json")
            self.assertEqual(path.stat().st_mode&0o777,0o600)
            replay=json.loads(path.read_bytes())
        a=market_assessment(market(replay),held_issuers=["US:AAPL","US:IBM"])
        self.assertAlmostEqual(a["facts"]["US:AAPL"]["relative_spy20_pct"],10)
        self.assertNotIn("US:IBM",a["facts"])
        self.assertNotIn("above_sma200",a["facts"]["US:AAPL"])
        self.assertEqual(a["verified_daily_cells"],0)
        self.assertFalse(a["decision_authorized"])

    def test_legacy_and_advisory_tamper(self):
        r=report();p=archive_envelope(r,now=AT)
        del p["price_reference"]["assessment"]["short_reference_input"]
        p["price_reference"]["assessment"]["reference_cells"]=999
        p["price_reference"]["assessment"]["facts"]={"US:AAPL":{"above_sma200":True}}
        a=market_assessment(market(p),held_issuers=["US:AAPL"])
        self.assertEqual(a["reference_cells"],0)
        self.assertNotIn("US:AAPL",a["facts"])

    def test_invalid_optional_producer_preserves_core(self):
        r=report();r["price_partial_reference"]["captured_at"]="wrong"
        p=archive_envelope(r,now=AT)
        self.assertNotIn("short_reference_input",p["price_reference"]["assessment"])
        self.assertEqual(p["price_reference"]["rows"],r["price_reference"]["rows"])

    def test_invalid_archived_extension_rejected(self):
        p=archive_envelope(report(),now=AT)
        for field,value in (("captured_at","wrong"),("decision_authorized",True)):
            x=copy.deepcopy(p)
            x["price_reference"]["assessment"]["short_reference_input"][field]=value
            with self.assertRaises(ValueError):market_assessment(market(x))
        x=copy.deepcopy(p)
        x["price_reference"]["assessment"]["short_reference_input"]["rows"]["MASSIVE_AAPL"]=short("2026-12-03")
        with self.assertRaisesRegex(ValueError,"ARCHIVE_SHORT_SESSION"):market_assessment(market(x))

    def test_signed_archive_intake(self):
        from unittest.mock import patch
        from daily_pull import fetch,key_bytes,mac,reply_message,URL
        key="a"*64
        packet=archive_envelope(report(),now=AT)
        class Reply:
            status=200
            def __init__(self,body,sig):self.body=body;self.headers={"X-QT-Response-Signature":sig}
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def geturl(self):return URL
            def read(self,n):return self.body[:n]
        class Opener:
            def __init__(self,p,tamper=False):self.p=p;self.tamper=tamper
            def open(self,req,timeout):
                body=canonical(self.p)
                headers={k.lower():v for k,v in req.header_items()}
                sig=mac(key_bytes(key),reply_message(headers["x-qt-time"],headers["x-qt-nonce"],body))
                return Reply(body+b" " if self.tamper else body,sig)
        with patch("price_packet.validate",side_effect=lambda p,now=None:validate(p,AT)):
            with patch("daily_pull.build_opener",return_value=Opener(packet)):
                body,decoded=fetch(key)
                self.assertEqual(body,canonical(packet))
                self.assertEqual(decoded,packet)
            with patch("daily_pull.build_opener",return_value=Opener(packet,True)):
                with self.assertRaisesRegex(ValueError,"RESPONSE_AUTH"):fetch(key)
            bad=copy.deepcopy(packet)
            bad["price_reference"]["assessment"]["short_reference_input"]["captured_at"]="wrong"
            with patch("daily_pull.build_opener",return_value=Opener(bad)):
                with self.assertRaises(ValueError):fetch(key)
    def test_daily_work_replay(self):
        p=archive_envelope(report(),now=AT)
        broker={"sha256":"a"*64,"observation":{"finished_at":AT.isoformat(),"qualification":"SYNTHETIC",
            "accounts":[{"holdings":[{"currency":"USD","symbol":"AAPL","quantity":"1",
            "market_value":"100","average_purchase_price":"90","unrealized_pnl":"10"}]}]}}
        portfolio={"source_sha256":"a"*64,"decision_authorized":False,"order_authorized":False,
            "top3_securities_weight_fraction":"1","securities_value_krw":"140000","hhi_securities":"1"}
        result=review("2026-12-07",broker,portfolio,market(p),{"allocation_bps":{}})
        self.assertEqual(result["positions"][0]["public_reference"]["reference_scope"],"SHORT_WINDOW_ONLY")
        self.assertEqual(result["departmental_outputs"]["TECH"]["state"],"PARTIAL_REFERENCE")
        self.assertEqual(result["reference_case_chain"]["sample_count"],0)
        self.assertEqual(result["coverage"]["verified_daily_cells"],0)
        self.assertFalse(result["decision_authorized"])
        self.assertFalse(result["order_authorized"])

if __name__=="__main__":unittest.main()
