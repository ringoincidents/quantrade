"""Offline deterministic checks for research input audit. No production claims."""
import unittest
from pathlib import Path
import research_handoff_audit as a

class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.m,self.digest=a.manifest(a.sop.ROOT)
        self.tasks={t["id"]:t for t in self.m["tasks"]}
    def test_manifest(self):
        self.assertEqual(len(self.tasks),21)
        self.assertEqual(len(self.digest),64)
    def test_no_data_no_promotion(self):
        for t in self.tasks.values():
            r=a.audit_task(t,None,None)
            self.assertEqual(r["state"],"BLOCKED")
            self.assertFalse(r["handoff_accepted"])
            self.assertFalse(r["order_authorized"])
    def test_coverage(self):
        r=a.audit_task(self.tasks["HO-11"],{"coverage":{"required_cells":359,"reference_cells":4,"verified_daily_cells":0,"issuer_count":12}},None)
        self.assertEqual(r["facts"]["missing_reference_cells"],355)
        self.assertEqual(r["state"],"PARTIAL_INPUT_AUDIT")
        self.assertFalse(r["independent_review"])
    def test_inconsistent_coverage_rejected(self):
        with self.assertRaises(ValueError):
            a.audit_task(self.tasks["HO-11"],{"coverage":{"required_cells":1,"reference_cells":2,"verified_daily_cells":0}},None)
    def test_no_generic_role_output_credit(self):
        r=a.audit_task(self.tasks["HO-03"],{"departmental_outputs":{"TECH":{"state":"PARTIAL_REFERENCE","facts":{"coverage":100}}}},None)
        self.assertEqual(r["state"],"BLOCKED")
    def test_case_chain_reference_handoffs(self):
        from reference_case_chain import build,digest
        report={"positions":[{"currency":"USD","symbol":"HELD","value":"100"}],
            "broker_sha256":"a"*64,"market_sha256":"b"*64,
            "decision_authorized":False,"order_authorized":False}
        fact={"session":"2026-12-08","relative_spy20_pct":3,"relative_spy60_pct":-2,
            "rsi14":75,"annualized_volatility20_pct":30,"distance_from_60bar_peak_pct":-12,
            "above_sma200":False}
        report["reference_case_chain"]=build(report,{"MARKET:US":{"spy_session":"2026-12-08"},
            "US:HELD":fact,"US:CANDIDATE":{**fact,"relative_spy20_pct":5}})
        x=a.audit_task(self.tasks["HO-08"],report,None)
        y=a.audit_task(self.tasks["HO-15"],report,None)
        self.assertEqual(x["facts"]["reference_candidate_count"],2)
        self.assertEqual(x["facts"]["cases_with_comparable_holdings"],1)
        self.assertEqual(y["facts"]["mechanical_challenge_count"],3)
        self.assertEqual(y["facts"]["independent_challenge_count"],0)
        self.assertEqual(x["facts"]["case_chain_sha256"],digest(report["reference_case_chain"]))
        for result in (x,y):
            self.assertFalse(result["handoff_accepted"])
            self.assertFalse(result["independent_review"])
            self.assertEqual(result["state"],"PARTIAL_INPUT_AUDIT")
            self.assertNotIn("US:HELD",str(result["facts"]))
            self.assertNotIn("US:CANDIDATE",str(result["facts"]))
        report["market_sha256"]="c"*64
        with self.assertRaisesRegex(ValueError,"HANDOFF_CASE_SOURCE_MISMATCH"):
            a.audit_task(self.tasks["HO-08"],report,None)
    def test_incomplete_risk(self):
        r=a.audit_task(self.tasks["HO-20"],{"departmental_outputs":{"RISK":{"facts":{"securities_stress_native":{},"actual_nav_stress":None}}}},None)
        self.assertFalse(r["facts"]["nav_stress_available"])
        self.assertFalse(r["decision_authorized"])

    def test_portfolio_scenario_native_separated(self):
        r=a.portfolio_scenarios([{"currency":"USD","value":"100"},{"currency":"KRW","value":"1000"},{"currency":"USD","value":"50"}])
        self.assertEqual(float(r["USD"][0]["down20_native"]),-30)
        self.assertEqual(float(r["USD"][2]["down20_native"]),-24)
        self.assertEqual(float(r["KRW"][2]["up20_native"]),160)
        with self.assertRaises(ValueError):a.portfolio_scenarios([{"currency":"USD","value":"-1"}])
    def test_technical_metrics_and_no_future_bar(self):
        from held_candles import research_features
        from datetime import datetime,timedelta,timezone
        start=datetime(2025,1,1,tzinfo=timezone.utc)
        bars=[{"timestamp":(start+timedelta(days=i)).isoformat(),"open":str(100+i),"high":str(101+i),"low":str(99+i),"close":str(100+i),"volume":"100"} for i in range(220)]
        r=research_features(bars)
        self.assertEqual(r["bars_used"],219)
        self.assertAlmostEqual(r["ma25_deviation"],318/306-1)
        self.assertEqual(r["prior20_high"],318)
        self.assertFalse(r["strategy_validated"])
        changed=[*bars[:-1],{**bars[-1],"close":"1000000"}]
        self.assertEqual(r,research_features(changed))
        flat=[{**b,"open":"100","close":"100","high":"100","low":"100"} for b in bars]
        self.assertIsNone(research_features(flat)["bollinger_percent_b"])
        self.assertIsNone(research_features(bars[:10])["ma25_deviation"])
    def test_candle_partial_page_preserved_and_safe_failure(self):
        from held_candles import collect
        from portfolio_projection import Blocked
        from datetime import datetime,timezone
        now=datetime(2026,12,10,10,35,tzinfo=timezone.utc)
        class Reader:
            deadline=100
            def __init__(self):self.calls=0
            def clock(self):return 0
            def _read(self,path,params):
                self.calls+=1
                if self.calls==2:raise Blocked("BROKER_HTTP_429")
                return {"candles":[{"timestamp":"2026-12-09T00:00:00+00:00","currency":"USD","openPrice":"100","highPrice":"101","lowPrice":"99","closePrice":"100","volume":"100"}],"nextBefore":"2026-12-09T00:00:00+00:00"}
        reader=Reader()
        snap={"accounts":[{"holdings":[{"currency":"USD","symbol":"A","quantity":"1"},{"currency":"USD","symbol":"B","quantity":"1"}]}]}
        p=collect(reader,snap,now=now,sleep=lambda _:None)
        self.assertEqual(p["calls"],2)
        self.assertEqual(p["collection_stop_reason"],"BROKER_HTTP_429")
        self.assertEqual(p["rows"][0]["state"],"PARTIAL_ERROR")
        self.assertEqual(len(p["rows"][0]["daily"]),1)
        self.assertEqual(p["rows"][1]["state"],"NOT_COLLECTED")
        self.assertFalse(p["order_authorized"])
        from held_candles import failure_code
        self.assertEqual(failure_code(Blocked("private response text")),"CANDLE_UNCLASSIFIED_FAILURE")
    def test_daily_bnf_not_minute(self):
        d={"departmental_outputs":{"TECH":{"facts":{"held_chart_reference":{"rows":[{"frames":{"minute":{"research_features":{"ma25_deviation":.2,"bollinger_percent_b":.3}}}}]}}}}}
        self.assertEqual(a.audit_task(self.tasks["HO-05"],d,None)["state"],"BLOCKED")
        self.assertEqual(a.audit_task(self.tasks["HO-03"],d,None)["state"],"PARTIAL_INPUT_AUDIT")
    def test_isolated_reference_registration_replay(self):
        from quantrade.institutional.service import InstitutionalKernel
        from quantrade.institutional.organization import OrganizationRuntime
        from datetime import datetime,timezone
        import hashlib,json
        # Synthetic in-memory ledger only; no real account or production writes.
        k=InstitutionalKernel()
        try:
            org=OrganizationRuntime(k)
            now=datetime(2026,12,9,11,tzinfo=timezone.utc)
            report={"decision_authorized":False,"order_authorized":False,"positions":[{"currency":"USD","value":"100"}]}
            digest=hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
            first=a.run(org,now,report,digest,root=a.sop.ROOT,commit=True)
            self.assertEqual(first,a.run(org,now,report,digest,root=a.sop.ROOT,commit=True))
            self.assertEqual(first["registered"],21)
            self.assertEqual(first["accepted"],0)
            self.assertEqual(k.conn.execute("SELECT count(*) FROM work_orders WHERE status='BLOCKED'").fetchone()[0],21)
            self.assertEqual(k.conn.execute("SELECT count(*) FROM artifacts WHERE artifact_type='RESEARCH_HANDOFF_INPUT_AUDIT'").fetchone()[0],21)
            self.assertTrue(k.verify_ledger_chain())
            with self.assertRaises(ValueError):a.run(org,now,report,"a"*64,root=a.sop.ROOT)
        finally:k.close()

if __name__=="__main__":
    unittest.main()
