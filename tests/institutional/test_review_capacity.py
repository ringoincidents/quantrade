import unittest
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.review_capacity import ReviewCapacity
class ReviewTests(unittest.TestCase):
    def test_capacity_scope_independence_version_expiry(self):
        k=InstitutionalKernel();self.addCleanup(k.close);q=ReviewCapacity(k)
        now="2026-11-29T03:00:00Z";end="2026-11-29T04:00:00Z";v="a"*64
        for slot,reviewer in (("s0","author"),("s1","r1"),("s2","r1"),("s3","r2")):
            q.register(slot=slot,reviewer=reviewer,scope="risk",level=3,month="2026-11",expires=end,authority_ref="fixture",environment="SCENARIO")
        kw=dict(case_id="c",version_sha=v,author="author",scope="risk",level=3,now=now,environment="SCENARIO")
        self.assertEqual(q.allocate(**{**kw,"environment":"LIVE"})["state"],"BLOCKED")
        self.assertEqual(q.allocate(**kw)["slots"],["s1","s3"])
        self.assertEqual(q.allocate(**{**kw,"case_id":"c2"})["state"],"BLOCKED")
        chk=dict(case_id="c",version_sha=v,level=3,now=now,environment="SCENARIO")
        self.assertEqual(q.check(**chk)["state"],"BLOCKED")
        with self.assertRaises(ValueError):q.result("s1",reviewer="author",version_sha=v,evidence_sha="b"*64,original_access_ref="fixture",result="PASS",now=now,expires=end)
        for s,who in (("s1","r1"),("s3","r2")):
            q.result(s,reviewer=who,version_sha=v,evidence_sha="b"*64,original_access_ref="fixture",result="PASS",now=now,expires=end)
        self.assertEqual(q.check(**chk)["state"],"SCENARIO_REVIEW_COVERAGE")
        self.assertFalse(q.check(**chk)["independent_review_verified"])
        self.assertEqual(q.check(**{**chk,"version_sha":"c"*64})["state"],"BLOCKED")
        self.assertEqual(q.check(**{**chk,"now":end})["state"],"BLOCKED")
        self.assertTrue(k.verify_ledger_chain())
