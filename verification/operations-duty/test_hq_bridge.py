import json,unittest
from datetime import datetime,timezone
import duty as core
import public_duty as public
import hq_bridge as h
from test_public_duty import fixture,at
class API:
    def __init__(self):self.rows=[];self.calls=0;self.fail=False;self.now=at(8)
    def actor(self):return 77
    def receipt_time(self):return self.now
    def comments(self):return self.rows
    def post(self,b):
        self.calls+=1
        stamp=datetime.fromtimestamp(self.now,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        r={"id":123,"user":{"id":77},"body":b,"created_at":stamp,"updated_at":stamp};self.rows.append(r)
        if self.fail:raise TimeoutError()
        return r
class Bridge(unittest.TestCase):
    def setUp(self):
        self.db=core.open_db(":memory:");public.init(self.db);h.init(self.db)
        self.now=at(8);public.tick(self.db,at(7,10),fixture);public.tick(self.db,self.now,fixture)
        self.api=API()
    def tearDown(self):self.db.close()
    def command(self,**kwargs):
        d={"action":"REQUEST_REVIEW","report_digest":h.prepare(self.db)["digest"],"sop":"UST_PAR"}
        stamp=datetime.fromtimestamp(self.now,timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        c={"id":9,"user":{"id":88},"created_at":stamp,"updated_at":stamp,"body":h.COMMAND_PREFIX+core.canonical(d)}
        c.update(kwargs);return c
    def test_sanitized_projection(self):
        p=json.loads(self.db.execute("SELECT payload FROM public_reports ORDER BY hour DESC").fetchone()[0])
        p["private"]="secret";p["jobs"][0]["reason"]="private raw error"
        p["jobs"][0]["last_success"]["rows"]=[{"position":"private"}]
        result=core.canonical(h.project(p))
        for term in ("secret","private","fixture","rows","reason"):self.assertNotIn(term,result)
    def test_dedupe_and_recover_unknown(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        self.assertEqual(h.publish(self.db,self.api,self.now,77),"SENT")
        self.assertEqual(h.publish(self.db,self.api,self.now,77),"SENT")
        self.assertEqual(self.api.calls,1)
    def test_unknown_no_blind_retry(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        self.api.rows=[]
        self.assertEqual(h.publish(self.db,self.api,self.now,77),"DELIVERY_UNKNOWN")
        self.assertEqual(self.api.calls,1)
    def test_historical_unknown_blocks_newer_post(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        self.api.rows=[]
        self.api.fail=False
        public.tick(self.db,self.now+3600,fixture)
        self.assertEqual(h.publish(self.db,self.api,self.now+3600,77),"DELIVERY_UNKNOWN")
        self.assertEqual(self.api.calls,1)
    def test_explicit_continuation_keeps_unknown_and_allows_later_only(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        sha=h.prepare(self.db)["digest"]
        self.api.rows=[];self.api.fail=False
        with self.assertRaises(ValueError):h.approve_continuation(self.db,sha,"approval-1",self.now)
        later=self.now+7200
        h.approve_continuation(self.db,sha,"approval-1",later)
        h.approve_continuation(self.db,sha,"approval-1",later)
        self.assertEqual(self.db.execute("SELECT state FROM hq_outbox WHERE digest=?",(sha,)).fetchone()[0],"DELIVERY_UNKNOWN")
        with self.assertRaises(ValueError):h.approve_continuation(self.db,sha,"different",later)
        public.tick(self.db,later,fixture);self.api.now=later
        self.assertEqual(h.publish(self.db,self.api,later,77),"SENT")
        self.assertEqual(self.api.calls,2)
        self.assertEqual(self.db.execute("SELECT count(*) FROM hq_continuation").fetchone()[0],1)
    def test_stale_or_edited_post_reply_remains_unknown(self):
        post=self.api.post
        self.api.post=lambda body: dict(post(body),updated_at="edited")
        with self.assertRaisesRegex(ValueError,"RECEIPT_TIME"):
            h.publish(self.db,self.api,self.now,77)
        self.assertEqual(h.prepare(self.db)["state"],"DELIVERY_UNKNOWN")
        self.api.rows.clear()
        self.assertEqual(h.publish(self.db,self.api,self.now+1,77),"DELIVERY_UNKNOWN")
        self.assertEqual(self.api.calls,1)
        self.assertEqual(self.db.execute("SELECT event FROM hq_delivery_events ORDER BY seq DESC LIMIT 1").fetchone()[0],
                         "POST_RESPONSE_UNVERIFIED")

    def test_approved_unknown_can_still_be_reconciled_once_after_newer_post(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        old=h.prepare(self.db)
        later=self.now+7200
        h.approve_continuation(self.db,old["digest"],"approval-1",later)
        self.api.fail=False
        public.tick(self.db,later,fixture)
        self.api.now=later
        self.assertEqual(h.publish(self.db,self.api,later,77),"SENT")
        self.assertEqual(h.publish(self.db,self.api,later,77),"SENT")
        self.assertEqual(self.api.calls,2)
        v=h.reconcile(self.db,old["digest"],self.api,later,77,apply=True,expected_comment_id=123)
        self.assertEqual(v["local_state"],"SENT")
        self.assertEqual(self.db.execute("SELECT previous_attempt FROM hq_recovery_receipts").fetchone()[0],self.now)
        self.assertEqual(self.db.execute("SELECT count(*) FROM hq_continuation").fetchone()[0],1)
        with self.assertRaisesRegex(ValueError,"UNKNOWN_ROW_REQUIRED"):
            h.reconcile(self.db,old["digest"],self.api,later,77,apply=True,expected_comment_id=123)

    def test_wrong_identity(self):
        with self.assertRaisesRegex(ValueError,"PUBLISHER_IDENTITY"):h.publish(self.db,self.api,self.now,88)
    def test_valid_proposal_never_executes(self):
        h.publish(self.db,self.api,self.now,77)
        c=self.command()
        self.assertEqual(h.ingest(self.db,[c],self.now,88)["accepted"],1)
        self.assertEqual(h.ingest(self.db,[c],self.now,88)["duplicate"],1)
        self.assertEqual(self.db.execute("SELECT state FROM hq_proposals").fetchone()[0],"PENDING_GOVERNANCE")
    def test_reject_untrusted_edited_expired_unbound(self):
        c=self.command()
        self.assertEqual(h.ingest(self.db,[c],self.now,88)["rejected"],1)
        h.publish(self.db,self.api,self.now,77)
        for q,now in [(dict(c,user={"id":1}),self.now),(dict(c,updated_at="changed"),self.now),(c,self.now+3600)]:
            self.assertEqual(h.ingest(self.db,[q],now,88)["rejected"],1)
    def test_no_arbitrary_command(self):
        h.publish(self.db,self.api,self.now,77)
        c=self.command();p=json.loads(c["body"][len(h.COMMAND_PREFIX):]);p["action"]="EXECUTE"
        c["body"]=h.COMMAND_PREFIX+core.canonical(p)
        self.assertEqual(h.ingest(self.db,[c],self.now,88)["rejected"],1)
    def test_historical_readback_dry_run_then_reviewed_apply(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        sha=h.prepare(self.db)["digest"]
        public.tick(self.db,self.now+3600,fixture)
        now=self.now+86400
        v=h.reconcile(self.db,sha,self.api,now,77)
        self.assertEqual(v["state"],"REMOTE_PUBLICATION_VERIFIED")
        self.assertFalse(v["receiver_acceptance_verified"])
        self.assertEqual(self.db.execute("SELECT state FROM hq_outbox WHERE digest=?",(sha,)).fetchone()[0],"DELIVERY_UNKNOWN")
        with self.assertRaises(ValueError):h.reconcile(self.db,sha,self.api,now,77,apply=True,expected_comment_id=999)
        v=h.reconcile(self.db,sha,self.api,now,77,apply=True,expected_comment_id=123)
        self.assertEqual(v["local_state"],"SENT")
        self.assertEqual(self.db.execute("SELECT count(*) FROM hq_recovery_receipts").fetchone()[0],1)
        self.assertEqual(self.api.calls,1)
    def test_conflict_or_edited_never_recovers(self):
        self.api.fail=True
        with self.assertRaises(TimeoutError):h.publish(self.db,self.api,self.now,77)
        sha=h.prepare(self.db)["digest"]
        c=self.api.rows[0]
        self.api.rows=[dict(c,user={"id":99})]
        self.assertEqual(h.reconcile(self.db,sha,self.api,self.now,77)["state"],"REMOTE_ACTOR_MISMATCH")
        self.api.rows=[c,dict(c,id=456)]
        self.assertEqual(h.reconcile(self.db,sha,self.api,self.now,77)["state"],"DUPLICATE_REMOTE_REPORT")
        self.api.rows=[dict(c,updated_at="different")]
        self.assertEqual(h.reconcile(self.db,sha,self.api,self.now,77)["state"],"REMOTE_TIME_OR_EDIT_MISMATCH")
        self.assertEqual(self.api.calls,1)
if __name__=="__main__":unittest.main()
