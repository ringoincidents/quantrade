import tempfile
import sqlite3
import unittest
from pathlib import Path
import manual_journal as j
import manual_portfolio as store

def event(eid,kind="BUY",**kw):
    e={"id":eid,"kind":kind,"at":"2026-01-02T00:00:00+00:00","currency":"USD","symbol":None,"quantity":None,"price":None,"amount":None,"fee":None,"note":None}
    e.update(kw);return e

class JournalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"manual.sqlite"
    def test_cash_flows_and_trade_not_double_counted(self):
        j.append(self.path,event("a","DEPOSIT",amount="100"))
        j.append(self.path,event("b",symbol="TEST",quantity="2",price="10",fee="1"))
        j.append(self.path,event("c","SELL",symbol="TEST",quantity="1",price="12",fee="1"))
        j.append(self.path,event("d","DIVIDEND",symbol="TEST",amount="3"))
        j.append(self.path,event("e","WITHDRAWAL",amount="5"))
        x=j.read(self.path)
        self.assertEqual(x["totals"]["USD"],{"cash_delta":"88","external_flow":"95","dividend":"3","cost":"2"})
        self.assertIsNone(x["realized_pnl"])
        self.assertIsNone(x["twr"])
        self.assertFalse(x["order_authorized"])
    def test_revision_void_and_backup(self):
        e=event("a","DEPOSIT",amount="100")
        digest=j.append(self.path,e)
        self.assertEqual(j.append(self.path,e),digest)
        with self.assertRaises(ValueError):j.append(self.path,event("a","DEPOSIT",amount="90"))
        new=j.append(self.path,event("a","DEPOSIT",amount="90"),digest)
        j.append(self.path,event("a","VOID",note="fixture correction"),new)
        self.assertEqual(j.read(self.path)["totals"]["USD"]["external_flow"],"0")
        b=Path(self.tmp.name)/"backup.sqlite"
        store.backup(self.path,b)
        self.assertEqual(j.read(self.path),j.read(b))
    def test_tamper_and_invalid(self):
        with self.assertRaises(ValueError):j.append(self.path,event("a","BUY",symbol="TEST",quantity="1",price="10"))
        j.append(self.path,event("b","FEE",amount="1"))
        with sqlite3.connect(self.path) as db:db.execute("UPDATE manual_events SET payload='{}'")
        with self.assertRaisesRegex(ValueError,"EVENT_HASH_MISMATCH"):j.read(self.path)
