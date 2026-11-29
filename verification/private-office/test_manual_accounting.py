import tempfile
import unittest
from pathlib import Path
from decimal import Decimal
import manual_portfolio as s
import manual_journal as j
import manual_accounting as a

def snap(day,cash,positions=(),usd="0",fx=None):
    return {"as_of":f"2026-01-{day:02d}T00:00:00+00:00","cash":{"KRW":cash,"USD":usd},"fx_usd_krw":fx,
        "positions":[{"symbol":"TEST","currency":"KRW","quantity":q,"average_price":avg,"mark":p} for q,avg,p in positions]}
def event(id,day,kind,**kw):
    v={"id":id,"kind":kind,"at":f"2026-01-{day:02d}T00:00:00+00:00","currency":"KRW","symbol":None,"quantity":None,"price":None,"fee":None,"amount":None,"note":None}
    v.update(kw);return v

class AccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/"manual.sqlite"
    def setup_case(self):
        s.append(self.db,snap(1,"1000"))
        j.append(self.db,event("buy",2,"BUY",symbol="TEST",quantity="10",price="20",fee="10"))
        j.append(self.db,event("sell",3,"SELL",symbol="TEST",quantity="4",price="30",fee="4"))
        j.append(self.db,event("div",4,"DIVIDEND",symbol="TEST",amount="6"))
        j.append(self.db,event("deposit",5,"DEPOSIT",amount="100"))
        s.append(self.db,snap(5,"1012",[("6","20","30")]))
        s.append(self.db,snap(6,"1012",[("6","20","35")]))
    def test_reconciled_native_pnl_twr_mwr(self):
        self.setup_case()
        r=a.read(self.db)
        self.assertEqual(r["state"],"OWNER_LEDGER_RECONCILED")
        self.assertEqual(Decimal(r["realized_native"]["KRW"]),32)
        self.assertEqual(Decimal(r["unrealized_native"]["KRW"]),84)
        p=r["performance"]
        self.assertEqual(Decimal(p["investment_pnl"]),122)
        self.assertEqual(Decimal(p["net_external_flows"]),100)
        self.assertEqual(p["mwr"]["state"],"COMPUTED")
        self.assertFalse(r["broker_confirmed"])
    def test_correction_blocks_until_reconciled(self):
        self.setup_case()
        rec=next(x for x in j.read(self.db)["records"] if x["event"]["id"]=="deposit")
        j.append(self.db,event("deposit",5,"DEPOSIT",amount="200"),rec["digest"])
        self.assertEqual(a.read(self.db)["reason"],"CASH_MISMATCH")
    def test_missing_flow_boundary_does_not_fake_twr(self):
        s.append(self.db,snap(1,"1000"))
        j.append(self.db,event("deposit",2,"DEPOSIT",amount="100"))
        s.append(self.db,snap(3,"1100"))
        r=a.read(self.db)
        self.assertIsNone(r["performance"])
        self.assertEqual(r["performance_blocker"],"FLOW_BOUNDARY_OR_FX_MISSING")
    def test_multiple_sign_changes_block_xirr(self):
        marks=[{"at":"2026-01-01T00:00:00Z","nav_after_flow":"100","external_flow":"0"},
               {"at":"2026-02-01T00:00:00Z","external_flow":"-150"},
               {"at":"2026-03-01T00:00:00Z","external_flow":"100"},
               {"at":"2026-04-01T00:00:00Z","nav_after_flow":"60","external_flow":"0"}]
        self.assertEqual(a.irr(marks)["state"],"BLOCKED")
    def test_known_annual_xirr(self):
        marks=[{"at":"2025-01-01T00:00:00Z","nav_after_flow":"100","external_flow":"0"},
               {"at":"2026-01-01T00:00:00Z","nav_after_flow":"110","external_flow":"0"}]
        self.assertAlmostEqual(a.irr(marks)["annualized_fraction"],.1,10)

    def test_existing_owner_holdings_cost_and_fx(self):
        def usd(day,rate,mark):
            return {"as_of":f"2026-01-{day:02d}T00:00:00+00:00","cash":{"KRW":"0","USD":"100"},"fx_usd_krw":rate,
              "positions":[{"symbol":"TEST","currency":"USD","quantity":"10","average_price":"8","mark":mark}]}
        s.append(self.db,usd(1,"1000","10"))
        s.append(self.db,usd(2,"1100","11"))
        r=a.read(self.db)
        self.assertEqual(r["opening_cost_basis"],"OWNER_REPORTED_AVERAGE_UNVERIFIED")
        self.assertEqual(Decimal(r["unrealized_native"]["USD"]),30)
        self.assertEqual(Decimal(r["fx_attribution"]["fx_carry_krw"]),20000)
        self.assertEqual(Decimal(r["fx_attribution"]["local_asset_and_income_krw"]),11000)
        self.assertEqual(Decimal(r["performance"]["investment_pnl"]),31000)
    def test_same_timestamp_trades_do_not_infer_order(self):
        s.append(self.db,snap(1,"1000"))
        j.append(self.db,event("a",2,"BUY",symbol="TEST",quantity="1",price="10",fee="0"))
        j.append(self.db,event("b",2,"SELL",symbol="TEST",quantity="1",price="10",fee="0"))
        s.append(self.db,snap(3,"1000"))
        self.assertEqual(a.read(self.db)["reason"],"AMBIGUOUS_EVENT_ORDER")
