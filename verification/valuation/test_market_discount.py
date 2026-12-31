import unittest
from dataclasses import replace
from datetime import date,timedelta
from market_discount import Point,Series,Rate,Inputs,evaluate,bind_synthetic_scenario,readiness
from test_fcff_wacc import fixture as fcff_fixture

ASOF="2026-11-28T12:00:00Z"
def fixture():
    days=tuple((date(2026,8,1)+timedelta(days=i)).isoformat() for i in range(101))
    x=100.;y=100.;xp=[];yp=[]
    for i,s in enumerate(days):
        if i:
            z=0.01 if i%2 else -0.008
            x*=1+z;y*=1+1.2*z
        xp.append(Point(s,x,s+"T20:00:00Z"));yp.append(Point(s,y,s+"T20:00:00Z"))
    def rate(v,k):return Rate(v,k,"USD","2026-11-27T20:00:00Z","2026-11-27T21:00:00Z","synthetic:"+k)
    return Inputs("asset","market","USD",ASOF,days,Series("asset","USD","synthetic:asset","synthetic:calendar","TOTAL_RETURN_INDEX",tuple(yp)),Series("market","USD","synthetic:market","synthetic:calendar","TOTAL_RETURN_INDEX",tuple(xp)),
      rate(4,"SOVEREIGN_NOMINAL_10Y"),rate(5,"FORWARD_EQUITY_RISK_PREMIUM"),rate(5,"MARGINAL_PRETAX_DEBT_COST"),rate(20,"MARGINAL_TAX_PERCENT"),rate(800,"COMMON_MARKET_EQUITY"),rate(200,"MARKET_DEBT_INCLUDING_LEASES"),rate(20,"TARGET_DEBT_WEIGHT_PERCENT"),rate(0,"PREFERRED_MARKET_CAPITAL"),rate(0,"NONCONTROLLING_MARKET_CAPITAL"))
def run(r=None):return evaluate(r or fixture(),scope="SYNTHETIC_ONLY")["report"]
class Tests(unittest.TestCase):
    def test_beta_and_wacc(self):
        b=run();self.assertEqual(b["beta_full"]["beta"],"1.200000")
        self.assertEqual(b["beta_full"]["n"],100)
        self.assertEqual(b["beta_full"]["r_squared"],"1.000000")
        self.assertEqual(b["target_levered_beta"],"1.200000")
        self.assertEqual(b["cost_of_equity_pct"],"10.000000")
        self.assertEqual(b["wacc_pct"],"8.800000")
    def test_relever(self):
        r=fixture();b=run(replace(r,target_debt_weight=replace(r.target_debt_weight,value=50)))
        self.assertEqual(b["unlevered_beta"],"1.000000")
        self.assertEqual(b["target_levered_beta"],"1.800000")
        self.assertEqual(b["wacc_pct"],"8.500000")
    def test_scenario_bridge(self):
        s=bind_synthetic_scenario(fixture(),fcff_fixture().scenarios[0],scope="SYNTHETIC_ONLY")
        self.assertAlmostEqual(s.beta,1.2);self.assertEqual(s.target_debt_weight_pct,20)
        self.assertTrue(any(x.startswith("synthetic:discount:") for x in s.assumption_refs))
    def test_missing_session(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"SESSION_COVERAGE"):run(replace(r,market=replace(r.market,points=r.market.points[:-1])))
    def test_price_only(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"RETURN_BASIS"):run(replace(r,equity=replace(r.equity,basis="PRICE_ONLY")))
    def test_currency(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"RATE_IDENTITY"):run(replace(r,risk_free=replace(r.risk_free,currency="KRW")))
    def test_calendar(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"CALENDAR_MISMATCH"):run(replace(r,market=replace(r.market,calendar_ref="synthetic:other")))
    def test_future_point(self):
        r=fixture();p=replace(r.equity.points[-1],available_at="2027-01-01T00:00:00Z")
        with self.assertRaisesRegex(ValueError,"POINT_AVAILABILITY"):run(replace(r,equity=replace(r.equity,points=r.equity.points[:-1]+(p,))))
    def test_future_rate(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"RATE_AVAILABILITY"):run(replace(r,erp=replace(r.erp,available_at="2027-01-01T00:00:00Z")))
    def test_stale_rate(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"STALE"):run(replace(r,risk_free=replace(r.risk_free,observed_at="2026-01-01T00:00:00Z")))
    def test_zero_variance(self):
        r=fixture();m=replace(r.market,points=tuple(replace(p,level=100) for p in r.market.points))
        with self.assertRaisesRegex(ValueError,"MARKET_VARIANCE"):run(replace(r,market=m))
    def test_preferred_capital(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"MULTI_CLASS_CAPITAL"):run(replace(r,preferred_capital=replace(r.preferred_capital,value=100)))
    def test_nci_capital(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"MULTI_CLASS_CAPITAL"):run(replace(r,noncontrolling_capital=replace(r.noncontrolling_capital,value=1)))
    def test_wrong_debt_basis(self):
        r=fixture()
        with self.assertRaisesRegex(ValueError,"RATE_IDENTITY"):run(replace(r,market_debt=replace(r.market_debt,kind="BOOK_DEBT")))
    def test_live_blocked(self):
        with self.assertRaisesRegex(ValueError,"LIVE_SCOPE_BLOCKED"):evaluate(fixture(),scope="LIVE")
    def test_readiness(self):
        b=readiness(asset_id="KRX:005930",currency="KRW")
        self.assertEqual(b["state"],"BLOCKED_REAL_DISCOUNT");self.assertIsNone(b["wacc_pct"])
    def test_no_authority(self):
        b=run()
        for k in ("source_verified","calendar_completeness_verified","corporate_actions_verified","benchmark_suitability_verified","economic_assumptions_validated","discount_approved","trade_authorized"):self.assertFalse(b[k])
    def test_repeatability(self):self.assertEqual(run(),run())
if __name__=="__main__":unittest.main()
