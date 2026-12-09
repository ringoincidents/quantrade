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
