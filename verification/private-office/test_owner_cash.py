from copy import deepcopy
from decimal import Decimal
import unittest

from owner_cash import cash_range
from equity_cash_scenario import equity_scenarios, SCENARIOS

AS_OF = "2026-05-02"


def example():
    amounts = dict(cfo=200, actual_working_capital_use=30, normal_working_capital_use=20,
                   nonparent_cash=5, nonrecurring_cash_effect_ex_wc=25, lease_and_finance_cost_outside_cfo=5,
                   sbc_cash_equivalent_outside_cfo=5, maintenance_tangible_low=30, maintenance_tangible_high=45,
                   maintenance_intangible_low=5, maintenance_intangible_high=10, growth_reinvestment=20,
                   growth_net_borrowing=0, normalized_parent_income=100, incremental_equity_return_pct=20)
    bridge = dict(issuer="fixture", currency="KRW", unit="MAJOR", period_end="2025-12-31",
                  available_date="2026-03-01", basis="CONSOLIDATED_CFO_AFTER_CASH_INTEREST_AND_TAX",
                  sbc_policy="CASH_EQUIVALENT_COST_NO_SECOND_SHARE_CHARGE", nonoverlap_review_ref="fixture:review",
                  lines={k: dict(value=str(v), source_ref="fixture:" + k) for k,v in amounts.items()})
    terms = dict(issuer="fixture", currency="KRW", rights_and_actions_ref="fixture:terms",
                 model="CONSTANT_ENTITLEMENT_TO_ALL_FUTURE_EQUITY_CASH_AND_RESIDUAL",
                 share_basis="CURRENT_OUTSTANDING_EX_TREASURY_AFTER_ACTION_REVIEW",
                 reference_date="2026-04-28", available_date="2026-04-29",
                 classes=[dict(class_id=k, quote="75", outstanding=n, economic_fraction=f,
                               quote_date="2026-04-30", quote_ref="fixture:quote")
                          for k,n,f in (("A",15,"0.75"),("B",5,"0.25"))])
    return dict(scope="SYNTHETIC_ONLY", issuer="fixture", currency="KRW", cash_bridge=bridge,
                class_terms=terms, scenarios={k: dict(parent_fcfe_anchor=str(v), explicit_growth_pct="0",
                    terminal_growth_pct="0", cost_of_equity_pct="10", years=5,
                    available_date="2026-04-30", assumption_ref="fixture:" + k)
                    for k,v in zip(SCENARIOS,(95,105,115))})


class OwnerCashTests(unittest.TestCase):
    def setUp(self):
        self.case = example()
        self.bridge = self.case["cash_bridge"]

    def cash(self):
        return cash_range(self.bridge, issuer="fixture", currency="KRW", as_of=AS_OF)

    def test_cash_sensitivity_and_funding(self):
        result = self.cash()
        self.assertEqual(result["before_growth"], ["115", "135"])
        self.assertEqual(result["fcfe_after_growth"], ["95", "115"])
        self.assertEqual(Decimal(result["supported_growth_pct"]), 4)
        self.bridge["lines"]["growth_net_borrowing"]["value"] = "10"
        self.assertEqual(Decimal(self.cash()["supported_growth_pct"]), 2)

    def test_missing_maintenance_nci_sbc_or_ranges(self):
        for k in ("maintenance_tangible_low","maintenance_intangible_high","nonparent_cash",
                  "lease_and_finance_cost_outside_cfo","sbc_cash_equivalent_outside_cfo"):
            line = self.bridge["lines"].pop(k)
            self.assertEqual(self.cash()["state"], "BLOCKED")
            self.bridge["lines"][k] = line
        self.bridge["lines"]["maintenance_intangible_high"]["value"] = "2"
        self.assertEqual(self.cash()["state"], "BLOCKED")

    def test_missing_growth_allows_only_owner_cash(self):
        self.bridge["lines"].pop("growth_reinvestment")
        self.assertEqual(self.cash()["state"], "OWNER_CASH_RANGE_ONLY")
        self.assertIsNone(equity_scenarios(self.case, as_of=AS_OF)["classes"])

    def test_bridge_to_existing_per_share_dcf(self):
        out = equity_scenarios(self.case, as_of=AS_OF)
        self.assertEqual(out["state"], "SYNTHETIC_CONDITIONAL_SCENARIOS")
        self.assertEqual(list(map(Decimal,out["equity_value_range"])), [950,1150])
        self.assertIsNone(out["enterprise_value"])
        self.assertIsNone(out["holding_period_expected_total_return_pct"])
        row = out["classes"]["A"]["base"]
        self.assertEqual(Decimal(row["intrinsic_per_share"]), Decimal("52.5"))
        self.assertEqual(Decimal(row["intrinsic_upside_pct"]), -30)
        self.assertLess(Decimal(row["margin_of_safety_pct"]), -42)

    def test_forecast_return_needs_its_own_exit_price_and_distributions(self):
        self.case["holding_period_forecast"] = dict(issuer="fixture", currency="KRW", kind="FORECAST",
            basis="SPLIT_ADJUSTED_PER_SHARE_GROSS_DISTRIBUTIONS_NO_REINVESTMENT",
            start_date="2026-04-30", end_date="2028-04-30", available_date="2026-04-29",
            classes={n: {k: dict(probability=p, exit_price="78", cash_distributions="3",
                                  assumption_ref="fixture:exit") for k,p in zip(SCENARIOS,("0.2","0.6","0.2"))}
                     for n in ("A","B")})
        out = equity_scenarios(self.case, as_of=AS_OF)
        self.assertEqual(Decimal(out["holding_period_expected_total_return_pct"]["gross_unannualized_pct_by_class"]["A"]), 8)
        self.case["holding_period_forecast"]["available_date"] = AS_OF
        self.assertEqual(equity_scenarios(self.case, as_of=AS_OF)["state"], "BLOCKED")

    def test_growth_terminal_class_and_scope_gates(self):
        for k,v in (("explicit_growth_pct","5"),("terminal_growth_pct","5"),
                    ("parent_fcfe_anchor","200"),("available_date",AS_OF)):
            case = deepcopy(self.case)
            case["scenarios"]["base"][k] = v
            self.assertEqual(equity_scenarios(case, as_of=AS_OF)["state"], "BLOCKED")
        self.case["class_terms"]["classes"][0]["economic_fraction"] = "0.5"
        self.assertEqual(equity_scenarios(self.case, as_of=AS_OF)["state"], "BLOCKED")
        self.case["scope"] = "PUBLIC_FILINGS"
        self.assertIn("INDEPENDENT_SOURCE", equity_scenarios(self.case, as_of=AS_OF)["reasons"][0])


class QuoteContextTests(unittest.TestCase):
    def test_mixed_sessions_rejected(self):
        case = example()
        case["class_terms"]["classes"][1]["quote_date"] = "2026-05-01"
        self.assertIn("MIXED_CLASS_QUOTE_SESSIONS", equity_scenarios(case, as_of=AS_OF)["reasons"])

    def test_future_terms_rejected(self):
        case = example()
        case["class_terms"]["available_date"] = "2026-05-01"
        self.assertIn("CLASS_TERMS_AFTER_QUOTE", equity_scenarios(case, as_of=AS_OF)["reasons"])

    def test_post_quote_scenario_rejected(self):
        case = example()
        case["scenarios"]["base"]["available_date"] = "2026-05-01"
        self.assertIn("SCENARIO_AVAILABILITY", equity_scenarios(case, as_of=AS_OF)["reasons"])

    def test_no_decision_or_order_authority(self):
        out = equity_scenarios(example(), as_of=AS_OF)
        self.assertFalse(out["decision_authorized"])
        self.assertFalse(out["order_authorized"])


class CapexDiagnosticsTests(unittest.TestCase):
    def fixture(self):
        return [dict(issuer="fixture", currency="KRW", unit="MILLION_MAJOR",
                     basis="CONSOLIDATED_AS_REPORTED", period_end=f"{year}-12-31",
                     available_date="2026-03-01", source_ref="fixture:filing",
                     printed_pages=[1,2,3], cfo="100", ppe_cash_purchase="40",
                     intangible_cash_purchase="5", ppe_depreciation_including_rou="40",
                     rou_depreciation="10", intangible_amortization="10")
                for year in (2023, 2024, 2025)]

    def run_rows(self, rows):
        from owner_cash import capex_diagnostics
        return capex_diagnostics(rows, issuer="fixture", currency="KRW", as_of=AS_OF)

    def test_accounting_proxy_and_negative_residual(self):
        result = self.run_rows(self.fixture())
        row = result["years"][0]
        self.assertEqual(Decimal(row["cash_after_gross_capex"]), 55)
        self.assertEqual(Decimal(row["owned_ppe_depreciation_proxy"]), 30)
        self.assertEqual(Decimal(row["stress"][1]["maintenance_proxy"]), 40)
        self.assertEqual(Decimal(row["stress"][2]["total_residual_not_verified_growth"]), -3)
        self.assertEqual(Decimal(row["stress"][1]["intangible_residual_not_verified_growth"]), -5)
        self.assertEqual(Decimal(result["median_cash_after_proxy_by_multiplier"]["1"]), 60)
        self.assertIsNone(result["owner_cash_flow"])
        self.assertFalse(result["valuation_authorized"])

    def test_invalid_data(self):
        for key, value in (("rou_depreciation","41"), ("ppe_cash_purchase","-1"),
                           ("unit","MAJOR"), ("available_date",AS_OF),
                           ("period_end","2024-12-31"), ("printed_pages",[1,2,0]),
                           ("currency","USD"), ("cfo", True)):
            with self.subTest(key=key):
                rows = self.fixture()
                rows[0][key] = value
                with self.assertRaises(ValueError):
                    self.run_rows(rows)

    def test_negative_cash_allowed(self):
        rows = self.fixture()
        rows[0]["cfo"] = "-10"
        self.assertEqual(Decimal(self.run_rows(rows)["years"][0]["cash_after_gross_capex"]), -55)

    def test_pinned_public_cash_history_replay(self):
        import json
        from pathlib import Path
        from owner_cash import capex_diagnostics
        path = Path(__file__).resolve().parents[2] / "research/valuation-inputs/samsung_cash.json"
        rows = json.loads(path.read_text())
        with self.assertRaises(ValueError):
            capex_diagnostics(rows, issuer="Samsung Electronics", currency="KRW", as_of="2026-12-12")
        out = capex_diagnostics(rows, issuer="Samsung Electronics", currency="KRW", as_of="2026-12-13")
        self.assertEqual([r["year"] for r in out["years"]], list(range(2020, 2026)))
        self.assertEqual(Decimal(out["median_cash_after_gross_capex"]), Decimal("17258704.5"))
        self.assertEqual(Decimal(out["median_cash_after_proxy_by_multiplier"]["1"]), Decimal("31579214.5"))
        self.assertEqual(Decimal(out["years"][-1]["cash_after_gross_capex"]), 33161999)
        self.assertFalse(out["maintenance_verified"])
        self.assertIsNone(out["fcfe"])
