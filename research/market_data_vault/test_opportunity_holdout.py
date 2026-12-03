import unittest
from opportunity_holdout import evaluate,RULES
from feature_bridge import Blocked

class OCHoldoutTests(unittest.TestCase):
    def row(self,day,signal,ret):
        t=f"2025-01-{day:02d}T06:30:00Z"
        return dict(asset="DEMO",decision_at=t,features_available_at=t,horizon=3,
                    signals={k:signal if k=="TRS" else None for k in RULES},
                    outcome=None if ret is None else dict(entry_at=f"2025-01-{day+1:02d}T00:00:00Z",
                        exit_at=f"2025-01-{day+3:02d}T06:30:00Z",total_return=ret,benchmark_return=.01,mae=-.05))
    def calc(self,rows):
        return evaluate(rows,horizon=3,start="2025-01-01T00:00:00Z",end="2025-02-01T00:00:00Z",roundtrip_cost=.003)
    def test_baseline_and_censor(self):
        r=self.calc([self.row(2,True,.04),self.row(3,False,-.02),self.row(4,True,None)])
        self.assertFalse(r["adopted"])
        g=r["results"]["TRS"]
        self.assertAlmostEqual(g["selected"]["excess_mean"],.027)
        self.assertAlmostEqual(g["control"]["net_mean"],-.023)
        self.assertEqual(g["censored"],1)
        self.assertEqual(r["results"]["CIS"]["unknown"],3)
    def test_duplicate(self):
        r=self.row(2,True,.04)
        with self.assertRaisesRegex(Blocked,"DUPLICATE"):self.calc([r,r])
    def test_future_feature(self):
        r=self.row(2,True,.04);r["features_available_at"]="2025-01-03T00:00:00Z"
        with self.assertRaisesRegex(Blocked,"FUTURE_FEATURE"):self.calc([r])
    def test_cross_split(self):
        r=self.row(2,True,.04);r["outcome"]["exit_at"]="2025-02-02T00:00:00Z"
        with self.assertRaisesRegex(Blocked,"CROSSES_SPLIT"):self.calc([r])
    def test_empty(self):
        self.assertIsNone(self.calc([])["results"]["TRS"]["selected"]["net_mean"])
if __name__=="__main__":unittest.main()
