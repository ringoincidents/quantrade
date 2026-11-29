import unittest
import ips_diagnostic as ips
from risk_demo import scenario

class IPSReferenceTests(unittest.TestCase):
    def test_approved_reference_and_emergency_stress(self):
        p=ips.load()
        self.assertFalse(p["policy"]["runtime_activation_authorized"])
        self.assertEqual(p["allocation_bps"]["cash"],2000)
        self.assertEqual(p["ai_budget"]["authorized_monthly_usd_cents"],0)
        returns={k:(0 if k=="cash" else -3000) for k in p["allocation_bps"]}
        result=ips.stress_bucket_returns(returns)
        self.assertEqual(result["hypothetical_loss_bps"],"2400")
        self.assertEqual(result["comparable_stage"],"EMERGENCY")
        self.assertFalse(result["actual_portfolio"])
        self.assertFalse(result["order_authorized"])
    def test_inclusive_boundaries(self):
        for n,w in [(499,"NORMAL"),(500,"WATCH"),(800,"CAUTION"),(1200,"DEFENSIVE"),(1500,"SPECIAL_REVIEW"),(1800,"EMERGENCY")]:
            self.assertEqual(ips.drawdown_stage(n)["stage"],w)
    def test_limits_and_risk_veto(self):
        heads={k:1000 for k in ("issuer","sector","theme","cash_after_costs","aggregate_risk","liquidity")}
        args={"stress_loss_bps":2000,"existing_pending_bps":0,"case_risk_consumed_bps":0,"headrooms_bps":heads,"lookthrough_verified":True}
        v=ips.ceiling("normal",**args)
        self.assertEqual(v["additional_ceiling_bps"],250)
        self.assertFalse(v["risk_clearance"])
        args["existing_pending_bps"]=100
        self.assertEqual(ips.ceiling("normal",**args)["additional_ceiling_bps"],150)
        self.assertEqual(scenario("correlation-veto")["risk"]["status"],"VETO")
        self.assertIsNone(ips.ceiling("normal",**args,risk_veto=True)["additional_ceiling_bps"])
        args["headrooms_bps"]={}
        self.assertEqual(ips.ceiling("normal",**args)["state"],"BLOCKED")
