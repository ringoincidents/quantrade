import unittest
import policy_audit as p
import heartbeat_diagnostic as h
class Governance(unittest.TestCase):
    def test_six_documents_and_four_states(self):
        self.assertEqual(len(p.load()["decisions"]),6)
        self.assertEqual(p.compare()["state"],"UNKNOWN")
        base=dict(live_order_enabled=False,auto_cancel_enabled=False,external_api_enabled=False,runtime_activated=False,authorized_monthly_usd_cents=0,evidence_ref="fixture")
        self.assertEqual(p.compare({**base,"deployed":False})["state"],"NOT_DEPLOYED")
        self.assertEqual(p.compare({**base,"deployed":True,"reference_sha":p.INDEX_SHA})["state"],"MATCH")
        self.assertEqual(p.compare({**base,"deployed":True,"reference_sha":"wrong"})["state"],"MISMATCH")
        self.assertEqual(p.compare({"live_order_enabled":True})["severity"],"A4")
        self.assertEqual(p.compare({"authorized_monthly_usd_cents":1})["severity"],"A4")
    def test_heartbeat_boundaries_and_monitor_loss(self):
        now="2026-11-29T04:30:00Z"
        self.assertEqual(h.age_state("2026-11-29T04:20:00Z",now),"NORMAL")
        self.assertEqual(h.age_state("2026-11-29T04:19:59Z",now),"DELAYED")
        self.assertEqual(h.age_state("2026-11-29T04:15:00Z",now),"SUSPECT")
        self.assertEqual(h.age_state("2026-11-29T04:00:00Z",now),"CRITICAL")
        v=h.assess({"server":now,"scheduler":now},now)
        self.assertEqual(v["signals"]["monitor"],"UNKNOWN")
        self.assertTrue(v["alert_required"])
        self.assertFalse(v["delivery_verified"])
