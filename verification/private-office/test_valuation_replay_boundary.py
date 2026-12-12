"""Fixed public-filing replay boundary regression, no provider I/O."""
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

DIR = Path(__file__).resolve().parents[2] / "research/valuation-inputs"
SPEC = importlib.util.spec_from_file_location("qt_valuation_replay", DIR / "replay.py")
REPLAY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(REPLAY)


class ReplayBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((DIR / "samsung.json").read_text())

    def run_case(self, **kwargs):
        return REPLAY.replay(self.case, as_of="2026-12-12", **kwargs)

    def test_no_source_or_value_certification(self):
        out = self.run_case()
        self.assertEqual(out["source_checks"]["eps_note_cells"], "NOT_RECHECKED")
        self.assertFalse(out["source_checks"]["independent_source_acceptance"])
        self.assertEqual(out["valuation"]["state"], "BLOCKED")
        self.assertIsNone(out["valuation"]["classes"])

    def test_document_hash_is_not_all_cell_coverage(self):
        with patch.object(REPLAY, "check_sources") as check:
            out = self.run_case(sources=Path("synthetic"))
            check.assert_called_once()
        self.assertEqual(out["source_checks"]["document_sha256"], "MATCHED")
        self.assertEqual(out["source_checks"]["eps_note_cells"], "MATCHED")
        self.assertEqual(out["source_checks"]["year_end_share_movement_cells"], "NOT_RECHECKED")
        self.assertEqual(out["source_checks"]["charter_rights_text"], "NOT_RECHECKED")
        self.assertFalse(out["source_checks"]["independent_source_acceptance"])

    def test_eps_annual_profit_mismatch(self):
        self.case["annual"][-1]["profit"] = "44260957"
        with self.assertRaisesRegex(ValueError, "EPS_ANNUAL_PROFIT_PARITY"):
            self.run_case()

    def test_missing_eps_class(self):
        self.case["eps"][-1]["classes"].pop()
        with self.assertRaisesRegex(ValueError, "SAMSUNG_EPS_CLASS_COVERAGE"):
            self.run_case()

    def test_missing_year_end_class(self):
        self.case["year_end_2025"].pop("preference")
        with self.assertRaisesRegex(ValueError, "SAMSUNG_YEAR_END_CLASS_COVERAGE"):
            self.run_case()

    def test_missing_annual_period(self):
        self.case["annual"].pop(0)
        with self.assertRaisesRegex(ValueError, "SAMSUNG_ANNUAL_PERIOD_COVERAGE"):
            self.run_case()

    def test_unavailable_charter(self):
        self.case["documents"]["charter"]["known_by"] = "2026-12-12"
        with self.assertRaisesRegex(ValueError, "CHARTER_NOT_AVAILABLE"):
            self.run_case()
