import tempfile
import unittest
from pathlib import Path
from datetime import date,datetime,timezone
from quantrade.institutional import sop_schedule as s
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.organization import OrganizationRuntime

class SOPIntegrationTests(unittest.TestCase):
    def test_policy_baseline(self):
        self.assertEqual(len(s.load_baseline()["decisions"]),6)
    def test_regular_windows_and_dst(self):
        d=date(2026,12,8)
        kr={r["sop"]:r for r in s.session_plan("XKRX",d)}
        us={r["sop"]:r for r in s.session_plan("XNYS",d)}
        def k(r):return datetime.fromisoformat(r["window_start"]).astimezone(s.KST).strftime("%H:%M")
        self.assertEqual(k(kr["PRECHECK"]),"07:00")
        self.assertEqual(k(kr["FIRST_REVIEW"]),"09:20")
        self.assertEqual(k(kr["RECONCILE"]),"14:30")
        self.assertEqual(kr["PRECHECK"]["calendar_state"],"CALENDAR_UNVERIFIED")
        self.assertEqual(k(us["PRECHECK"]),"21:30")
        self.assertEqual(k(us["OPEN"]),"23:30")
        self.assertEqual(k(us["CLOSE"]),"06:00")
        self.assertIsNone(us["CLOSE_DATA"]["window_start"])
        self.assertEqual(us["CLOSE_DATA"]["trigger"],"VERIFIED_CLOSE")
        u={r["sop"]:r for r in s.session_plan("XNYS",date(2027,7,6))}
        self.assertEqual(k(u["OPEN"]),"22:30")
        self.assertEqual(s.session_plan("XNYS",date(2027,12,24)),[])
        h={r["sop"]:r for r in s.session_plan("XNYS",date(2026,12,24))}
        self.assertEqual(k(h["CLOSE"]),"03:00")
    def test_periods_and_events(self):
        rows=s.due_inventory(date(2026,12,1),date(2026,12,31),datetime(2026,12,31,23,tzinfo=timezone.utc))
        self.assertEqual(len(rows),len({r["key"] for r in rows}))
        self.assertEqual(len({r["sop"] for r in rows if r["scope"]=="WEEKLY"}),7)
        self.assertEqual(len([r for r in rows if r["scope"]=="MONTHLY"]),4)
        self.assertEqual(len([r for r in rows if r["sop"]=="QUARTER_REBALANCE"]),1)
        self.assertEqual(len([r for r in rows if r["scope"]=="ANNUAL_TOPIC"]),1)
        self.assertTrue(all(r["admission"]=="BLOCKED_REFERENCE_ONLY" and not r["order_authorized"] for r in rows))
        at=datetime(2026,12,8,tzinfo=timezone.utc)
        c=s.case_reference("CASE-1",at)
        self.assertEqual(len(c),10)
        self.assertEqual(c[-1]["predecessor_key"],c[-2]["key"])
        e=s.event_candidate("RELEASE","US","ID1",at,"fixture")
        self.assertEqual(e["trigger"],"EVENT_REFERENCE")
        with self.assertRaises(ValueError):s.event_candidate("ORDER","US","ID1",at,"fixture")
    def test_durable_idempotency_and_no_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=str(Path(tmp)/"work.sqlite")
            day=date(2026,12,8);now=datetime(2026,12,8,11,tzinfo=timezone.utc)
            k=InstitutionalKernel(db);o=OrganizationRuntime(k)
            a=s.stage_due_references(o,day,day,now)
            self.assertGreater(a["registered"],0)
            audit=s.reconcile_schedule(o,day,day,now)
            self.assertEqual(audit["registration_counts"]["REGISTERED_BLOCKED"],a["registered"])
            self.assertEqual(audit["verified_completed"],0)
            self.assertEqual(a["verified_completed"],0)
            self.assertTrue(k.verify_ledger_chain())
            k.close()
            k=InstitutionalKernel(db);o=OrganizationRuntime(k)
            b=s.stage_due_references(o,day,day,now)
            self.assertEqual(a,b)
            self.assertEqual(k.conn.execute("SELECT count(*) FROM work_orders WHERE status='OPEN'").fetchone()[0],0)
            eid=o.create_employee("MACRO","analyst","fixture")
            self.assertIsNone(o.claim_office_work_order(eid,worker_id="test"))
            wid=a["work"][0]["work_order_id"]
            with self.assertRaises(ValueError):o.complete_employee_work(employee_id=eid,work_order_id=wid,task_id="fake")
            self.assertTrue(k.verify_ledger_chain())
            k.close()

    def test_local_receipt_stays_blocked_and_deduplicates(self):
        from unittest.mock import patch
        day=date(2026,12,8)
        now=datetime(2026,12,8,12,tzinfo=timezone.utc)
        k=InstitutionalKernel()
        try:
            o=OrganizationRuntime(k)
            occ=next(r for r in s.period_plan(day) if r["sop"]=="EVENING")
            wid=o.stage_sop_reference(occ)
            receipt={"schema":"QT-SOP-LOCAL-RECEIPT-v1","review_sha256":"a"*64,
                "broker_sha256":"b"*64,"market_sha256":"c"*64,
                "observed_at":"2026-12-08T11:26:46+00:00",
                "state":"REFERENCE_ONLY_BLOCKED_DECISION"}
            with patch("quantrade.institutional.organization.datetime",wraps=datetime) as clock:
                clock.now.return_value=now
                first=o.record_sop_local_receipt(wid,receipt)
                self.assertEqual(first,o.record_sop_local_receipt(wid,receipt))
                with self.assertRaises(ValueError):
                    o.record_sop_local_receipt(wid,{**receipt,"broker_sha256":"d"*64})
                with self.assertRaises(ValueError):
                    o.record_sop_local_receipt(wid,{**receipt,"observed_at":"2026-12-09T11:26:46+00:00"})
            audit=s.reconcile_schedule(o,day,day,now)
            self.assertEqual(audit["local_reference_receipts"],1)
            self.assertEqual(audit["verified_completed"],0)
            self.assertEqual(k.conn.execute("SELECT status FROM work_orders WHERE work_order_id=?",(wid,)).fetchone()[0],"BLOCKED")
            self.assertTrue(k.verify_ledger_chain())
        finally:k.close()
