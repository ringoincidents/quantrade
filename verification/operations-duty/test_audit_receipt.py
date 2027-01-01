"""Single-run review must stay local, bounded and non-mutating."""
import contextlib,io,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import audit_bridge as b
import test_audit_bridge as fixtures
import test_operations_audit as ops

class RunReview(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.AuditBridge()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.addCleanup(self.f.tearDown)
        self.db,self.source=self.f.db,self.f.source

    def review(self,start=100,end=100):
        return b.review_receipt(self.db,self.source,start,end,3000)

    def write(self,p):
        self.source.execute("INSERT OR REPLACE INTO audits VALUES(?,?,?)",
                (p["checked_at"],b.audit.canon(p),b.audit.digest(p)))

    def test_legacy_unknown_not_current_zero(self):
        p=self.f.audit(100,{"SOURCE_MISSED":1})
        r=self.review(99,101)
        self.assertEqual((r["audit_state"],r["expected_exit"],r["outbox"]),("EXCEPTION",2,"NO_EXACT_ROW"))
        self.assertIsNone(r["breakdown"])
        b.prepare(self.db,p,100)
        self.assertEqual(self.review()["outbox"],"STALE_READY")
        self.assertNotIn("secret",json.dumps(self.review()))

    def test_sending_never_proves_receipt(self):
        b.prepare(self.db,self.f.audit(100,{"SOURCE_MISSED":1}),100)
        for state,cid in [("DELIVERY_UNKNOWN",None),("SENT",123456)]:
            self.db.execute("UPDATE audit_hq_outbox SET state=?,comment_id=?",(state,cid))
            r=self.review()
            self.assertEqual(state,r["outbox"])
            self.assertFalse(r["delivery_verified"])
            self.assertNotIn("123456",json.dumps(r))
        self.db.execute("UPDATE audit_hq_outbox SET body='invalid'")
        with self.assertRaises(ValueError):self.review()

    def test_two_runs_unbounded_window_or_no_match(self):
        for t in (100,101):self.f.audit(t,{})
        for a,z in ((99,99),(100,101),(101,100),(70,100),(102,3001),(True,2)):
            with self.assertRaises(ValueError):self.review(a,z)
        self.assertEqual(self.review()["expected_exit"],0)
        self.source.execute("UPDATE audits SET body='{}'")
        with self.assertRaises(ValueError):self.review()

    def test_use_real_context_and_reconcile_counts(self):
        o=ops.Audit()
        o.setUp()
        self.addCleanup(o.tearDown)
        for stamp in [ops.at(7,11),ops.at(19,30)]:
            p=o.audit(stamp)
            self.write(p)
            def review():return b.review_receipt(self.db,self.source,stamp,stamp,stamp)
            r=review()
            self.assertEqual(r["findings"],p["findings"])
            self.assertIsNotNone(r["breakdown"])
            self.assertEqual(r["audit_state"],p["state"])
            p["operational_context"]["sources"]["UST_PAR"]["current"]["findings"]["SOURCE_MISSED"]=123
            self.write(p)
            with self.assertRaises(ValueError):review()

    def test_reject_counterfeit_context(self):
        p=self.f.audit(100,{"SOURCE_BLOCKED":1})
        for key,value in [("finding_count",True),("checked_at",99),("llm_calls",False),
                          ("operational_context",{"scope":"FAKE"}),("execution_authorized",True)]:
            self.write(dict(p,**{key:value}))
            if key=="checked_at":self.source.execute("UPDATE OR REPLACE audits SET at=100 WHERE at=99")
            with self.assertRaises(ValueError):self.review()

    def test_cli_read_only_does_not_fall_into_exchange(self):
        b.prepare(self.db,self.f.audit(100,{"REVIEW_PENDING":1}),100)
        with tempfile.TemporaryDirectory() as td:
            src,dst=(Path(td).resolve()/name for name in ("source","outbox"))
            for db,path in ((self.source,src),(self.db,dst)):path.write_bytes(db.serialize())
            def snapshot():return {x.name:(x.read_bytes(),x.stat().st_mtime_ns) for x in src.parent.iterdir()}
            before=snapshot()
            def run(extra,ok):
                args=["audit_bridge","--audit-db",str(src),"--outbox-db",str(dst),"review-receipt"]+extra
                with patch("sys.argv",args),patch.object(b.os,"umask"),patch.object(b.hq,"GitHub",side_effect=AssertionError),contextlib.redirect_stdout(io.StringIO()) as out:
                    if ok:b.main()
                    else:
                        with self.assertRaises(SystemExit) as err:b.main()
                        self.assertEqual(err.exception.code,2)
                r=json.loads(out.getvalue())
                self.assertEqual(r["state"],"LOCAL_REVIEW_ONLY" if ok else "UNVERIFIED")
                self.assertFalse(r["delivery_verified"])
            run(["--at","99","--through","101"],True)
            run([],False)
            run(["--at","101"],False)
            self.assertEqual(before,snapshot())
            Path(str(src)+"-wal").touch()
            run(["--at","100"],False)

    def test_source_only_no_outbox_or_remote_claim(self):
        self.f.audit(100,{"SOURCE_MISSED":1})
        with tempfile.TemporaryDirectory() as td:
            src=Path(td).resolve()/"audit"
            src.write_bytes(self.source.serialize())
            before=src.read_bytes()
            with patch.object(b.hq,"GitHub",side_effect=AssertionError):
                r=b.review_files(src,None,3000,window=(99,101),audit_only=True)
            self.assertEqual((r["checked_at"],r["expected_exit"],r["outbox"]),(100,2,"NOT_READ"))
            self.assertFalse(r["delivery_verified"] or r["execution_authorized"] or r["trade_authorized"])
            self.assertEqual(src.read_bytes(),before)
            self.assertEqual(list(src.parent.iterdir()),[src])
            for window in (None,(101,101),(99,129)):
                with self.assertRaises(ValueError):
                    b.review_files(src,None,3000,window=window,audit_only=True)
            Path(str(src)+"-wal").touch()
            with self.assertRaises(ValueError):
                b.review_files(src,None,3000,window=(100,100),audit_only=True)

    def test_source_only_cli(self):
        self.f.audit(100,{"SOURCE_MISSED":1})
        with tempfile.TemporaryDirectory() as td:
            src=Path(td).resolve()/"audit"
            src.write_bytes(self.source.serialize())
            args=["audit_bridge","--audit-db",str(src),"--at","100"]
            with patch.object(b.os,"umask"),contextlib.redirect_stderr(io.StringIO()):
                for action in (["prepare"],["review-receipt"],["review-audit","--outbox-db","unused"]):
                    with patch("sys.argv",args+action),self.assertRaises(SystemExit):b.main()
                with patch("sys.argv",args+["review-audit"]),contextlib.redirect_stdout(io.StringIO()) as out:
                    b.main()
                self.assertEqual(json.loads(out.getvalue())["outbox"],"NOT_READ")

    def test_unchanged_exception_checkpoint_is_not_a_delivery(self):
        for at in (99,100):
            b.prepare(self.db,self.f.audit(at,{"SOURCE_MISSED":1}),at)
        before=self.db.total_changes
        r=self.review()
        self.assertEqual((r["checkpoint"],r["outbox"]),("MATCH_CURRENT","NO_EXACT_ROW"))
        self.assertEqual(self.review(99,99)["checkpoint"],"LATER")
        self.assertFalse(r["delivery_verified"])
        self.assertIsNone(r["outbox_digest"])
        self.assertEqual(self.db.total_changes,before)

    def test_legacy_checkpoint_scoped_to_legacy_payload(self):
        p=self.f.audit(100,{"SOURCE_MISSED":1})
        fp=b.core.digest({k:p[k] for k in ("state","findings")})
        self.db.execute("INSERT INTO audit_hq_checkpoint VALUES(1,100,?)",(fp,))
        self.assertEqual(self.review()["checkpoint"],"MATCH_LEGACY")
        self.write(dict(p,hq_delivery_unconfirmed=[]))
        with self.assertRaisesRegex(ValueError,"CHECKPOINT_MISMATCH"):self.review()

    def test_missing_older_and_corrupted_checkpoint(self):
        self.f.audit(100,{})
        self.assertEqual(self.review()["checkpoint"],"ABSENT")
        self.db.execute("INSERT INTO audit_hq_checkpoint VALUES(1,99,'bad')")
        self.assertEqual(self.review()["checkpoint"],"EARLIER")
        self.db.execute("UPDATE audit_hq_checkpoint SET at=100")
        with self.assertRaisesRegex(ValueError,"CHECKPOINT_MISMATCH"):self.review()
        r=b.review_receipt(None,self.source,100,100,3000)
        self.assertEqual(r["checkpoint"],"NOT_READ")

    def test_outbox_digest_is_projected_not_source_or_remote(self):
        row=b.prepare(self.db,self.f.audit(100,{"SOURCE_MISSED":1}),100)
        r=self.review()
        self.assertEqual(r["outbox_digest"],json.loads(row["body"][len(b.PREFIX):])["digest"])
        self.assertNotEqual(r["outbox_digest"],r["digest"])
        self.assertFalse(r["delivery_verified"])
