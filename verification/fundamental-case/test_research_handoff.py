import unittest,threading,http.client,time
from datetime import datetime,timezone
from worker import Work,Server
from research_link import fetch,validate,validate_work,PATH,Verifier,request_message,mac
from work_lifecycle import Lifecycle

KEY="fixture_"+("a"*56)
def fixture():
    return {"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31","metric_unit":"KRW_TRILLION",
        "independent_review":"PENDING","accounting_identity_check":"PASS_WITHIN_1000_KRW",
        "valuation_authority":False,"portfolio_authority":False,"trade_authority":False,
        "filing_ref":"20260310002820","publication_date_eod":"2026-03-10T23:59:59+09:00",
        "observed_at":datetime.now(timezone.utc).isoformat(),
        "metrics":{"assets":"300.000","liabilities":"100.000","equity":"200.000","revenue":"150.000","operating_income":"30.000","net_income":"15.000"},
        "ratios":{"operating_margin_pct":"20.00","net_margin_pct":"10.00","liabilities_to_equity_pct":"50.00"}}
class Tests(unittest.TestCase):
    def setUp(self):
        self.work=Work();self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(fixture)
        self.s=Server(("127.0.0.1",0),KEY,self.work)
        self.t=threading.Thread(target=self.s.serve_forever,daemon=True);self.t.start()
    def tearDown(self):
        self.s.shutdown();self.s.server_close();self.t.join(2)
    def conn(self,*a,**kw):
        return http.client.HTTPConnection("127.0.0.1",self.s.server_port,timeout=3)
    def test_signed_report(self):
        r=fetch(KEY,connection_factory=self.conn)
        self.assertEqual(r["handoff"],"AUTHENTICATED_INTERNAL_REPORT")
        self.assertFalse(r["trade_authority"])
        self.assertEqual(r["workflow"]["state"],"REVIEW_BLOCKED")
        self.assertFalse(r["workflow"]["approved"])
    def test_short_price_signed_roundtrip(self):
        from datetime import date,timedelta
        from unittest.mock import patch
        from price_packet import pack,pack_short,validate as validate_core,LABELS
        from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED
        at=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
        core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},at)
        days=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
        first=[d for d in days if d.weekday()<5 and d not in ANNUAL_US_CLOSED][60].isoformat()
        short={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04",
            "features":{"close":100.0,"return20":.1,"return60":.2,"volatility20":.3,"drawdown60":-.1},
            "long_blocker":"LONG_SESSION_COVERAGE"}
        ext=pack_short({"MASSIVE_SPY":short},core)
        self.work.price_reference=core;self.work.price_partial_reference=ext
        # Pin only the packet validation clock. Real HMAC and loopback
        # request/reply, existing lifecycle time and verification remain active.
        with patch("price_packet.validate",side_effect=lambda p,now=None:validate_core(p,at)),patch.object(self.work,"refresh_price",return_value=False):
            out=fetch(KEY,connection_factory=self.conn)
            self.assertEqual(out["price_reference"],core)
            self.assertEqual(out["price_partial_reference"],ext)
            self.assertFalse(out["price_partial_reference"]["decision_authorized"])
            self.work.price_partial_reference={**ext,"captured_at":"invalid"}
            out=fetch(KEY,connection_factory=self.conn)
            self.assertEqual(out["price_reference"],core)
            self.assertNotIn("price_partial_reference",out)
    def test_share_counts_signed_and_reconciled(self):
        from copy import deepcopy
        r=fixture()
        sc={"basis":"DART_ANNUAL_SHARE_COUNTS_AS_REPORTED","filing_ref":r["filing_ref"],"period":r["period"],"available_at":r["publication_date_eod"],
            "classes":{label:dict(zip(("cumulative_issued","cumulative_reduced","issued","treasury","outstanding"),counts)) for label,counts in (("COMMON",(110,10,100,5,95)),("PREFERRED",(30,10,20,2,18)),("TOTAL",(140,20,120,7,113)))},
            "current_share_count_verified":False,"class_rights_verified":False,"eps_denominator_verified":False,"valuation_authorized":False}
        r["share_count_reference"]=sc
        self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(lambda:r)
        self.assertEqual(fetch(KEY,connection_factory=self.conn)["share_count_reference"],sc)
        for key,value in (("valuation_authorized",True),("period","2024-12-31")):
            bad=deepcopy(r);bad["share_count_reference"][key]=value
            with self.assertRaises(ValueError):validate(bad)
        bad=deepcopy(r);bad["share_count_reference"]["classes"]["COMMON"]["outstanding"]=96
        with self.assertRaises(ValueError):validate(bad)
    def test_owner_attribution_signed_reference_only(self):
        from copy import deepcopy
        r=fixture()
        o={"basis":"CFS_ANNUAL_PARENT_ATTRIBUTION_EXACT_KRW","metric_unit":"KRW",
            "filing_ref":r["filing_ref"],"period":r["period"],"available_at":r["publication_date_eod"],
            "metrics":{k:str(v*10**12) for k,v in {"equity":200,"parent_equity":190,"noncontrolling_equity":10,
                "net_income":15,"parent_profit":16,"noncontrolling_profit":-1}.items()},
            "share_class_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}
        r["owner_attribution_reference"]=o
        self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(lambda:r)
        out=fetch(KEY,connection_factory=self.conn)
        self.assertEqual(out["owner_attribution_reference"],o)
        for key,value in (("filing_ref","20260310002821"),("valuation_authorized",True),("metrics",{**o["metrics"],"parent_profit":"0"})):
            bad=deepcopy(r);bad["owner_attribution_reference"][key]=value
            with self.assertRaises(ValueError):validate(bad)
    def test_optional_cash_flow_signed(self):
        r=fixture()
        cash={"basis":"CFS_ANNUAL_EXACT_CFO_PPE_ONLY","metric_unit":"KRW_TRILLION","filing_ref":r["filing_ref"],"period":r["period"],"metrics":{"operating_cash_flow":"50.000","ppe_cash_purchase":"20.000"},"full_fcf_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}
        r["cash_flow_reference"]=cash
        self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(lambda:r)
        out=fetch(KEY,connection_factory=self.conn)
        self.assertEqual(out["cash_flow_reference"],cash)
        r["cash_flow_reference"]["filing_ref"]="20260310002821"
        with self.assertRaisesRegex(ValueError,"CASH_FLOW_IDENTITY"):validate(r)
        r["cash_flow_reference"]["filing_ref"]=r["filing_ref"]
        r["cash_flow_reference"]["valuation_authorized"]=True
        with self.assertRaisesRegex(ValueError,"CASH_FLOW_AUTHORITY"):validate(r)
    def test_comparative_signed_and_point_in_time_blocked(self):
        r=fixture()
        c={"basis":"CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","metric_unit":"KRW_TRILLION","filing_ref":r["filing_ref"],"period":r["period"],"prior_period":"2024-12-31","available_at":r["publication_date_eod"],"metrics":{"revenue":"125.000","operating_income":"10.000","net_income":"-5.000"},"historical_pit_verified":False,"industry_cycle_verified":False,"valuation_authorized":False}
        r["comparative_reference"]=c
        self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(lambda:r)
        self.assertEqual(fetch(KEY,connection_factory=self.conn)["comparative_reference"],c)
        c["available_at"]="2025-01-01T00:00:00+09:00"
        with self.assertRaisesRegex(ValueError,"COMPARATIVE_IDENTITY"):validate(r)
        c["available_at"]=r["publication_date_eod"];c["historical_pit_verified"]=True
        with self.assertRaisesRegex(ValueError,"COMPARATIVE_AUTHORITY"):validate(r)
    def test_inventory_reference_validation(self):
        from research_link import validate_comparative
        r=fixture()
        c={"basis":"CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","metric_unit":"KRW_TRILLION","filing_ref":r["filing_ref"],"period":r["period"],"prior_period":"2024-12-31","available_at":r["publication_date_eod"],"metrics":{"revenue":"125.000","operating_income":"10.000","net_income":"-5.000"},"historical_pit_verified":False,"industry_cycle_verified":False,"valuation_authorized":False,"inventory_metrics":{"current_year_end":"20.000","prior_year_end":"25.000"}}
        r["comparative_reference"]=c
        self.work.lifecycle=Lifecycle(launch=lambda target:target())
        self.work.lifecycle.dispatch(lambda:r)
        self.assertEqual(fetch(KEY,connection_factory=self.conn)["comparative_reference"],c)
        c["inventory_metrics"]["current_year_end"]="301.000"
        with self.assertRaisesRegex(ValueError,"INVENTORY_ASSETS"):validate(r)
        c["inventory_metrics"]["current_year_end"]="-1.000"
        with self.assertRaisesRegex(ValueError,"INVENTORY_NUMBER"):validate(r)
    def test_wrong_key(self):
        self.assertEqual(fetch("b"*64,connection_factory=self.conn)["state"],"WORKER_PENDING_OR_REJECTED")
    def test_unsigned(self):
        c=self.conn();c.request("GET",PATH);self.assertEqual(c.getresponse().status,403);c.close()
    def test_pending(self):
        self.work.lifecycle=Lifecycle(launch=lambda target:None)
        self.assertEqual(fetch(KEY,connection_factory=self.conn)["state"],"RUNNING")
    def test_replay(self):
        v=Verifier(KEY);stamp=str(int(time.time()));nonce="1"*32;sig=mac(v.key,request_message(stamp,nonce))
        self.assertTrue(v.verify(stamp,nonce,sig));self.assertFalse(v.verify(stamp,nonce,sig))
    def test_stale(self):
        r=fixture();r["observed_at"]="2025-12-31T00:00:00+00:00"
        with self.assertRaisesRegex(ValueError,"STALE"):validate(r)
    def test_ratios_and_authority(self):
        r=fixture();r["ratios"]["net_margin_pct"]="99.00"
        with self.assertRaisesRegex(ValueError,"RATIO"):validate(r)
        r=fixture();r["trade_authority"]=True
        with self.assertRaisesRegex(ValueError,"AUTHORITY"):validate(r)

class LifecycleTests(unittest.TestCase):
    def test_refresh_cooldown_and_cap(self):
        now=[time.time()]
        work=Lifecycle(clock=lambda:now[0],launch=lambda target:target())
        self.assertTrue(work.dispatch(fixture))
        self.assertFalse(work.dispatch(fixture))
        now[0]+=3600
        self.assertTrue(work.dispatch(fixture))
        now[0]+=3600
        self.assertFalse(work.dispatch(fixture))
        self.assertEqual(work.snapshot()["runs"],2)
    def test_inflight_guard(self):
        pending=[]
        work=Lifecycle(launch=pending.append)
        self.assertTrue(work.dispatch(fixture))
        self.assertFalse(work.dispatch(fixture))
        pending[0]()
        self.assertEqual(work.snapshot()["state"],"REVIEW_BLOCKED")
    def test_failed_job(self):
        work=Lifecycle(launch=lambda target:target())
        work.dispatch(lambda:{"state":"BLOCKED"})
        self.assertEqual(work.snapshot()["state"],"FAILED")
        self.assertIsNone(work.snapshot()["report"])
    def test_tampered_digest(self):
        work=Lifecycle(launch=lambda target:target())
        work.dispatch(fixture)
        w=work.snapshot()
        w["report"]["metrics"]["assets"]="999.000"
        with self.assertRaisesRegex(ValueError,"WORK_HASH"):validate_work(w)
    def test_no_approval(self):
        work=Lifecycle(launch=lambda target:target())
        work.dispatch(fixture)
        w=work.snapshot();w["approved"]=True
        with self.assertRaisesRegex(ValueError,"WORK_AUTHORITY"):validate_work(w)
    def test_invalid_sequence(self):
        work=Lifecycle(launch=lambda target:target())
        work.dispatch(fixture)
        w=work.snapshot();w["events"][1]["state"]="ACCEPTED"
        with self.assertRaisesRegex(ValueError,"WORK_SEQUENCE"):validate_work(w)
