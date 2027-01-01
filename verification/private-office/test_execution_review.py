"""Offline proof of one bound execution, independent of the public ten-row window."""
from contextlib import closing
from datetime import datetime
import hashlib,json,sqlite3,tempfile,time,unittest
from pathlib import Path
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.organization import OrganizationRuntime
import sop_due_runner as runner
import sop_status_publish as pub

def exercise(path,fail=False):
    now=datetime.fromisoformat("2026-12-08T21:31:00+09:00")
    def loader(_):
        if fail:raise ValueError("private failure")
        return None,None
    k=InstitutionalKernel(str(path))
    try:
        org=OrganizationRuntime(k)
        runner.run(org,now,input_loader=loader,track_execution=True)
        run_id=k.conn.execute("SELECT aggregate_id FROM ledger_events WHERE event_type='SOP_EXECUTION_STARTED' ORDER BY ledger_id LIMIT 1").fetchone()[0]
        if not fail and runner.run(org,now,input_loader=loader,track_execution=True)["new_attempts"]:
            raise AssertionError("duplicate attempt")
    finally:k.close()
    return run_id

def lookup(path,rid):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("PRAGMA trusted_schema=OFF")
        c.execute("BEGIN")
        return pub.local_execution_receipt(c,rid,int(time.time()))

class Review(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db=Path(t.name)/"k.sqlite"

    def test_one_restart_chain_and_no_export(self):
        rid=exercise(self.db)
        r=lookup(self.db,rid)
        self.assertEqual(r,lookup(self.db,rid))
        self.assertTrue(r["terminal_recorded"])
        self.assertEqual(r["state"],"BLOCKED")
        self.assertFalse(r["handoff_accepted"] or r["order_authorized"])
        self.assertNotIn(rid,json.dumps(r))
        with closing(sqlite3.connect(self.db)) as c:
            raw=c.execute("""SELECT a.metadata_json FROM artifacts a JOIN ledger_events e
            ON a.artifact_id=json_extract(e.payload,'$.artifact_id')
            WHERE e.aggregate_id=? AND e.event_type='SOP_EXECUTION_RECORDED'""",(rid,)).fetchone()[0]
            self.assertEqual(r["result_sha256"],hashlib.sha256(raw.encode()).hexdigest())
            self.assertNotIn(json.loads(raw)["sop_key"],json.dumps(r))
            with c:c.execute("UPDATE artifacts SET metadata_json='{}'")
        with self.assertRaises((ValueError,KeyError)):lookup(self.db,rid)

    def test_failed_attempt_has_no_result(self):
        rid=exercise(self.db,True)
        r=lookup(self.db,rid)
        self.assertIsNone(r["result_sha256"])
        self.assertEqual(r["state"],"FAILED")
        self.assertTrue(r["terminal_recorded"])
        self.assertNotIn("private",json.dumps(r))

    def test_no_substitute_or_broken_chain(self):
        rid=exercise(self.db)
        with self.assertRaises(ValueError):lookup(self.db,"unknown")
        with closing(sqlite3.connect(self.db)) as c:
            with c:c.execute("UPDATE ledger_events SET event_hash='x' WHERE ledger_id=(SELECT min(ledger_id) FROM ledger_events)")
        with self.assertRaisesRegex(ValueError,"LEDGER_INTEGRITY"):lookup(self.db,rid)
