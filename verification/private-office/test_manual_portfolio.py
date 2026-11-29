import tempfile
import unittest
from pathlib import Path
from manual_portfolio import normalize, append, latest
from portfolio_projection import Blocked

def sample():
    return {"as_of":"2026-01-01T00:00:00+00:00","positions":[
        {"symbol":"TEST","currency":"USD","quantity":"2","average_price":"9","mark":"10"}],
        "cash":{"KRW":"1000","USD":"0"},"fx_usd_krw":"1400"}

class ManualPortfolioTests(unittest.TestCase):
    def test_manual_nav_and_pnl(self):
        x=normalize(sample())
        self.assertEqual(x["nav_krw"],"29000")
        self.assertEqual(x["positions"][0]["unrealized_pnl"],"2")
        self.assertEqual(x["source"],"MANUAL")
        self.assertFalse(x["order_authorized"])
        self.assertFalse(x["decision_authorized"])
        self.assertIsNone(x["total_return"])
    def test_missing_cash_and_fx_fail_closed(self):
        x=sample(); x["cash"]={}
        self.assertIsNone(normalize(x)["nav_krw"])
        x=sample(); del x["fx_usd_krw"]
        self.assertIsNone(normalize(x)["nav_krw"])
    def test_duplicates_and_unknown_fields(self):
        x=sample(); x["positions"]*=2
        with self.assertRaises(Blocked): normalize(x)
        x=sample(); x["account_id"]="not permitted"
        with self.assertRaises(Blocked): normalize(x)
    def test_persist_idempotent_and_revision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"manual.db"
            h=append(p,sample())
            self.assertEqual(h,append(p,sample()))
            self.assertEqual(latest(p)["nav_krw"],"29000")
            x=sample(); x["positions"][0]["mark"]="11"
            self.assertNotEqual(h,append(p,x))
            self.assertEqual(latest(p)["nav_krw"],"31800")
            self.assertEqual(p.stat().st_mode & 0o777,0o600)
    def test_insecure_directory_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); p.chmod(0o755)
            with self.assertRaises(Blocked): append(p/"manual.db",sample())
