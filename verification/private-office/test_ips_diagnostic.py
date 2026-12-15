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

    def test_integer_lot_and_pending_exposure(self):
        heads={k:1000 for k in ("issuer","sector","theme","cash_after_costs","aggregate_risk","liquidity")}
        v=ips.lot_ceiling("normal",nav_krw="5000000",unit_cost_krw="70000",minimum_lot=1,requested_units=2,stress_loss_bps=2000,existing_pending_bps=0,case_risk_consumed_bps=0,headrooms_bps=heads,lookthrough_verified=True)
        self.assertEqual(v["maximum_units"],1)
        self.assertFalse(v["requested_fits"])
        self.assertFalse(v["order_authorized"])
    def test_flow_adjusted_drawdown(self):
        import performance_view as p
        v=p.evaluate(p.fixture(),currency="KRW",scope="FULL_NAV",flow_coverage_confirmed=True)
        self.assertEqual(ips.drawdown_from_marks(v)["stage"],"NORMAL")


    def test_lookthrough_pending_buys_and_sell_no_credit(self):
        part=lambda issuer,w:{"issuer":issuer,"sector":"TECH","themes":["AI"],"weight_bps":w}
        direct={"asset":"A","kind":"DIRECT","category":"normal","leveraged_inverse":False,"lookthrough":[part("A",10000)]}
        etf={"asset":"E","kind":"ETF","category":"normal","leveraged_inverse":False,"broad_diversified":True,"lookthrough":[part("A",5000),part("B",5000)]}
        snap={"nav_krw":"1000000","cash_krw":"800000","holdings_complete":True,"pending_complete":True,
              "holdings":[{**direct,"value_krw":"50000"},{**etf,"value_krw":"150000"}]}
        orders=[{**direct,"order_id":"b1","state":"OPEN_VERIFIED","side":"BUY","remaining_notional_krw":"10000","max_cost_krw":"100"},
                {**direct,"order_id":"b2","state":"OPEN_VERIFIED","side":"BUY","remaining_notional_krw":"10000","max_cost_krw":"100"},
                {**direct,"order_id":"s1","state":"OPEN_VERIFIED","side":"SELL","remaining_notional_krw":"50000","max_cost_krw":"100"}]
        v=ips.aggregate_exposure(snap,orders,environment="SCENARIO")
        from decimal import Decimal
        self.assertEqual(Decimal(v["exposures_bps"]["issuer"]["A"]),1450)
        self.assertEqual(Decimal(v["asset_gross_bps"]["A"]),700)
        self.assertEqual(Decimal(v["cash_after_pending_krw"]),779800)
        self.assertIn("issuer:A",v["breaches"]);self.assertIn("theme:AI",v["breaches"])
        self.assertFalse(v["risk_clearance"])
        self.assertEqual(ips.aggregate_exposure(snap,orders+[orders[0]],environment="SCENARIO")["state"],"BLOCKED")
        self.assertEqual(ips.aggregate_exposure({**snap,"pending_complete":False},orders,environment="SCENARIO")["state"],"BLOCKED")
        self.assertEqual(ips.aggregate_exposure(snap,orders,environment="LIVE")["state"],"BLOCKED")
