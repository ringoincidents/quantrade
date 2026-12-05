import unittest
from decimal import Decimal
import attribution_reference as a
from benchmark_reference import fingerprint
class Attribution(unittest.TestCase):
    def test_link_and_residual(self):
        p={"environment":"SCENARIO","method":"PRIOR_WEALTH_ADDITIVE_V1","dividends":"EXCLUDED_FROM_OTHER_COMPONENTS","base_currency":"KRW","registered_at":"2026-01-01T00:00:00Z"}
        rows=[]
        for d,r in ((2,"0.1"),(3,"-0.1")):
            rows.append({"start":f"2026-01-0{d}T00:00:00Z","end":f"2026-01-0{d+1}T00:00:00Z","environment":"SCENARIO","return_fraction":r,"components":{k:"0.02" if k=="market" else "0" for k in a.COMPONENTS},"strategy_contributions":{"fixture":r}})
        v=a.link(p,rows,expected_sha=fingerprint(p))
        self.assertEqual(Decimal(v["total_return"]),Decimal("-0.01"))
        self.assertEqual(sum(map(Decimal,v["factor_contributions"].values())),Decimal("-0.01"))
        self.assertEqual(sum(map(Decimal,v["strategy_contributions"].values())),Decimal("-0.01"))
        with self.assertRaises(ValueError):a.link(p,[rows[0],{**rows[1],"environment":"LIVE"}],expected_sha=fingerprint(p))
    def test_replacement_cost_bound(self):
        base={"environment":"SCENARIO","currency":"KRW","horizon_days":365,"as_of":"2026-01-01T00:00:00Z"}
        old={**base,"lower_return":"0.01","upper_return":"0.05"}
        new={**base,"lower_return":"0.12","upper_return":"0.2"}
        costs={k:"0.002" for k in ("commission","spread_slippage","fx","incremental_tax","other_execution")}
        self.assertEqual(a.replacement(old,new,costs)["state"],"RESEARCH_CANDIDATE")
        self.assertEqual(a.replacement(old,new,{**costs,"incremental_tax":None})["state"],"DEFER")
        self.assertFalse(a.replacement(old,new,costs)["automatic_trade"])
