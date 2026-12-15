import unittest,sqlite3
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
import defect_reference as d
import holdings_return as h
from quantrade.institutional.holdings_hq_projection import draft_defect
class Return(unittest.TestCase):
    def test_transport_and_canonical_completion_separate(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close);d.init(db)
        at="2026-11-29T04:00:00Z"
        d.discover(db,ident="a",fingerprint="f",severity="A2",scope="PUBLIC_HQ_OUTBOX",owner="owner",at=at,evidence_sha="b"*64,environment="SCENARIO")
        feed=draft_defect(report_digest="a"*64,incident_scope="PUBLIC_HQ_OUTBOX",evidence_sha="b"*64,now=at);pid=feed["proposals"][0]["proposal_id"]
        row={"external_proposal_id":pid,"receipt_id":"receipt","lab_proposal_id":"proposal","proposal_status":"approved","reviewed_by":"hq","initiative_id":"i","outcome":"INITIATIVE_COMPLETED","work":[{"mission_id":"m"}],"effectiveness":{"status":"NOT_EVALUATED"}}
        remote={"schema":"quantrade_hq_outcomes_v1","source":"LLM_HOLDINGS_HQ","privacy":"authenticated_private_projection","proposals":[row]}
        kw=dict(proposal_id=pid,at=at,environment="SCENARIO")
        self.assertEqual(h.record(db,"a",feed,remote,**kw)["state"],"INITIATIVE_REPORTED")
        witness={"receipt_id":"receipt","lab_proposal_id":"proposal","initiative_id":"i","work":[{"mission_id":"m","owner":"seat:a","work_ids":["w"],"artifact_ids":["art"],"reviewed":True,"completed":True}]}
        v=h.record(db,"a",feed,remote,canonical=witness,**kw)
        self.assertEqual(v["state"],"CANONICAL_WORK_COMPLETED_SCENARIO");self.assertFalse(v["effectiveness_verified"])
        self.assertEqual(h.record(db,"a",feed,remote,canonical=witness,**kw),v)
        self.assertEqual(db.execute("SELECT state FROM audit_defect_reference").fetchone()[0],"OPEN")
        with self.assertRaises(ValueError):h.record(db,"a",feed,remote,canonical={**witness,"receipt_id":"wrong"},**kw)
        with self.assertRaises(ValueError):h.record(db,"a",feed,remote,**{**kw,"environment":"LIVE"})
