import unittest
from dataclasses import replace
from operating_capital import Balance,OperatingYear,Capital,CapitalStructure,roic,multi_wacc,diagnose
from market_discount import Rate
ASOF="2026-11-28T12:00:00Z"
QT="2026-11-27T21:00:00Z"
def fixture():
    # Opening IC 700-300=400, closing 800-300=500; average 450.
    b0=Balance("2024-12-31","2025-03-01T00:00:00Z","USD",("synthetic:opening",),700,100,300,200,0,300,800,500)
    b1=Balance("2025-12-31","2026-03-01T00:00:00Z","USD",("synthetic:closing",),800,100,300,200,0,400,900,500)
    o=OperatingYear("asset","USD",ASOF,"2025-01-01","2025-12-31","2026-03-01T00:00:00Z",b0,b1,112.5,20,20,50,15,0,("synthetic:income",),("synthetic:tax",))
    def rate(v,k):return Rate(v,k,"USD",QT,QT,"synthetic:"+k)
    def claim(k,v,c):return Capital(k,rate(v,k+"_MARKET_VALUE"),rate(c,k+"_REQUIRED_RETURN_PCT") if c is not None else None,k=="DEBT")
    c=CapitalStructure("asset","USD",ASOF,QT,(claim("COMMON",600,10),claim("PREFERRED",100,8),claim("DEBT",200,5),claim("NCI",100,12)),rate(20,"MARGINAL_TAX_PERCENT"))
    return o,c
def r(o):return roic(o,scope="SYNTHETIC_ONLY")["report"]
def w(c):return multi_wacc(c,scope="SYNTHETIC_ONLY")["report"]
class Tests(unittest.TestCase):
    def test_roic(self):
        o,c=fixture();a=r(o)
        for k,v in {"opening_invested_capital":"400.000000","closing_invested_capital":"500.000000","average_invested_capital":"450.000000","nopat":"90.000000","roic_pct":"20.000000","net_operating_reinvestment":"45.000000","reinvestment_rate_pct":"50.000000","conditional_growth_proxy_pct":"10.000000","fcff_proxy":"45.000000","capital_change_less_reinvestment":"55.000000"}.items():self.assertEqual(a[k],v)
        self.assertFalse(a["capital_rollforward_reconciled"])
    def test_wacc(self):
        o,c=fixture();a=w(c)
        self.assertEqual(a["wacc_pct"],"8.800000")
        self.assertEqual([x["wacc_contribution_pp"] for x in a["capital_components"]],["6.000000","0.800000","0.800000","1.200000"])
        self.assertFalse(a["legacy_two_claim_engine_compatible"])
    def test_economic_profit(self):
        o,c=fixture();a=diagnose(o,c,scope="SYNTHETIC_ONLY")["report"]
        self.assertEqual(a["historical_roic_minus_current_wacc_pp"],"11.200000")
        self.assertEqual(a["illustrative_economic_profit"],"50.400000")
        self.assertFalse(a["economic_profit_is_forecast"])
    def test_asset_partition(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"ASSET_CLASSIFICATION"):r(replace(o,closing=replace(o.closing,nonoperating_assets=101)))
    def test_liability_partition(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"LIABILITY_CLASSIFICATION"):r(replace(o,closing=replace(o.closing,other_financing_liabilities=1)))
    def test_balance_identity(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"BALANCE_IDENTITY"):r(replace(o,closing=replace(o.closing,total_equity_including_nci=401)))
    def test_period(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"BALANCE_PERIOD_ALIGNMENT"):r(replace(o,opening=replace(o.opening,period_end="2024-11-30")))
    def test_future_balance(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"BALANCE_AVAILABILITY"):r(replace(o,closing=replace(o.closing,available_at="2027-01-01T00:00:00Z")))
    def test_operating_loss(self):
        o,c=fixture();a=r(replace(o,normalized_ebit=-10))
        self.assertEqual(a["nopat"],"-10.000000");self.assertIsNone(a["conditional_growth_proxy_pct"])
    def test_disinvestment(self):
        o,c=fixture();a=r(replace(o,capex=0,increase_operating_nwc=0))
        self.assertIsNone(a["conditional_growth_proxy_pct"])
    def test_no_capital(self):
        o,c=fixture();b=Balance("2025-12-31",o.closing.available_at,"USD",("synthetic:b",),100,0,100,0,0,0,100,100)
        with self.assertRaisesRegex(ValueError,"INVESTED_CAPITAL"):r(replace(o,closing=b))
    def test_missing_class(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"CLAIM_SCHEMA"):w(replace(c,claims=c.claims[:-1]))
    def test_duplicate_class(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"CLAIM_COVERAGE"):w(replace(c,claims=c.claims[:-1]+(c.claims[0],)))
    def test_tax_shield(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"TAX_SHIELD_CLASS"):w(replace(c,claims=(replace(c.claims[0],tax_deductible=True),*c.claims[1:])))
    def test_missing_cost(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"RATE_IDENTITY"):w(replace(c,claims=(replace(c.claims[0],pretax_required_return=None),*c.claims[1:])))
    def test_zero_class(self):
        o,c=fixture();p=c.claims[1];n=c.claims[3]
        c=replace(c,claims=(c.claims[0],replace(p,market_value=replace(p.market_value,value=0),pretax_required_return=None),c.claims[2],replace(n,market_value=replace(n.market_value,value=0),pretax_required_return=None)))
        self.assertTrue(w(c)["legacy_two_claim_engine_compatible"])
        self.assertEqual(w(c)["wacc_pct"],"8.500000")
    def test_stale_capital(self):
        o,c=fixture();p=c.claims[0]
        p=replace(p,market_value=replace(p.market_value,observed_at="2026-01-01T00:00:00Z"))
        with self.assertRaisesRegex(ValueError,"STALE"):w(replace(c,claims=(p,*c.claims[1:])))
    def test_mixed_timestamp(self):
        o,c=fixture();p=c.claims[0]
        p=replace(p,market_value=replace(p.market_value,observed_at="2026-11-26T21:00:00Z"))
        with self.assertRaisesRegex(ValueError,"CAPITAL_TIMESTAMP_MISMATCH"):w(replace(c,claims=(p,*c.claims[1:])))
    def test_mismatched_case(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"CASE_ALIGNMENT"):diagnose(o,replace(c,asset_id="other"),scope="SYNTHETIC_ONLY")
    def test_real_blocked(self):
        o,c=fixture()
        with self.assertRaisesRegex(ValueError,"LIVE_SCOPE_BLOCKED"):diagnose(o,c,scope="PUBLIC")
    def test_no_authority(self):
        o,c=fixture();a=diagnose(o,c,scope="SYNTHETIC_ONLY")["report"]
        for k in ("source_verified","valuation_target_approved","trade_authorized"):self.assertFalse(a[k])
        self.assertTrue(a["wacc"]["report"]["costs_are_supplied_not_estimated"])
    def test_repeatable(self):
        o,c=fixture();self.assertEqual(diagnose(o,c,scope="SYNTHETIC_ONLY"),diagnose(o,c,scope="SYNTHETIC_ONLY"))
if __name__=="__main__":unittest.main()
