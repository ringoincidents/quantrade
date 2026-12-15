import unittest
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.ic_reference import ReferenceQueue,plan_check,sha,POLICY
class Queue(unittest.TestCase):
    def setUp(self):
        self.k=InstitutionalKernel();self.addCleanup(self.k.close);self.q=ReferenceQueue(self.k)
    def add(self,i,p=2):
        return self.q.intake(issuer="KRX:005930",thesis="fixture",event_id="e"+str(i),priority=p,market="XKRX",session_id="2026-11-20",now="2026-11-20T10:00:00+09:00",environment="SCENARIO")
    def test_quota_duplicate_and_overflow(self):
        for i in range(10):self.assertEqual(self.add(i)["state"],"ADMITTED")
        self.assertEqual(self.add(0)["state"],"MERGED")
        o=self.add(10);self.assertEqual(o["state"],"OVERFLOW")
        self.assertEqual(self.add(11,0)["state"],"ADMITTED")
        self.assertTrue(self.add(10,0)["priority_alert"])
        kw=dict(source_ref="fixture",condition_valid=False,now="2026-11-29T10:00:00+09:00")
        self.assertEqual(self.q.reevaluate(o["fingerprint"],completed_sessions=["2026-11-23"],**kw),"WAIT_SESSIONS")
        self.assertEqual(self.q.reevaluate(o["fingerprint"],completed_sessions=["2026-11-"+str(i) for i in range(23,28)],**kw),"OVERFLOW_EXPIRED")
        self.assertTrue(self.k.verify_ledger_chain())
    def test_hearing_cap_and_wait(self):
        f=self.add(1)["fingerprint"]
        self.assertEqual(self.q.hear(f,now="2026-11-20T11:00:00+09:00",evidence_sha="a"*64,resolution="fixture"),1)
        with self.assertRaisesRegex(ValueError,"WAIT"):self.q.hear(f,now="2026-11-20T12:00:00+09:00",evidence_sha="b"*64,resolution="fixture")
        for i,k in ((21,"b"),(22,"c")):self.q.hear(f,now=f"2026-11-{i}T11:00:00+09:00",evidence_sha=k*64,resolution="fixture")
        with self.assertRaisesRegex(ValueError,"CAP"):self.q.hear(f,now="2026-11-23T11:00:00+09:00",evidence_sha="d"*64,resolution="fixture")
    def test_version_binding(self):
        at="2026-11-29T04:00:00Z";end="2026-11-29T05:00:00Z"
        p={"environment":"SCENARIO","policy_sha":POLICY,"case_id":"fixture","version":"v1","evidence_sha":"a"*64,"risk_snapshot_sha":"b"*64,"created_at":at,"expires_at":end,"units":1,"limit_price":"70000"}
        common={"plan_sha":sha(p),"policy_sha":POLICY,"case_id":"fixture","at":at,"expires_at":end}
        c={**common,"status":"PASS_WITH_LIMITS","max_units":1,"max_price":"70000"}
        a={**common,"state":"FIXTURE_APPROVAL"}
        self.assertEqual(plan_check(p,c,a,at)["state"],"BLOCKED")
        self.assertEqual(plan_check(p,c,a,at,reviewer_ids=("a","b"))["state"],"SCENARIO_BINDING_CHECKED")
        for v in ({**p,"units":2},{**p,"version":"v2"}):
            self.assertEqual(plan_check(v,c,a,at,reviewer_ids=("a","b"))["state"],"BLOCKED")
        self.assertEqual(plan_check(p,c,a,end,reviewer_ids=("a","b"))["state"],"BLOCKED")
