"""Cross-boundary regression on the consolidated source tree; synthetic only."""
import unittest
from decimal import Decimal

import case_demo
import report_demo
import risk_demo
import portfolio_demo
import performance_view
import market_demo
from quantrade.workbench import entry_monitor, local_report

class ReleaseBoundaryTests(unittest.TestCase):
    def test_single_entry_calculator_without_approval(self):
        self.assertIs(case_demo.entry_price, entry_monitor.entry_price)
        self.assertIs(report_demo.evaluate, local_report.evaluate)
        v = case_demo.scenario("baseline")
        self.assertTrue(v["illustrative_thresholds"])
        for row in v["illustrative_thresholds"]:
            self.assertIs(row["approved"], False)
            self.assertGreater(Decimal(row["illustrative_entry"]), 0)
        self.assertEqual(v["f08_handoff"], "BLOCKED_NO_AUTHENTICATED_APPROVAL")
        for name in ("actual_data_connected", "decision_authorized", "order_authorized"):
            self.assertIs(v[name], False)

    def test_missing_fundamental_and_veto_are_not_buy_signals(self):
        v = case_demo.scenario("missing")
        self.assertIsNone(v["valuation"])
        self.assertEqual(v["illustrative_thresholds"], [])
        risk = risk_demo.scenario("correlation-veto")
        self.assertEqual(risk["risk"]["status"], "VETO")
        self.assertIsNone(risk["target_weight_pct"])
        self.assertIsNone(risk["illustrative_incremental_ceiling_pct"])
        self.assertIs(risk["decision_authorized"], False)
        self.assertIs(risk["order_authorized"], False)

    def test_research_and_portfolio_fixtures_cannot_enable_real_authority(self):
        market = market_demo.scenario("credit-missing")
        self.assertEqual(market["g0"], "BLOCKED")
        self.assertIsNone(market["forecast"])
        self.assertIs(market["decision_authorized"], False)
        portfolio = portfolio_demo.scenario("initial")
        self.assertIs(portfolio["actual_account_connected"], False)
        self.assertIs(portfolio["order_authorized"], False)
        with self.assertRaisesRegex(ValueError, "FULL_NAV_REQUIRED"):
            performance_view.evaluate([], currency="KRW", scope="SECURITIES_ONLY",
                                      flow_coverage_confirmed=True)

if __name__ == "__main__":
    unittest.main()
