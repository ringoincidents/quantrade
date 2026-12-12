import unittest
from decimal import Decimal
import benchmark_reference as b
import ips_diagnostic as ips
class Benchmark(unittest.TestCase):
    def test_policy_sleeves_fx_and_environment(self):
        plan={"environment":"SCENARIO","policy_sha":ips.POLICY_BLOB,"base_currency":"KRW","rebalance":"EACH_DECLARED_PERIOD_START","registered_at":"2026-01-01T00:00:00Z",
          "sleeves":[{"id":k,"sleeve":k,"index":"fixture:"+k,"market":"KR" if k=="cash" else "US","currency":"KRW" if k=="cash" else "USD","hedge":"NONE","weight_bps":w} for k,w in ips.load()["allocation_bps"].items()]}
        row={"environment":"SCENARIO","start":"2026-01-02T00:00:00Z","end":"2026-02-02T00:00:00Z","usd_krw_return_fraction":"0.10","total_returns":{x["id"]:{"index":x["index"],"currency":x["currency"],"kind":"TOTAL_RETURN","return_fraction":"0" if x["id"]=="cash" else "0.10"} for x in plan["sleeves"]}}
        portfolio={"environment":"SCENARIO","periods":[{"start":row["start"],"end":row["end"],"return_fraction":"0.2"}]}
        v=b.compare(plan,[row],portfolio,expected_plan_sha=b.fingerprint(plan))
        self.assertEqual(Decimal(v["benchmark_return_fraction"]),Decimal("0.168"))
        self.assertEqual(Decimal(v["arithmetic_excess_fraction"]),Decimal("0.032"))
        self.assertFalse(v["actual_benchmark"])
        portfolio["environment"]="LIVE"
        with self.assertRaises(ValueError):b.compare(plan,[row],portfolio,expected_plan_sha=b.fingerprint(plan))
        plan["environment"]="LIVE"
        self.assertEqual(b.compare(plan,[row],portfolio,expected_plan_sha=b.fingerprint(plan))["reason"],"BENCHMARK_NOT_APPROVED")
    def test_economic_cost_no_double_count(self):
        base={"environment":"SCENARIO","currency":"KRW","basis":"CASH_PAID"}
        rows=[{**base,"id":"a","amount":"100","category":"OPERATING","included_in_nav":True},{**base,"id":"b","amount":"50","category":"OPERATING","included_in_nav":False},{**base,"id":"c","amount":"20","category":"RD","included_in_nav":False}]
        v=b.economic_result("200",rows,environment="SCENARIO")
        self.assertEqual(v["operating_net"],"150")
        self.assertEqual(v["rd_inclusive_net"],"130")
        with self.assertRaises(ValueError):b.economic_result("200",rows+[rows[0]],environment="SCENARIO")
