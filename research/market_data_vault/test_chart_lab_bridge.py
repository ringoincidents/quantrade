"""Offline native seam tests; no network or external models."""
import unittest
import test_feature_bridge as fixtures
from feature_bridge import Blocked
from chart_lab_bridge import build_chart_lab_fixture
from indicators import sma, ema, rsi_wilder, atr_wilder, ma_geometry

class NativeChartLabTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.BridgeTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def run_chart(self, as_of="2026-02-01T00:00:00Z"):
        f = self.fixture
        return build_chart_lab_fixture(f.db, f.dataset, as_of, f.plan)

    def test_native_series(self):
        r = self.run_chart()
        b = r["chart"]["bars"]
        c, h, l = ([x[k] for x in b] for k in ("close", "high", "low"))
        self.assertEqual(r["chart"]["renderer_contract"], "quantrade_chart_v1")
        for n in (5, 20, 60, 200):
            self.assertEqual(r["chart"]["overlays"][f"SMA_{n}"], sma(c, n))
        self.assertEqual(r["panels"]["EMA_12"], ema(c, 12))
        self.assertEqual(r["panels"]["RSI_14"], rsi_wilder(c, 14))
        self.assertEqual(r["panels"]["ATR_14"], atr_wilder(h, l, c, 14))
        self.assertEqual(r["panels"]["MA_GEOMETRY_5_20_60"], ma_geometry(c))
        self.assertEqual(r["panels"]["RSI_14"][-1], r["evidence"]["features"]["RSI:WILDER:14"]["value"])
        self.assertEqual(r["indicator_definitions"]["RSI"]["id"], "RSI:WILDER_NEUTRAL_FLAT:v1")
        self.assertFalse(r["order_authorized"])
        self.assertFalse(r["external_ai_authorized"])

    def test_future_revision_not_visible(self):
        before = self.run_chart()
        self.fixture.load("revision", [["2026-01-26",125,127,124,126,1000,"2026-02-02T00:00:00Z"]])
        self.assertEqual(before, self.run_chart())
        self.assertNotEqual(before["evidence"]["snapshot_sha256"],
                            self.run_chart("2026-02-03T00:00:00Z")["evidence"]["snapshot_sha256"])

    def test_missing_session_blocks(self):
        self.fixture.db.execute("DELETE FROM bars WHERE session='2026-01-13'")
        self.fixture.db.commit()
        with self.assertRaisesRegex(Blocked, "MISSING_SESSION"):
            self.run_chart()

    def test_non_fixture_blocks(self):
        self.fixture.db.execute("UPDATE datasets SET provider='UnapprovedProvider' WHERE id=?", (self.fixture.dataset,))
        self.fixture.db.commit()
        with self.assertRaisesRegex(Blocked, "NON_FIXTURE_IN_SYNTHETIC_MODE"):
            self.run_chart()

    def test_active_transaction_not_mutated(self):
        db = self.fixture.db
        db.execute("BEGIN")
        try:
            with self.assertRaisesRegex(ValueError, "CALLER_TRANSACTION_ACTIVE"):
                self.run_chart()
            self.assertTrue(db.in_transaction)
        finally:
            db.rollback()
