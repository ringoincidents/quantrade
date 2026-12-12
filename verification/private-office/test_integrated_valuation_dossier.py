"""Integrated offline dossier regression; never touches live providers."""
import importlib.util
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest

DIR = Path(__file__).resolve().parents[2] / "research/valuation-inputs"
SPEC = importlib.util.spec_from_file_location("qt_integrated_dossier", DIR / "replay.py")
REPLAY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REPLAY)


class IntegratedDossierTests(unittest.TestCase):
    def test_full_replay(self):
        out=REPLAY.integrated_dossier(as_of="2026-12-13")
        self.assertEqual(out["state"],"COMPLETE_WITH_BLOCKERS")
        self.assertEqual(len(out["reports"]),7)
        self.assertEqual(len(out["fixture_sha256"]),8)
        self.assertEqual(len(out["methods"]),6)
        self.assertEqual(out["reports"]["earnings_and_share_classes"]["earnings"]["windows"]["5"]["median"],"39243791")
        self.assertEqual(Decimal(out["reports"]["cash"]["median_cash_after_gross_capex"]),Decimal("17258704.5"))
        self.assertEqual(len(out["reports"]["economic_profit"]["scenarios"]),24)
        self.assertEqual(out["reports"]["segments"]["sotp_gate"]["status"],"NOT_APPLICABLE")
        self.assertEqual(out["market_reference"]["sovereign_10y_pct"],"3.642")
        for method in out["methods"].values():
            self.assertEqual(method["gate"]["status"],"NOT_APPLICABLE")
            self.assertIsNone(method["fair_value_by_class"])
            self.assertTrue(set(method["missing_inputs"]) <= set(out["unresolved_inputs"]))
        self.assertEqual(out["cross_method_comparison"]["eligible_method_count"],0)
        self.assertIsNone(out["expected_total_return_pct"])
        self.assertFalse(out["valuation_authorized"])
        self.assertFalse(out["order_authorized"])
        json.dumps(out,allow_nan=False)

    def test_cutoff_and_no_false_raw_acceptance(self):
        with self.assertRaises(ValueError):
            REPLAY.integrated_dossier(as_of="2026-12-12")
        with patch.object(REPLAY,"check_sources"):
            out=REPLAY.integrated_dossier(as_of="2026-12-13",sources=Path("fixture"))
        self.assertFalse(out["fixture_hashes_are_source_acceptance"])
        self.assertFalse(out["independent_review"])
        self.assertEqual(out["methods"]["FCFE_DCF"]["gate"]["status"],"NOT_APPLICABLE")

    def test_secondary_quote_cannot_be_promoted(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            for path in DIR.glob("samsung*.json"):
                (root/path.name).write_bytes(path.read_bytes())
            market=root/"samsung_market_reference.json"
            data=json.loads(market.read_text())
            data["actual_wacc_pct"]="10"
            market.write_text(json.dumps(data))
            with patch.object(REPLAY,"HERE",root):
                with self.assertRaisesRegex(ValueError,"UNAPPROVED_MARKET_INPUT"):
                    REPLAY.integrated_dossier(as_of="2026-12-13")
