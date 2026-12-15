import unittest
from scenario_risk_adapter import remaining_orders
import ips_diagnostic as ips
class RiskAdapter(unittest.TestCase):
    def test_partial_fill_not_counted_twice_and_unknown_blocked(self):
        at="2026-11-27T15:00:00Z"
        part={"issuer":"A","sector":"TECH","themes":["AI"],"weight_bps":10000}
        asset={"asset":"A","kind":"DIRECT","category":"normal","leveraged_inverse":False,"lookthrough":[part]}
        o={**asset,"order_id":"b","state":"PARTIAL","side":"BUY","as_of":at,"quantity":"10","filled_quantity":"4","currency":"USD","limit_price":"1","remaining_max_fee":"0"}
        snap={"environment":"SCENARIO","as_of":at,"fill_coverage_complete":True,"reconciled_fills":{"b":"4"},"orders":[o],"fx_as_of":at,"fx_usd_krw":"1000",
            "nav_krw":"1000000","cash_krw":"996000","holdings_complete":True,"pending_complete":True,"holdings":[{**asset,"value_krw":"4000"}]}
        orders=remaining_orders(snap)
        self.assertEqual(orders[0]["remaining_notional_krw"],"6000")
        from decimal import Decimal
        self.assertEqual(Decimal(ips.aggregate_exposure(snap,orders,environment="SCENARIO")["asset_gross_bps"]["A"]),100)
        with self.assertRaises(ValueError):remaining_orders({**snap,"reconciled_fills":{"b":"3"}})
        with self.assertRaises(ValueError):remaining_orders({**snap,"fx_as_of":"2026-11-26T15:00:00Z"})
