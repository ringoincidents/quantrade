import sqlite3,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import audit_bridge as b
from test_hq_bridge import API
class AuditBridge(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row;b.init(self.db);self.api=API();self.api.now=200
        self.source=sqlite3.connect(":memory:")
        self.source.execute("CREATE TABLE audits(at INTEGER PRIMARY KEY,body TEXT,digest TEXT)")
        self.addCleanup(self.source.close)
    def tearDown(self):self.db.close()
    def publish(self,now):
        return b.publish(self.db,self.api,77,now,source=self.source)
    def audit(self,at,findings):
        p={"schema":"QT_OPERATIONS_AUDIT_V1","mode":"PUBLIC_REFERENCE_PILOT","checked_at":at,
        "state":"EXCEPTION" if findings else "PASS","findings":findings,"finding_count":sum(findings.values()),
        "source_independently_verified":False,"execution_authorized":False,"trade_authorized":False,"llm_calls":0,
        "samples":[{"secret":"not projected"}]}
        self.source.execute("INSERT OR REPLACE INTO audits VALUES(?,?,?)",(at,b.audit.canon(p),b.audit.digest(p)))
        return p
    def test_exception_then_recovery(self):
        self.assertIsNone(b.prepare(self.db,self.audit(100,{}),100))
        r=b.prepare(self.db,self.audit(200,{"SCHEDULER_STALE":1}),200)
        self.assertNotIn("secret",r["body"]);self.assertEqual(self.publish(200),"SENT")
        self.assertIsNone(b.prepare(self.db,self.audit(300,{"SCHEDULER_STALE":1}),300))
        self.assertIsNotNone(b.prepare(self.db,self.audit(400,{}),400))
        self.api.now=400
        self.assertEqual(self.publish(400),"SENT")
        self.assertEqual(self.api.calls,2)
    def test_uncertain_delivery_reconciles(self):
        b.prepare(self.db,self.audit(200,{"SCHEDULER_STALE":1}),200)
        self.api.fail=True
        with self.assertRaises(TimeoutError):self.publish(200)
        self.assertEqual(self.publish(201),"SENT")
        self.assertEqual(self.api.calls,1)
    def test_no_blind_retry(self):
        b.prepare(self.db,self.audit(200,{"SCHEDULER_STALE":1}),200);self.api.fail=True
        with self.assertRaises(TimeoutError):self.publish(200)
        self.api.rows=[]
        self.assertEqual(self.publish(201),"DELIVERY_UNKNOWN")
        self.assertEqual(self.api.calls,1)
    def test_invalid_or_stale(self):
        with self.assertRaises(ValueError):b.prepare(self.db,self.audit(100,{"private text":1}),100)
        with self.assertRaises(ValueError):b.prepare(self.db,self.audit(100,{}),2000)
    def test_stale_unsent_no_post(self):
        b.prepare(self.db,self.audit(200,{"SCHEDULER_STALE":1}),200)
        self.assertEqual(self.publish(2100),"STALE_PENDING")
        self.assertEqual(self.api.calls,0)
    def test_historical_audit_readback_preserves_unknown_without_attempt(self):
        p=self.audit(200,{"SCHEDULER_STALE":1})
        b.prepare(self.db,p,200);self.api.fail=True
        with self.assertRaises(TimeoutError):self.publish(200)
        source=sqlite3.connect(":memory:");self.addCleanup(source.close)
        source.execute("CREATE TABLE audits(at INTEGER,body TEXT,digest TEXT)")
        source.execute("INSERT INTO audits VALUES(?,?,?)",(200,b.audit.canon(p),b.audit.digest(p)))
        v=b.reconcile(self.db,source,self.api,3000,77,200)
        self.assertEqual(v["state"],"REMOTE_PUBLICATION_VERIFIED")
        self.assertEqual(self.db.execute("SELECT state FROM audit_hq_outbox").fetchone()[0],"DELIVERY_UNKNOWN")
        with self.db:self.db.execute("DELETE FROM audit_hq_attempts")
        self.assertEqual(b.reconcile(self.db,source,self.api,3000,77,200)["state"],"ADDITIONAL_EVIDENCE_REQUIRED")
        with self.db:self.db.execute("INSERT INTO audit_hq_attempts VALUES(200,200)")
        v=b.reconcile(self.db,source,self.api,3000,77,200,apply=True,expected_comment_id=123)
        self.assertEqual(v["local_state"],"SENT");self.assertFalse(v["holdings_acceptance_verified"]);self.assertEqual(self.api.calls,1)
    def test_six_stale_items_restart_same_findings_new_snapshot_only(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"outbox.sqlite"
            self.db.close()
            self.db=sqlite3.connect(path)
            self.db.row_factory=sqlite3.Row
            b.init(self.db)
            for n in range(1,7):
                b.prepare(self.db,self.audit(n*100,{"STAGE_BLOCKED":n}),n*100)
            before=list(map(tuple,self.db.execute("SELECT * FROM audit_hq_outbox ORDER BY at")))
            now=5000
            for n in range(1,7):
                self.assertEqual(self.publish(now),"STALE_PENDING")
                proof=b.review_ready(self.db,self.source,n*100,now)
                self.assertEqual(proof["state"],"STALE_READY")
                args=(self.db,self.source,n*100,proof["digest"],"approval-"+str(n),now)
                self.assertEqual(b.approve_continuation(*args)["state"],"HELD_UNSENT")
                b.approve_continuation(*args)
            self.db.close()
            self.db=sqlite3.connect(path)
            self.db.row_factory=sqlite3.Row
            b.init(self.db)
            self.assertEqual(self.publish(now),"NO_CHANGE")
            self.assertEqual(self.api.calls,0)
            self.assertEqual(self.db.execute("SELECT count(*) FROM audit_hq_continuation").fetchone()[0],6)
            self.assertEqual(before,list(map(tuple,self.db.execute("SELECT * FROM audit_hq_outbox ORDER BY at"))))
            self.api.now=now+1
            fresh=self.audit(now+1,{"STAGE_BLOCKED":6})
            for _ in range(2):b.prepare(self.db,fresh,now+1)
            self.api.fail=True
            with self.assertRaises(TimeoutError):self.publish(now+1)
            self.db.close()
            self.db=sqlite3.connect(path)
            self.db.row_factory=sqlite3.Row
            self.assertEqual(self.publish(now+2),"SENT")
            self.assertEqual(self.publish(now+3),"NO_CHANGE")
            self.assertEqual(self.api.calls,1)
            self.assertIn('"checked_at":5001',self.api.rows[0]["body"])
            self.assertEqual(self.db.execute("SELECT count(*) FROM audit_hq_recovery").fetchone()[0],1)

    def test_ready_requires_bound_source_approval_and_no_attempt(self):
        b.prepare(self.db,self.audit(200,{"STAGE_BLOCKED":1}),200)
        proof=b.review_ready(self.db,self.source,200,2000)
        for sha,now in [(proof["digest"],2000),("a"*64,2001)]:
            with self.assertRaisesRegex(ValueError,"REVIEWED_STALE_DIGEST_REQUIRED"):
                b.approve_continuation(self.db,self.source,200,sha,"owner",now)
        with patch.object(b.os,"umask"),patch.object(b.os,"environ",{}),patch("sys.argv",["audit_bridge","--audit-db",__file__,
                "--outbox-db",b.__file__,"approve-continuation","--at","200","--approval-ref","owner","--digest",proof["digest"]]):
            with self.assertRaisesRegex(ValueError,"CONTINUATION_DISABLED"):b.main()
        with self.db:self.db.execute("INSERT INTO audit_hq_attempts VALUES(200,200)")
        with self.assertRaisesRegex(ValueError,"ATTEMPT_EXISTS"):
            b.approve_continuation(self.db,self.source,200,proof["digest"],"owner",2001)
        self.assertEqual(self.api.calls,0)

    def test_unmatched_unknown_blocks_despite_prior_approval(self):
        b.prepare(self.db,self.audit(200,{"STAGE_BLOCKED":1}),200)
        sha=b.review_ready(self.db,self.source,200,3000)["digest"]
        b.approve_continuation(self.db,self.source,200,sha,"owner",3000)
        with self.assertRaisesRegex(ValueError,"APPROVAL_CONFLICT"):
            b.approve_continuation(self.db,self.source,200,sha,"owner2",3001)
        b.prepare(self.db,self.audit(3001,{"STAGE_BLOCKED":2}),3001)
        self.api.now=3001
        self.api.fail=True
        with self.assertRaises(TimeoutError):self.publish(3001)
        self.api.rows.clear()
        b.prepare(self.db,self.audit(6001,{}),6001)
        self.assertEqual(self.publish(6001),"DELIVERY_UNKNOWN")
        with self.assertRaisesRegex(ValueError,"READY_ROW_REQUIRED"):
            b.approve_continuation(self.db,self.source,3001,sha,"unrelated",6001)
        self.assertEqual(self.api.calls,1)

    def test_tamper_or_clock_regression_blocks_hold(self):
        b.prepare(self.db,self.audit(200,{"STAGE_BLOCKED":1}),200)
        sha=b.review_ready(self.db,self.source,200,3000)["digest"]
        b.approve_continuation(self.db,self.source,200,sha,"owner",3000)
        with self.assertRaisesRegex(ValueError,"CONTINUATION_CONFLICT"):self.publish(2999)
        with self.db:self.db.execute("UPDATE audit_hq_outbox SET body='bad'")
        with self.assertRaisesRegex(ValueError,"CONTINUATION_CONFLICT"):self.publish(3001)
        self.assertEqual(self.api.calls,0)

    def test_review_and_pending_share_complete_hold_validation(self):
        b.prepare(self.db,self.audit(200,{"STAGE_BLOCKED":1}),200)
        sha=b.review_ready(self.db,self.source,200,3000)["digest"]
        b.approve_continuation(self.db,self.source,200,sha,"owner",3000)
        self.assertEqual(b.review_ready(self.db,self.source,200,3000)["state"],"HELD_UNSENT")
        self.assertIsNone(b.pending(self.db,3000))
        with self.assertRaisesRegex(ValueError,"CONTINUATION_CONFLICT"):
            b.review_ready(self.db,self.source,200,2999)
        for col,bad,good in (("approval_ref","","owner"),("approval_ref","invalid space","owner"),
                             ("approved_at",2000,3000),("approved_at",3001,3000),
                             ("approved_at","damaged",3000),("fingerprint","bad",None)):
            if good is None:
                good=self.db.execute("SELECT fingerprint FROM audit_hq_continuation").fetchone()[0]
            with self.db:self.db.execute("UPDATE audit_hq_continuation SET "+col+"=?",(bad,))
            with self.assertRaisesRegex(ValueError,"CONTINUATION_CONFLICT"):
                b.review_ready(self.db,self.source,200,3000)
            with self.assertRaisesRegex(ValueError,"CONTINUATION_CONFLICT"):
                b.pending(self.db,3000)
            with self.db:self.db.execute("UPDATE audit_hq_continuation SET "+col+"=?",(good,))
        self.assertEqual(b.review_ready(self.db,self.source,200,3000)["state"],"HELD_UNSENT")
        self.assertEqual(self.api.calls,0)

if __name__=="__main__":unittest.main()
