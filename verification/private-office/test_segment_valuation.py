import json
from decimal import Decimal
from pathlib import Path
import unittest
from segment_valuation import segment_diagnostics, synthetic_sotp, SEGMENTS

ROOT=Path(__file__).resolve().parents[2]/"research/valuation-inputs"

class SegmentTests(unittest.TestCase):
    def inputs(self):
        return tuple(json.loads((ROOT/name).read_text())[-4:] for name in
            ("samsung_segments.json","samsung_operating.json","samsung_cash.json"))

    def run_case(self,*rows,as_of="2026-12-13"):
        return segment_diagnostics(*rows,as_of=as_of)

    def test_pinned_reconciliation(self):
        out=self.run_case(*self.inputs())
        self.assertEqual(len(out["years"]),4)
        y=out["years"][-1]
        self.assertEqual(y["segments"]["DS"]["operating_profit"],"24858075")
        self.assertEqual(y["reported_intercompany_revenue"],"-30114556")
        self.assertEqual(Decimal(y["unallocated_residual_after_reported_reconciliation"]["operating_profit"]),242924)
        self.assertLess(Decimal(out["years"][1]["segments"]["DS"]["reported_margin_pct"]),0)
        self.assertIsNone(y["segments"]["DS"]["roic"])
        self.assertEqual(out["sotp_gate"]["status"],"NOT_APPLICABLE")
        self.assertIsNone(out["parent_equity_value"])

    def test_cross_statement_and_missing_part(self):
        r,o,c=self.inputs()
        r[-1]["consolidated"]["operating_profit"]="1"
        with self.assertRaisesRegex(ValueError,"CONSOLIDATED_PARITY"):
            self.run_case(r,o,c)
        r,o,c=self.inputs()
        r[-1]["segments"].pop()
        with self.assertRaisesRegex(ValueError,"SEGMENT_COVERAGE"):
            self.run_case(r,o,c)

    def test_vintage_and_units(self):
        with self.assertRaises(ValueError):
            self.run_case(*self.inputs(),as_of="2026-12-12")
        r,o,c=self.inputs()
        c[-1]["unit"]="MAJOR"
        with self.assertRaises(ValueError):
            self.run_case(r,o,c)

class SyntheticSotpTests(unittest.TestCase):
    def fixture(self):
        def v(x):
            return dict(value=str(x),currency="KRW",unit="MAJOR",valuation_date="2026-01-01",source_ref="fixture")
        return dict(scope="SYNTHETIC_ONLY",currency="KRW",unit="MAJOR",valuation_date="2026-01-01",
            parts=[dict(id=k,basis="ENTERPRISE_VALUE_EX_CORPORATE_BRIDGE",**v(x))
                   for k,x in zip((*SEGMENTS,"OTHER"),(100,200,50,30,10))],
            bridge={k:v(x) for k,x in zip(("corporate_and_elimination_pv","excess_cash","nonoperating_investments",
                "gross_financial_debt_including_leases","other_debtlike_claims","nci_value"),(-20,40,10,60,5,15))},
            bridge_basis="NONOVERLAPPING_GROSS_DEBT_AND_ASSETS",nonoverlap_ref="fixture")

    def test_synthetic_bridge(self):
        out=synthetic_sotp(self.fixture())
        self.assertEqual(Decimal(out["enterprise_value"]),370)
        self.assertEqual(Decimal(out["parent_equity_value"]),340)
        self.assertIsNone(out["fair_value_by_class"])
        self.assertFalse(out["valuation_authorized"])

    def test_reject_public_or_inconsistent_scope(self):
        case=self.fixture()
        case["scope"]="PUBLIC_FILINGS"
        with self.assertRaises(ValueError):
            synthetic_sotp(case)
        case=self.fixture()
        case["parts"][0]["valuation_date"]="2026-01-02"
        with self.assertRaisesRegex(ValueError,"SOTP_BASIS_MISMATCH"):
            synthetic_sotp(case)
        case=self.fixture()
        case["bridge"]["net_debt"]=case["bridge"]["gross_financial_debt_including_leases"]
        with self.assertRaisesRegex(ValueError,"SOTP_BRIDGE_COVERAGE"):
            synthetic_sotp(case)
