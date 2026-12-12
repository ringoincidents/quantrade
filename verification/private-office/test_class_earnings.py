import json
import unittest
from decimal import Decimal
from pathlib import Path

from class_earnings import continuing_eps_dilution, period_shares, reconcile_eps, weighted_shares

CASE = Path(__file__).resolve().parents[2] / "research/valuation-inputs/samsung.json"


class ClassEarningsTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(CASE.read_text())
        self.kw = {k: self.data[k] for k in ("issuer", "currency", "as_of")}
        self.row = self.data["eps"][1]

    def test_samsung_filed_current_and_comparative(self):
        for row, expected in zip(self.data["eps"], [(4950, 4951, 4950, 4951), (6605, 6605, 6603, 6603)]):
            result = reconcile_eps(row, **self.kw)["classes"]
            self.assertEqual(tuple(int(result[c][b + "_eps"]) for b in ("basic", "diluted")
                                   for c in ("ordinary", "preference")), expected)

    def test_real_year_end_and_retirement(self):
        for name, facts in self.data["year_end_2025"].items():
            events = [{"kind": kind, "event_ref": key, "shares": facts[key]}
                      for kind, key in (("BUYBACK", "purchased"), ("RETIRE_TREASURY", "retired"),
                                        ("RELEASE_TREASURY", "released")) if facts[key]]
            out = period_shares(facts["opening_issued"], facts["opening_treasury"], events)
            self.assertEqual((out["issued"], out["outstanding"]), (facts["issued"], facts["outstanding"]))
            self.assertEqual(out["treasury"], facts["issued"] - facts["outstanding"])

    def test_no_year_end_substitution(self):
        self.row["classes"][0]["weighted_average_basic_shares"] = 5827808935
        with self.assertRaises(ValueError):
            reconcile_eps(self.row, **self.kw)

    def test_source_currency_units_cutoff_and_dilution(self):
        for key, bad in (("issuer", "Other"), ("currency", "USD"), ("share_unit", "THOUSANDS"),
                         ("available_date", self.kw["as_of"]), ("amount_unit", "THOUSANDS"),
                         ("parent_profit", "44260955"), ("dilutive_parent_income_adjustment", "1")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                reconcile_eps(dict(self.row, **{key: bad}), **self.kw)
        self.row["classes"][0]["incremental_dilutive_shares"] = 0
        with self.assertRaisesRegex(ValueError, "DILUTION"):
            reconcile_eps(self.row, **self.kw)

    def test_no_duplicate_or_missing_class(self):
        for rows in ([], self.row["classes"][:1], self.row["classes"] * 2):
            with self.assertRaises(ValueError):
                reconcile_eps(dict(self.row, classes=rows), **self.kw)

    def test_loss_convertible_and_anti_dilution_exclusion(self):
        row = dict(self.row, amount_unit="MAJOR", parent_profit="-200", classes=[
            dict(class_id="ord", basic_allocated_profit="-200", diluted_allocated_profit="-200",
                 weighted_average_basic_shares=100, weighted_average_diluted_shares=100,
                 incremental_dilutive_shares=0, basic_reported_eps="-2", diluted_reported_eps="-2")])
        self.assertEqual(reconcile_eps(row, **self.kw)["classes"]["ord"]["diluted_eps"], "-2")
        row.update(parent_profit="1000", dilutive_parent_income_adjustment="100")
        row["classes"][0].update(basic_allocated_profit="1000", diluted_allocated_profit="1100",
                                 weighted_average_diluted_shares=200, incremental_dilutive_shares=100,
                                 basic_reported_eps="10", diluted_reported_eps="6")
        self.assertEqual(reconcile_eps(row, **self.kw)["classes"]["ord"]["diluted_eps"], "6")

    def test_weighted_schedule_split_issue_and_gap(self):
        rows = [dict(start="2024-01-01", end_exclusive="2024-01-11", outstanding_ex_treasury=100,
                     restatement_numerator=2, restatement_denominator=1, source_ref="split"),
                dict(start="2024-01-11", end_exclusive="2024-01-21", outstanding_ex_treasury=250,
                     restatement_numerator=1, restatement_denominator=1, source_ref="issue")]
        self.assertEqual(weighted_shares("2024-01-01", "2024-01-21", rows), Decimal("225"))
        with self.assertRaises(ValueError):
            weighted_shares("2024-01-01", "2024-01-21", rows[1:])

    def test_dilutive_instrument_order_and_loss_control_number(self):
        options = dict(instrument_ref="PSU", basis="AFTER_TAX_CONTINUING_OPERATIONS",
                       income_change="0", incremental_weighted_shares=20)
        convertible = dict(options, instrument_ref="convertible", income_change="90", incremental_weighted_shares=10)
        # The convertible is anti-dilutive after the more dilutive PSU is included.
        out = continuing_eps_dilution("1000", 100, [convertible, options])
        self.assertEqual((out["included"], out["excluded"]), (["PSU"], ["convertible"]))
        self.assertEqual(continuing_eps_dilution("-100", 100, [options])["included"], [])
        with self.assertRaises(ValueError):
            continuing_eps_dilution("100", 100, [options, options])
