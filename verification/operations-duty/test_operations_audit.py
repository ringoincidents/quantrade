import tempfile,unittest,sqlite3
from pathlib import Path
from urllib.error import HTTPError
from unittest.mock import patch
import contextlib, io, json
import duty as core
import public_duty as pub
import operations_audit as a
from test_handoff import fixture
from test_public_duty import at
class Audit(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"source.sqlite"
        self.db=core.open_db(self.path);pub.init(self.db)
        pub.tick(self.db,at(7,10),fixture)
    def tearDown(self):self.db.close();self.tmp.cleanup()
    def audit(self,now):
        r=a.open_readonly(self.path)
        try:
            r.execute("BEGIN");return a.audit(r,now)
        finally:r.close()
    def test_healthy_and_read_only(self):
        self.assertEqual(self.audit(at(7,11))["state"],"PASS")
        r=a.open_readonly(self.path)
        try:
            with self.assertRaises(sqlite3.OperationalError):r.execute("DELETE FROM public_jobs")
        finally:r.close()
    def test_missing_and_stale(self):
        p=self.audit(at(19,30))
        self.assertEqual(p["findings"]["SCHEDULE_MISSING"],2)
        self.assertIn("SCHEDULER_STALE",p["findings"])
        self.assertIn("HOURLY_REPORT_MISSING",p["findings"])
    def test_corrupt_source(self):
        with self.db:self.db.execute("UPDATE public_jobs SET digest='x' WHERE sop='UST_PAR'")
        p=self.audit(at(7,11))
        self.assertIn("SOURCE_ARTIFACT_INVALID",p["findings"])
        self.assertIn("SOURCE_STAGE_LINK_INVALID",p["findings"])
    def test_incomplete_handoff(self):
        with self.db:self.db.execute("DELETE FROM duty_handoffs WHERE sop='UST_PAR' AND stage='COMPARE'")
        p=self.audit(at(7,14))
        self.assertIn("HANDOFF_INCOMPLETE",p["findings"])
        self.assertIn("HANDOFF_LINK_INVALID",p["findings"])
    def test_forged_completion_without_source(self):
        with self.db:self.db.execute("UPDATE public_jobs SET state='BLOCKED' WHERE sop='BLS_V1'")
        self.assertIn("COMPLETION_WITHOUT_SOURCE",self.audit(at(7,11))["findings"])
    def test_report_and_review(self):
        with self.db:
            self.db.execute("UPDATE public_reports SET digest='bad'")
            self.db.execute("INSERT INTO duty_reviews VALUES('UST_PAR',?,'REVISED',?,'PENDING_GOVERNANCE')",(at(7,5),at(7,10)))
        p=self.audit(at(7,11))
        self.assertIn("REVIEW_PENDING",p["findings"])
        # Current report belongs to the initial partial hour; audit it after next hour.
        pub.tick(self.db,at(8),fixture)
        with self.db:self.db.execute("UPDATE public_reports SET digest='bad' WHERE hour=?",(at(8),))
        self.assertIn("HOURLY_REPORT_INVALID",self.audit(at(8,1))["findings"])
    def test_separate_ledger(self):
        p=self.audit(at(7,11));dst=Path(self.tmp.name)/"audit.sqlite"
        a.save(dst,p);a.save(dst,p)
        d=sqlite3.connect(dst)
        try:self.assertEqual(d.execute("SELECT count(*) FROM audits").fetchone()[0],1)
        finally:d.close()
    def test_coverage_is_not_elapsed_acceptance(self):
        v=self.audit(at(7,11))["coverage_evidence"]
        self.assertEqual(v["observed_span_seconds"],0)
        self.assertFalse(v["actual_elapsed_verified"])
        self.assertFalse(v["independent_acceptance"])
    def test_stage_chronology_and_future_period(self):
        with self.db:
            self.db.execute("UPDATE duty_handoffs SET at=? WHERE sop='UST_PAR' AND stage='ASSURE'",(at(7,11),))
        self.assertIn("DEPENDENCY_VIOLATION",self.audit(at(7,11))["findings"])
        # Even a valid payload digest cannot attest a future period.
        end=at(7,11)+86400
        p={"kind":"DAILY","period_start":end-86400,"period_end":end,"created_at":end,
           "trade_authorized":False,"llm_calls":0,"expected_source_jobs":4,"all_completed":False}
        with self.db:
            self.db.execute("INSERT INTO duty_period_reports(kind,period_end,created,body,digest) VALUES(?,?,?,?,?)",("DAILY",end,end,a.canon(p),a.digest(p)))
        self.assertIn("PERIOD_REPORT_INVALID",self.audit(at(7,11))["findings"])
    def test_conflicting_same_time_audit(self):
        p=self.audit(at(7,11));dst=Path(self.tmp.name)/"audit.sqlite"
        a.save(dst,p)
        with self.assertRaisesRegex(ValueError,"AUDIT_TIMESTAMP_CONFLICT"):
            a.save(dst,{**p,"state":"EXCEPTION"})
    def test_no_activation_claim(self):
        with self.db:self.db.execute("DELETE FROM public_meta WHERE k='coverage_start'")
        result=self.audit(at(7,11))
        self.assertIn("COVERAGE_UNVERIFIED",result["findings"])
        self.assertEqual(result["operational_context"]["scope"],"UNVERIFIED")
        self.assertEqual(result["operational_context"]["sources"],{})
        self.assertIsNone(result["operational_context"]["pending_reviews"])
    def test_unknown_count_and_metadata(self):
        import hq_bridge as h
        h.init(self.db)
        with self.db:
            for n in (1,2):
                self.db.execute("INSERT INTO hq_outbox VALUES(?,?,?,'DELIVERY_UNKNOWN',NULL,?)",(str(n)*64,at(n),"not exported",at(n)+1))
        v=self.audit(at(7,11))
        self.assertEqual(v["findings"]["HQ_DELIVERY_UNCERTAIN"],2)
        self.assertEqual(v["audit_execution"],"COMPLETED")
        self.assertEqual(len(v["hq_delivery_unconfirmed"]),2)
        self.assertNotIn("not exported",a.canon(v))
    @staticmethod
    def failure(sop,now):
        if sop=="UST_PAR":
            raise HTTPError("https://invalid.example",503,"private detail",{},None)
        return fixture(sop,now)

    def test_recovered_source_does_not_clear_findings_or_review(self):
        import hq_bridge, audit_bridge
        # Five failures followed by three good runs of each source. Also
        # create every intervening hourly report so the expected 22 is exact.
        start=at(7,10)
        now=start+96*3600
        for hour in range(1,97):
            pub.tick(self.db,start+hour*3600,self.failure if hour<=60 else fixture)
        hq_bridge.init(self.db)
        with self.db:
            self.db.execute("INSERT INTO hq_outbox VALUES(?,?,?,'DELIVERY_UNKNOWN',NULL,?)",
                            ("1"*64,at(7),"private detail",at(7,10)))
        result=self.audit(now)
        self.assertEqual(result["state"],"EXCEPTION")
        self.assertEqual(result["finding_count"],22)
        self.assertEqual(result["findings"],{"SOURCE_BLOCKED":5,"STAGE_BLOCKED":15,
                                              "REVIEW_PENDING":1,"HQ_DELIVERY_UNCERTAIN":1})
        ctx=result["operational_context"]
        ust=ctx["sources"]["UST_PAR"]
        self.assertEqual(ust["status"],"RECOVERED_LOCAL")
        self.assertEqual(ust["consecutive_completions"],3)
        self.assertEqual(ust["last_failure_due"],at(7,5)+60*3600)
        self.assertEqual(ust["last_completed_due"],now-300)
        self.assertEqual(ust["historical"]["source_failure_reasons"],{"HTTPError":5})
        self.assertEqual(ust["historical"]["dependency_blocks"],15)
        self.assertEqual(ust["current"]["findings"],{})
        self.assertEqual(ctx["pending_reviews"],5)
        self.assertEqual(ctx["sources"]["BLS_V1"]["status"],"COMPLETED_LOCAL")
        self.assertEqual(ctx["other_findings"],{"REVIEW_PENDING":1,"HQ_DELIVERY_UNCERTAIN":1})
        self.assertIn("HQ_RECEIPT",ctx["operational_verification_required"])
        self.assertIn("GOVERNANCE_REVIEW",ctx["operational_verification_required"])
        self.assertFalse(result["source_independently_verified"])
        self.assertNotIn("private detail",a.canon(result))
        # Additive local details must not alter v1 HQ message/fingerprint.
        original={k:v for k,v in result.items() if k!="operational_context"}
        self.assertEqual(audit_bridge.project(result,now),audit_bridge.project(original,now))
        dst=Path(self.tmp.name)/"audit.sqlite"
        out=io.StringIO()
        with patch.object(a.time,"time",return_value=now), contextlib.redirect_stdout(out), patch.object(
                a.sys,"argv",["operations_audit.py","--source-db",str(self.path),"--audit-db",str(dst)]):
            self.assertEqual(a.entrypoint(),2)
        self.assertEqual(json.loads(out.getvalue()),result)
        ledger=a.open_readonly(dst)
        try:
            self.assertEqual(a.verified(*ledger.execute("SELECT body,digest FROM audits").fetchone()),result)
        finally:ledger.close()
        self.assertEqual(self.audit(now),result)

    def test_current_failure_redaction_and_dependency_evidence(self):
        pub.tick(self.db,at(19,10),self.failure)
        with self.db:
            self.db.execute("UPDATE public_jobs SET reason='private detail' WHERE state='BLOCKED'")
            self.db.execute("UPDATE duty_handoffs SET reason='private detail' WHERE state='BLOCKED' AND stage='COMPARE'")
        # The bound on public samples must not truncate the operational counts.
        with patch.object(a,"SAMPLE_LIMIT",1):
            result=self.audit(at(19,11))
        self.assertEqual(len(result["samples"]),1)
        ust=result["operational_context"]["sources"]["UST_PAR"]
        self.assertEqual(ust["status"],"CURRENT_FAILURE")
        self.assertEqual(ust["current"]["findings"],{"SOURCE_BLOCKED":1,"STAGE_BLOCKED":3})
        self.assertEqual(ust["current"]["dependency_blocks"],2)
        self.assertEqual(ust["current"]["source_failure_reasons"],{"OTHER":1})
        self.assertEqual(ust["consecutive_completions"],0)
        self.assertNotIn("private detail",a.canon(result))

    def test_recovery_requires_latest_scheduled_slot_and_fresh_heartbeat(self):
        pub.tick(self.db,at(19,10),self.failure)
        pub.tick(self.db,at(7,10,29),fixture)
        def source(now):
            return self.audit(now)["operational_context"]["sources"]["UST_PAR"]
        self.assertEqual(source(at(7,11,29))["status"],"RECOVERED_LOCAL")
        self.assertEqual(source(at(7,26,29))["status"],"UNVERIFIED")
        pub.tick(self.db,at(19,4,29),fixture)
        self.assertEqual(source(at(19,6,29))["status"],"PENDING")
        missed=source(at(19,21,29))
        self.assertEqual(missed["status"],"CURRENT_FAILURE")
        self.assertEqual(missed["current"]["findings"],{"SCHEDULE_MISSING":1})
        self.assertEqual(missed["consecutive_completions"],0)

    def test_collection_alone_cannot_confirm_recovery(self):
        pub.tick(self.db,at(19,10),self.failure)
        now=at(7,10,29)
        pub.plan(self.db,now)
        pub.run_ready(self.db,now,fixture)
        def source():
            return self.audit(now)["operational_context"]["sources"]["UST_PAR"]
        self.assertEqual(source()["status"],"PENDING")
        pub.handoff.tick(self.db,now)
        with self.db:
            self.db.execute("UPDATE duty_handoffs SET digest='bad' WHERE sop='UST_PAR' AND due=? AND stage='HANDOFF'",(now-300,))
        self.assertEqual(source()["status"],"CURRENT_FAILURE")
        self.assertIn("STAGE_ARTIFACT_INVALID",source()["current"]["findings"])

    def test_late_finish_and_premature_stage_do_not_count_as_completion(self):
        now=at(9,6)
        with self.db:
            self.db.execute("UPDATE public_jobs SET finished=? WHERE sop='UST_PAR'",(now,))
        ust=self.audit(now)["operational_context"]["sources"]["UST_PAR"]
        self.assertEqual(ust["status"],"CURRENT_FAILURE")
        self.assertIsNone(ust["last_completed_due"])
        self.assertEqual(ust["current"]["findings"],{"SOURCE_ARTIFACT_INVALID":1,"STAGE_METADATA_INVALID":3})

    def test_entrypoint_failure_distinct(self):
        out=io.StringIO()
        with patch.object(a,"main",side_effect=OSError("secret")),contextlib.redirect_stderr(out):
            self.assertEqual(a.entrypoint(),1)
        self.assertEqual(json.loads(out.getvalue())["state"],"EXECUTION_FAILED")
        self.assertNotIn("secret",out.getvalue())
if __name__=="__main__":unittest.main()
