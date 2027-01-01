import unittest
from dataclasses import replace
from datetime import datetime
from quantrade.institutional import trading_lab as lab

class Guards(unittest.TestCase):
    def setUp(self):
        self.start="2026-01-01T00:00:00Z"
        self.seed=lab.new_paper_state(starting_capital_usd=1010,benchmark_seed_price=100,benchmark_seed_at=self.start)
        self.entry=lab.MarketObservation("SYNTHETIC","AAA",100.0,"2026-01-01T00:01:00Z","fixture://in")
        self.close=replace(self.entry,price=110.0,observed_at="2026-01-02T00:00:00Z",source="fixture://out")
        self.position,_=lab.advance_paper_state(self.seed,observation=self.entry,signal="LONG",strategy_id="ONE")

    def exit(self,obs,strategy="ONE",**kw):
        return lab.advance_paper_state(self.position,observation=obs,signal="CASH",strategy_id=strategy,**kw)

    def test_unrelated_symbol_venue_or_strategy_cannot_close(self):
        for obs,s in [(replace(self.close,symbol="BBB"),"ONE"),(replace(self.close,venue="OTHER"),"ONE"),(self.close,"TWO")]:
            with self.subTest(obs=obs,strategy=s),self.assertRaises(ValueError):self.exit(obs,s)
        self.assertEqual(self.position["closed_episodes"],[])

    def test_reversed_clock_invalid_costs_and_invalid_price(self):
        for t in [self.start,self.entry.observed_at,"2026-01-03T00:00:00"]:
            with self.subTest(t=t),self.assertRaises(ValueError):self.exit(replace(self.close,observed_at=t))
        for price in (0,-1,True,float("nan"),float("inf")):
            with self.subTest(price=price),self.assertRaises(ValueError):self.exit(replace(self.close,price=price))
            with self.assertRaises(ValueError):lab.paper_account_metrics(self.seed,mark_price=price)
        for s in (10000,10001,float("nan"),True):
            with self.subTest(s=s),self.assertRaises(ValueError):self.exit(self.close,slippage_bps=s)

    def test_roundtrip_preserves_both_sources_and_requires_legacy_review(self):
        result,_=self.exit(self.close)
        self.assertEqual(result["closed_episodes"][0]["provenance"],{"entry_source":"fixture://in","exit_source":"fixture://out"})
        self.position["position"].pop("venue")
        with self.assertRaises(ValueError):self.exit(self.close)

    def test_ticker_requires_matching_symbol_and_price(self):
        def query(payload):
            adapter=lab.BinanceSpotPublicMarketData(get_json=lambda _:payload)
            return adapter.ticker_price("aaa")
        good=query({"symbol":"AAA","price":"100"})
        self.assertEqual((good.symbol,good.price),("AAA",100))
        self.assertIsNotNone(datetime.fromisoformat(good.observed_at).utcoffset())
        for payload in ({"symbol":"BBB","price":"100"},{"price":"100"},
                        *({"symbol":"AAA","price":v} for v in (True,"NaN","Infinity","0",None))):
            with self.subTest(payload=payload),self.assertRaises(ValueError):query(payload)
