import unittest,sqlite3,tempfile
from pathlib import Path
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
            sn=k.add_snapshot(cid,{"environment":"SCENARIO"})
            risk=k.add_risk_assessment(cid,sn,{"schema":"quantrade_risk_opinion_v1","status":"PASS","environment":"SCENARIO","snapshot_id":sn,"expires_at":end},POLICY)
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
