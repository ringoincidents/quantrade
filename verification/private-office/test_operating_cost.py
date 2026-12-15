import tempfile,unittest
from pathlib import Path
from decimal import Decimal
import operating_cost as c
from manual_portfolio import backup
class Costs(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"db"
        self.x={"id":"a","expense_ref":"invoice-a","at":"2026-01-02T00:00:00Z","environment":"SCENARIO","category":"OPERATING","kind":"HOSTING","basis":"CASH_PAID","currency":"USD","amount":"5","fx_krw":"1400","included_in_nav":False,"evidence_sha":"a"*64,"void":False}
    def test_append_dedup_revision_backup_and_net(self):
        sha=c.append(self.path,self.x)
        self.assertEqual(c.append(self.path,self.x),sha)
        with self.assertRaises(ValueError):c.append(self.path,{**self.x,"id":"b"})
        with self.assertRaises(ValueError):c.append(self.path,{**self.x,"amount":"4"})
        c.append(self.path,{**self.x,"amount":"4"},sha)
        c.append(self.path,{**self.x,"id":"b","expense_ref":"invoice-b","category":"RD","currency":"KRW","fx_krw":"1","amount":"1000"})
        c.append(self.path,{**self.x,"id":"c","expense_ref":"invoice-c","included_in_nav":True})
        kw=dict(start="2026-01-01T00:00:00Z",end="2026-01-03T00:00:00Z",environment="SCENARIO",investment_pnl="10000")
        self.assertIsNone(c.report(self.path,**kw)["economic"])
        v=c.report(self.path,**kw,coverage_confirmed=True)
        self.assertEqual(Decimal(v["economic"]["operating_net"]),4400)
        self.assertEqual(Decimal(v["economic"]["rd_inclusive_net"]),3400)
        self.assertEqual(c.report(self.path,**{**kw,"environment":"MANUAL"})["count"],0)
        p=Path(self.tmp.name)/"backup";backup(self.path,p)
        self.assertEqual(c.report(p,**kw,coverage_confirmed=True),v)
    def test_unknown_rate_blocks_net(self):
        c.append(self.path,{**self.x,"fx_krw":None})
        r=c.report(self.path,"2026-01-01T00:00:00Z","2026-01-03T00:00:00Z","SCENARIO","10000",True)
        self.assertEqual(r["missing_fx"],1);self.assertIsNone(r["economic"])

    def test_shared_cash_paid_allocation_revision_and_no_duplicate(self):
        sha=c.append(self.path,self.x)
        plan={"environment":"SCENARIO","start":"2026-01-01T00:00:00Z","end":"2026-01-03T00:00:00Z","weights":{"a":{"Field":6000,"Lab":4000}},"cost_revision_sha":c.digest({"a":sha})}
        r=c.allocate_reference(self.path,plan,c.digest(plan))
        self.assertEqual(Decimal(r["allocation_krw"]["Field"]),4200)
        self.assertEqual(Decimal(r["allocation_krw"]["Lab"]),2800)
        self.assertFalse(r["additional_expense_created"])
        c.append(self.path,{**self.x,"amount":"4"},sha)
        with self.assertRaises(ValueError):c.allocate_reference(self.path,plan,c.digest(plan))
