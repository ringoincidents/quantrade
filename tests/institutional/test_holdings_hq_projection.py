import unittest
from quantrade.institutional.holdings_hq_projection import draft_defect,outcome
class HoldingsContract(unittest.TestCase):
    def test_draft_stable_and_projection_no_false_authority(self):
        args=dict(report_digest="a"*64,incident_scope="PUBLIC_HQ_OUTBOX",evidence_sha="b"*64,now="2026-11-29T04:00:00Z")
        feed=draft_defect(**args);p=feed["proposals"][0];ident=p["proposal_id"]
        self.assertFalse(p["auto_apply"]);self.assertEqual(ident,draft_defect(**{**args,"now":"2026-11-29T05:00:00Z"})["proposals"][0]["proposal_id"])
        row={"external_proposal_id":ident,"receipt_id":"receipt","lab_proposal_id":"proposal","proposal_status":"submitted","reviewed_by":None,"initiative_id":None,"initiative_status":None,"outcome":"HQ_REVIEW_PENDING","work":[],"effectiveness":{"status":"NOT_EVALUATED"}}
        view={"schema":"quantrade_hq_outcomes_v1","source":"LLM_HOLDINGS_HQ","privacy":"authenticated_private_projection","proposals":[row]}
        v=outcome(feed,view,proposal_id=ident)
        self.assertEqual(v["reported_outcome"],"HQ_REVIEW_PENDING");self.assertFalse(v["holdings_acceptance_verified"])
        self.assertEqual(outcome(feed,{**view,"proposals":[row,row]},proposal_id=ident)["state"],"BLOCKED")
        view["proposals"]=[{**row,"outcome":"INITIATIVE_COMPLETED","reviewed_by":"hq","initiative_id":"i","initiative_status":"completed"}]
        self.assertFalse(outcome(feed,view,proposal_id=ident)["defect_closed"])
