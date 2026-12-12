from copy import deepcopy
import json
from pathlib import Path
import unittest

from earnings_methods import benchmarks, driver_estimate


class NormalizationMethodTests(unittest.TestCase):
    def setUp(self):
        case = json.loads((Path(__file__).resolve().parents[2] / "research/valuation-inputs/samsung.json").read_text())
        self.rows = case["annual"]
        self.kw = dict(issuer=case["issuer"], currency="KRW", unit="MILLION_MAJOR", as_of=case["as_of"])

    def test_actual_filed_diagnostics(self):
        result = benchmarks(self.rows, **self.kw)
        self.assertEqual(result["windows"]["5"]["median"], "39243791")
        self.assertEqual(result["windows"]["10"]["median"], "36432577")
        self.assertEqual(result["windows"]["3"]["median"], "33621363")
        self.assertIsNone(result["adopted_normal_earnings"])
        with self.assertRaisesRegex(ValueError, "NO_AFTER_TAX"):
            benchmarks(self.rows, adjusted=True, **self.kw)

    def test_window_gaps_future_duplicate_and_units(self):
        for rows in (self.rows[:3] + self.rows[4:], self.rows + self.rows[-1:],
                     [dict(self.rows[-1], currency="USD")], [dict(self.rows[-1], unit="MAJOR")],
                     [dict(self.rows[-1], available_date=self.kw["as_of"])]):
            with self.assertRaises(ValueError):
                benchmarks(rows, **self.kw)
        self.assertEqual(benchmarks(self.rows[-3:], **self.kw)["windows"]["5"]["state"], "INSUFFICIENT_HISTORY")

    def test_large_gain_loss_adjustment_and_trim(self):
        rows = deepcopy(self.rows[-5:])
        for i, row in enumerate(rows):
            effect = 1000 if i == 0 else -1000 if i == 4 else 0
            row.update(unit="MAJOR", profit=str(-50 + effect), adjustment_review=dict(
                available_date=self.rows[-1]["available_date"], source_ref="review",
                items=[dict(item_id="disposal", source_ref="note", basis="AFTER_TAX_PARENT_ATTRIBUTED",
                            signed_effect_krw=str(effect), cash_character="NONCASH", recurrence="NONRECURRING")]))
        kw = dict(self.kw, unit="MAJOR")
        result = benchmarks(rows, **kw, adjusted=True)["windows"]["5"]
        self.assertEqual((result["median"], result["mean"], result["trimmed_mean"]), ("-50", "-50", "-50"))
        driver = dict(rows=rows, issuer=kw["issuer"], currency="KRW", unit="MAJOR",
                      available_date=rows[-1]["available_date"], source_ref="assessment", cycle_start_ref="start",
                      cycle_end_ref="end", industry_indicators_ref="capacity", structural_comparability_ref="history")
        self.assertEqual(driver_estimate("FULL_CYCLE", industry="ENERGY", driver=driver,
                                         as_of=kw["as_of"])["estimate"], "-50")
        rows[1]["adjustment_review"]["items"][0]["recurrence"] = "UNKNOWN"
        with self.assertRaises(ValueError):
            benchmarks(rows, **kw, adjusted=True)

    def test_sector_methods_and_basis(self):
        d = dict(source_ref="scenario", available_date="2026-01-01", unit="MAJOR", currency="KRW",
                 structural_comparability_ref="same scope and purchasing power review", revenue="1000",
                 sales_to_invested_capital="2", normalized_roic_pct="12", normalized_ebit_margin_pct="10",
                 operating_tax_pct="25", after_tax_nonoperating_net_of_financing="-5", nci_income="10",
                 parent_common_equity="300", normalized_roe_pct="10")
        def run(method, sector):
            return driver_estimate(method, industry=sector, driver=d, as_of=self.kw["as_of"])["estimate"]
        self.assertEqual(run("ROIC", "SOFTWARE"), "45")
        self.assertEqual(run("OPERATING_MARGIN", "MANUFACTURING"), "60.00")
        self.assertEqual(run("RETURN_ON_EQUITY", "BANK"), "30")
        for sector in ("BANK", "INSURANCE"):
            with self.assertRaises(ValueError):
                run("ROIC", sector)




    def test_full_cycle_rejects_adjustment_review_after_driver(self):
        rows=deepcopy(self.rows[-3:])
        for row in rows:
            row.update(unit="MAJOR",adjustment_review=dict(available_date="2026-12-11",
                source_ref="fixture:review",items=[]))
        driver=dict(rows=rows,issuer=self.kw["issuer"],currency="KRW",unit="MAJOR",
            available_date="2026-12-11",source_ref="fixture:driver",cycle_start_ref="start",
            cycle_end_ref="end",industry_indicators_ref="capacity",structural_comparability_ref="scope")
        rows[0]["adjustment_review"]["available_date"]="2026-12-12"
        with self.assertRaisesRegex(ValueError,"CYCLE_COVERAGE"):
            driver_estimate("FULL_CYCLE",industry="ENERGY",driver=driver,as_of="2026-12-13")

class ReinvestmentDiagnosticsTests(unittest.TestCase):
    def test_pinned_samsung_history(self):
        from earnings_methods import reinvestment_diagnostics
        root = Path(__file__).resolve().parents[2] / "research/valuation-inputs"
        op = json.loads((root/"samsung_operating.json").read_text())
        cash = json.loads((root/"samsung_cash.json").read_text())
        kw = dict(issuer="Samsung Electronics", currency="KRW", as_of="2026-12-13")
        out = reinvestment_diagnostics(op,cash,**kw)
        self.assertEqual(len(out["years"]),6)
        self.assertEqual(len(out["lag_diagnostics"]),12)
        self.assertEqual(out["years"][-1]["operating_profit"],"43601051")
        self.assertEqual(out["lag_diagnostics"][2]["operating_profit_change"],"-36809654")
        self.assertIsNone(out["roiic"])
        self.assertFalse(out["causality_verified"])
        with self.assertRaises(ValueError):
            reinvestment_diagnostics(op[:-1],cash,**kw)
        op[0]["available_date"]=kw["as_of"]
        with self.assertRaises(ValueError):
            reinvestment_diagnostics(op,cash,**kw)

    def capital_rows(self):
        return [dict(issuer="fixture",currency="KRW",unit="MAJOR",
                     basis="CONSOLIDATED_OPERATING_CAPITAL_AND_NOPAT",period_end=f"{y}-12-31",
                     available_date="2026-03-01",source_ref="fixture:filing",
                     capital_reconciliation_ref="fixture:capital",operating_tax_review_ref="fixture:tax",
                     comparability_ref="fixture:scope",opening_capital=str(a),closing_capital=str(b),nopat=str(n))
                for y,a,b,n in ((2022,80,100,9),(2023,100,120,13),(2024,120,140,10),(2025,140,160,18))]

    def test_conditional_roic_and_roiic(self):
        from earnings_methods import invested_capital_diagnostics
        from decimal import Decimal
        out=invested_capital_diagnostics(self.capital_rows(),issuer="fixture",industry="SEMICONDUCTOR",
                                         currency="KRW",as_of="2026-12-12")
        self.assertEqual(Decimal(out["annual_roic"][0]["roic_pct"]),10)
        self.assertEqual(Decimal(out["roiic"][0]["roiic_pct"]),20)
        self.assertEqual(Decimal(out["roiic"][1]["roiic_pct"]),-15)
        self.assertEqual(Decimal(out["roiic"][-1]["roiic_pct"]),15)
        self.assertIsNone(out["sustainable_growth_pct"])
        self.assertFalse(out["valuation_authorized"])

    def test_nonpositive_delta_and_invalid_continuity(self):
        from earnings_methods import invested_capital_diagnostics
        kw=dict(issuer="fixture",industry="SEMICONDUCTOR",currency="KRW",as_of="2026-12-12")
        rows=self.capital_rows()
        rows[-1]["closing_capital"]="140"
        out=invested_capital_diagnostics(rows,**kw)
        self.assertIsNone(out["roiic"][2]["roiic_pct"])
        rows[-1]["opening_capital"]="139"
        with self.assertRaisesRegex(ValueError,"CAPITAL_CONTINUITY"):
            invested_capital_diagnostics(rows,**kw)
        with self.assertRaises(ValueError):
            invested_capital_diagnostics(self.capital_rows(),**dict(kw,industry="BANK"))


class OperatingCapitalBridgeTests(unittest.TestCase):
    def inputs(self):
        root=Path(__file__).resolve().parents[2]/"research/valuation-inputs"
        balance=json.loads((root/"samsung_balance.json").read_text())
        operating=json.loads((root/"samsung_operating.json").read_text())[-4:]
        return balance,operating

    def run_bridge(self,balance,operating,**overrides):
        from earnings_methods import operating_capital_scenarios
        kw=dict(issuer="Samsung Electronics",industry="SEMICONDUCTOR",currency="KRW",as_of="2026-12-13")
        kw.update(overrides)
        return operating_capital_scenarios(balance,operating,**kw)

    def test_pinned_balance_replay(self):
        from decimal import Decimal
        b,o=self.inputs()
        out=self.run_bridge(b,o)
        self.assertEqual(len(out["scenarios"]),6)
        self.assertEqual(len(out["scenarios"][0]["ratios"]["annual_roic"]),3)
        self.assertEqual(out["years"][-1]["lease_subset"],"4841941")
        self.assertEqual(out["years"][-1]["debt_including_leases"],"25239139")
        self.assertLess(Decimal(out["years"][1]["reported_effective_tax_pct"]),0)
        for scenario in out["scenarios"]:
            for row in scenario["capital"]:
                self.assertEqual(row["asset_side"],row["financing_side"])
        self.assertIsNone(out["actual_roiic"])
        self.assertFalse(out["valuation_authorized"])

    def test_cash_and_tax_stress(self):
        from decimal import Decimal
        b,o=self.inputs()
        scenarios=self.run_bridge(b,o)["scenarios"]
        self.assertGreater(Decimal(scenarios[3]["capital"][-1]["invested_capital_proxy"]),
                           Decimal(scenarios[0]["capital"][-1]["invested_capital_proxy"]))
        self.assertGreater(Decimal(scenarios[0]["ratios"]["annual_roic"][-1]["roic_pct"]),
                           Decimal(scenarios[2]["ratios"]["annual_roic"][-1]["roic_pct"]))

    def test_identity_and_lease_errors(self):
        for key,value,reason in (("equity","1","BALANCE_IDENTITY"),
                                 ("lease_long","999999999","LEASE_SUBSET_OF_DEBT"),
                                 ("cash","999999999","EXCLUDED_BALANCE_EXCEEDS_TOTAL")):
            b,o=self.inputs()
            b[-1][key]=value
            with self.assertRaisesRegex(ValueError,reason):
                self.run_bridge(b,o)

    def test_vintage_scope_and_coverage(self):
        b,o=self.inputs()
        with self.assertRaises(ValueError):
            self.run_bridge(b,o,as_of="2026-12-12")
        with self.assertRaises(ValueError):
            self.run_bridge(b,o,industry="BANK")
        with self.assertRaises(ValueError):
            self.run_bridge(b,o[:-1])
        o[-1]["period_end"]="2024-12-31"
        with self.assertRaises(ValueError):
            self.run_bridge(b,o)


class EconomicProfitTests(unittest.TestCase):
    def inputs(self):
        root=Path(__file__).resolve().parents[2]/"research/valuation-inputs"
        return tuple(json.loads((root/name).read_text()) for name in
                     ("samsung_balance.json","samsung_operating.json","samsung_rd.json"))

    def test_pinned_economic_profit_replay(self):
        from earnings_methods import economic_profit_scenarios
        from decimal import Decimal
        b,o,rd=self.inputs()
        out=economic_profit_scenarios(b,o[-4:],rd,issuer="Samsung Electronics",
                industry="SEMICONDUCTOR",currency="KRW",as_of="2026-12-13")
        self.assertEqual(len(out["scenarios"]),24)
        self.assertEqual(sum(len(s["years"]) for s in out["scenarios"]),48)
        s=next(s for s in out["scenarios"] if s["life"]==5 and s["eligible_pct"]=="100"
               and s["operating_cash_pct_of_sales"]=="5" and s["assumed_operating_tax_pct"]=="25")
        row=s["years"][-1]
        self.assertEqual(Decimal(row["amortization"]),Decimal("26354056"))
        self.assertEqual(Decimal(row["adjusted_ebit"]),Decimal("54987387"))
        self.assertEqual(Decimal(row["cash_reclassification_effect"]),0)
        self.assertGreater(Decimal(row["eva_by_wacc_pct"]["8"]),Decimal(row["eva_by_wacc_pct"]["12"]))
        self.assertIsNone(out["actual_eva"])
        self.assertFalse(out["valuation_authorized"])

    def test_cohort_flat_and_zero_eligibility(self):
        from earnings_methods import rd_cohorts
        from decimal import Decimal
        _,_,rd=self.inputs()
        for row in rd:
            row["expense"]="120"
        kw=dict(issuer="Samsung Electronics",currency="KRW",as_of="2026-12-13",life=3)
        out=rd_cohorts(rd,eligible_pct="100",**kw)["years"][-1]
        self.assertEqual(Decimal(out["amortization"]),120)
        self.assertEqual(Decimal(out["closing_research_asset"]),240)
        self.assertEqual(Decimal(out["ebit_adjustment"]),0)
        self.assertEqual(Decimal(rd_cohorts(rd,eligible_pct="0",**kw)["years"][-1]["closing_research_asset"]),0)

    def test_cohort_vintage_and_no_missing_history(self):
        from earnings_methods import rd_cohorts
        _,_,rd=self.inputs()
        kw=dict(issuer="Samsung Electronics",currency="KRW",as_of="2026-12-13",life=5,eligible_pct="100")
        with self.assertRaisesRegex(ValueError,"RD_COHORT_HISTORY"):
            rd_cohorts(rd[1:],**kw)
        with self.assertRaises(ValueError):
            rd_cohorts(rd,**dict(kw,as_of="2026-12-12"))
        rd[-1]["basis"]="GROSS_RD_SPEND"
        with self.assertRaises(ValueError):
            rd_cohorts(rd,**kw)


class LongHorizonCapitalTests(unittest.TestCase):
    def inputs(self):
        root=Path(__file__).resolve().parents[2]/"research/valuation-inputs"
        extra=json.loads((root/"samsung_capital_2019_2021.json").read_text())
        return (extra["balance"]+json.loads((root/"samsung_balance.json").read_text()),
                [extra["operating_2019"]]+json.loads((root/"samsung_operating.json").read_text()))

    def run_case(self,b,o,**overrides):
        from earnings_methods import long_horizon_capital_diagnostics
        kw=dict(issuer="Samsung Electronics",industry="SEMICONDUCTOR",currency="KRW",as_of="2026-12-13")
        kw.update(overrides)
        return long_horizon_capital_diagnostics(b,o,**kw)

    def test_pinned_long_horizon_replay(self):
        from decimal import Decimal
        b,o=self.inputs()
        out=self.run_case(b,o)
        self.assertEqual(len(out["scenarios"]),6)
        s=next(s for s in out["scenarios"] if s["operating_cash_pct_of_sales"]=="5"
               and s["assumed_operating_tax_pct"]=="25")
        self.assertEqual(len(s["annual_roic"]),6)
        self.assertEqual(s["windows"]["5"]["start"],"2021-12-31")
        self.assertEqual(s["windows"]["7"]["state"],"INSUFFICIENT_HISTORY")
        self.assertIsNone(s["windows"]["10"]["pooled_roic_pct"])
        self.assertEqual(s["endpoint_roiic"]["5"]["start"],"2020-12-31")
        self.assertEqual(s["endpoint_roiic"]["5"]["end"],"2025-12-31")
        self.assertLess(Decimal(s["endpoint_roiic"]["5"]["roiic_pct"]),
                        Decimal(s["endpoint_roiic"]["1"]["roiic_pct"]))
        self.assertLess(Decimal(s["nonoverlapping_three_year_blocks"]["ratio_pct"]),0)
        self.assertIsNone(out["normalized_roiic"])
        self.assertFalse(out["valuation_authorized"])

    def test_short_history_and_vintage(self):
        b,o=self.inputs()
        s=self.run_case(b[-4:],o[-4:])["scenarios"][0]
        self.assertEqual(s["windows"]["5"]["state"],"INSUFFICIENT_HISTORY")
        self.assertEqual(s["nonoverlapping_three_year_blocks"]["state"],"INSUFFICIENT_NONOVERLAPPING_HISTORY")
        with self.assertRaises(ValueError):
            self.run_case(b,o,as_of="2026-12-12")
        with self.assertRaises(ValueError):
            self.run_case(b[:2]+b[3:],o[:2]+o[3:])
