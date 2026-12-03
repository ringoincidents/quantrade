import unittest
from test_feature_bridge import BridgeTests
from opportunity_bridge import build_oc_bundle, measures, fundamental_features, review_candidates
from feature_bridge import Blocked

class OCBridgeTests(unittest.TestCase):
    def setUp(self):
        self.fixture=BridgeTests("test_reuse_indicators_and_warmup")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.asof="2026-02-01T00:00:00Z"
    def bundle(self,obs=()):
        f=self.fixture
        return build_oc_bundle(f.db,f.dataset,self.asof,f.plan,observations=obs)
    def test_vault_reuse(self):
        x=self.bundle()
        self.assertEqual(x["input_count"],26)
        self.assertFalse(x["order_authorized"])
        self.assertFalse(x["g0_approved"])
        self.assertEqual(x["snapshot_sha256"],self.bundle()["snapshot_sha256"])
    def test_missing_blocks(self):
        self.fixture.db.execute("DELETE FROM bars WHERE session='2026-01-13'")
        with self.assertRaisesRegex(Blocked,"MISSING_SESSION"):self.bundle()
    def test_flat(self):
        b=[dict(open=100,high=100,low=100,close=100,volume=0)]*30
        x=measures(b)
        self.assertIsNone(x["TRS"])
        self.assertIsNone(x["APS"])
        self.assertEqual(x["MGE"]["width"],0)
    def test_warmup(self):
        x=measures([dict(open=100,high=101,low=99,close=100,volume=1)])
        self.assertTrue(all(v is None for v in x.values()))
        self.assertTrue(all(v is None for v in review_candidates(x).values()))
    def test_scale(self):
        b=[dict(open=100+i,high=101+i,low=99+i,close=100+i,volume=100) for i in range(30)]
        a=measures(b)
        x=measures([{k:v*(2 if k=="volume" else 10) for k,v in r.items()} for r in b])
        self.assertAlmostEqual(a["TRS"]["slope_atr"],x["TRS"]["slope_atr"])
        self.assertAlmostEqual(a["MGE"]["width"],x["MGE"]["width"])
    def test_future(self):
        e=dict(asset="DEMO",metric="OP",period="2027",currency="USD",basis="GAAP",source="fixture",kind="forecast",value=100)
        a={**e,"available_at":"2026-01-01T00:00:00Z"}
        b={**e,"available_at":"2026-02-02T00:00:00Z","value":150}
        self.assertIsNone(self.bundle([a,b])["features"]["CIS"])
        b["available_at"]="2026-01-20T00:00:00Z"
        self.assertEqual(self.bundle([a,b])["features"]["CIS"]["revision"],.5)
        b["period"]="2028"
        self.assertIsNone(self.bundle([a,b])["features"]["CIS"])

if __name__=="__main__":unittest.main()
