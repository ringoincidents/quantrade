import unittest,sqlite3,tempfile
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'verification/private-office'))
from scenario_risk_adapter import record
from quantrade.capabilities.investment_case import InvestmentCaseInput, ScenarioAssumption, evaluate_investment_case
from quantrade.capabilities.portfolio_opportunity import CapitalAlternative, PortfolioConstraintSnapshot, PortfolioOpportunityInput, assess_portfolio_opportunity
from quantrade.capabilities.risk_opinion import CandidateRiskProfile, RiskPolicySnapshot, RiskStateSnapshot, RiskOpinionInput
from quantrade.institutional.service import InstitutionalKernel,InvalidTransition
from quantrade.institutional.governed_review import intake,artifact_version
from quantrade.institutional.ic_reference import POLICY,sha,ReferenceQueue
from quantrade.institutional.review_capacity import ReviewCapacity
class Governed(unittest.TestCase):
    def test_canonical_committee_and_no_approval(self):
        with tempfile.TemporaryDirectory() as folder:
            p=str(Path(folder)/"kernel.db");k=InstitutionalKernel(p)
            now="2026-11-27T15:00:00Z";end="2026-11-27T17:00:00Z"
            kw=dict(issuer="XNAS:TEST",thesis="fixture",event_id="event",priority=2,market="XNAS",session_id="2026-11-27",now=now,environment="SCENARIO")
            v=intake(k,**kw);cid=v["case_id"];self.assertIsNotNone(cid)
            self.assertEqual(intake(k,**kw)["case_id"],cid)
            k.transition(cid,"INSTITUTIONAL_REVIEW")
            e=k.add_evidence(cid,"fixture","Fact",{"quality":"fixture"})
            asset={"asset":"XNAS:TEST","kind":"DIRECT","category":"normal","leveraged_inverse":False,"lookthrough":[{"issuer":"TEST","sector":"TECH","themes":["AI"],"weight_bps":10000}]}
            order={**asset,"order_id":"b","state":"PARTIAL","side":"BUY","as_of":now,"quantity":"10","filled_quantity":"4","currency":"USD","limit_price":"1","remaining_max_fee":"0"}
            snap={"environment":"SCENARIO","as_of":now,"fill_coverage_complete":True,"reconciled_fills":{"b":"4"},"orders":[order],"fx_as_of":now,"fx_usd_krw":"1000","nav_krw":"1000000","cash_krw":"996000","holdings_complete":True,"pending_complete":True,"holdings":[{**asset,"value_krw":"4000"}]}
            sn=k.add_snapshot(cid,snap,as_of=now)
            economics=evaluate_investment_case(InvestmentCaseInput(cid,"XNAS:TEST",now,100.0,"USD",365,12.0,(ScenarioAssumption("bear","Bear",.25,60.0),ScenarioAssumption("base","Base",.5,125.0),ScenarioAssumption("bull","Bull",.25,170.0))))
            alternatives=(CapitalAlternative("CASH","CASH",3.0,0.0,("fixture:cash",)),CapitalAlternative("CORE","CORE_BENCHMARK",8.0,-25.0,("fixture:core",)))
            assessment=assess_portfolio_opportunity(PortfolioOpportunityInput(economics,alternatives,PortfolioConstraintSnapshot(sn,now,True,"fixture:mandate",1.0,15.0,99.0,20.0,1.0,("fixture:constraints",))))
            request=RiskOpinionInput(assessment,CandidateRiskProfile("XNAS:TEST",-40.0,.45,2.0,False,("fixture:candidate",)),RiskPolicySnapshot("fixture:risk",now,20.0,10.0,-20.0,.80,5.0,False,True,True,("fixture:risk",)),RiskStateSnapshot(sn,now,1.0,-6.0,("fixture:state",)))
            risk=record(k,cid,sn,request,expires_at=end)
            import json
            result=json.loads(k.conn.execute("SELECT result FROM risk_assessments WHERE assessment_id=?",(risk,)).fetchone()[0])
            self.assertEqual(result["status"],"PASS")
            self.assertEqual(float(result["base_opinion"]["state"]["current_asset_weight_pct"]),1.0)
            k.add_position(cid,"SPMG","KEEP","fixture",[e]);k.add_position(cid,"IPRO","PASS","fixture")
            k.add_challenge(cid,"fixture","counter",unresolved=False,office="ARU")
            plan={"case_id":cid,"environment":"SCENARIO","policy_sha":POLICY,"artifact_sha":artifact_version(k,cid),"risk_assessment_id":risk,"review_level":2,"expires_at":end,"plan_version":"v1"}
            with self.assertRaises(InvalidTransition):k.transition(cid,"COMMITTEE")
            with self.assertRaises(sqlite3.IntegrityError):
                with k.conn:k.conn.execute("UPDATE cases SET status='COMMITTEE' WHERE case_id=?",(cid,))
            with self.assertRaises(InvalidTransition):k.enter_committee(cid,governed_plan=plan,checked_at=now)
            q=ReviewCapacity(k);q.register(slot="s",reviewer="reviewer",scope="risk",level=2,month="2026-11",expires=end,authority_ref="fixture",environment="SCENARIO")
            q.allocate(case_id=cid,version_sha=sha(plan),author="author",scope="risk",level=2,now=now,environment="SCENARIO")
            q.result("s",reviewer="reviewer",version_sha=sha(plan),evidence_sha="a"*64,original_access_ref="fixture",result="PASS",now=now,expires=end)
            ReferenceQueue(k).hear(v["fingerprint"],now=now,evidence_sha=sha(plan),resolution="fixture")
            k.close();k=InstitutionalKernel(p)
            try:
                with self.assertRaises(InvalidTransition):k.enter_committee(cid,governed_plan={**plan,"plan_version":"changed"},checked_at=now)
                self.assertTrue(k.enter_committee(cid,governed_plan=plan,checked_at=now)["ready"])
                self.assertEqual(k.get_case(cid)["status"],"COMMITTEE")
                with self.assertRaises(InvalidTransition):k.transition(cid,"FOUNDER_PENDING")
                with self.assertRaises(sqlite3.IntegrityError):
                    with k.conn:k.conn.execute("UPDATE cases SET status='FOUNDER_PENDING' WHERE case_id=?",(cid,))
                self.assertEqual(k.founder_desk(),[]);self.assertTrue(k.verify_ledger_chain())
            finally:k.close()
