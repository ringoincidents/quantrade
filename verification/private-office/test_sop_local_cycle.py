import unittest,tempfile
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import Mock
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.organization import OrganizationRuntime
import sop_local_cycle as c
import broker_daily_work as daily
from price_packet import pack,LABELS

class LocalCycleTest(unittest.TestCase):
    def test_actual_reference_projection_uses_transferred_price(self):
        at=datetime.fromisoformat("2026-12-08T10:30:00+00:00")
        price=pack({k:{"state":"KEY_MISSING"} for k in LABELS},at,
            {"DGS2":{"state":"OBSERVED","date":"2026-12-07","value":4.0},
             "DGS10":{"state":"OBSERVED","date":"2026-12-07","value":4.5},
             "DEXKOUS":{"state":"UNAVAILABLE"}})
        envelope={"schema":"QT-DAILY-REFERENCE-TRANSFER-v1","fundamental":None,
            "price_reference":price,"decision_authorized":False,"order_authorized":False}
        a=daily.market_assessment((1,"a"*64,envelope))
        self.assertEqual(a["facts"]["MARKET:US"]["yield_10y_2y_bp"],50)
        self.assertEqual(a["verified_daily_cells"],0)
        self.assertFalse(a["decision_authorized"])
    def test_local_cycle_never_invents_account_or_market(self):
        now=datetime.fromisoformat("2026-12-08T19:55:00+09:00")
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            k=InstitutionalKernel()
            try:
                org=OrganizationRuntime(k);run=Mock();attach=Mock();market=Mock(return_value=None)
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                self.assertEqual(a["reference_analysis"],"AWAIT_ACTUAL_ACCOUNT_AND_PORTFOLIO")
                run.assert_not_called();attach.assert_not_called()
                for name in ("2026-12-08.json","portfolio-2026-12-08.json"):(root/name).touch()
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                self.assertEqual(a["reference_analysis"],"AWAIT_PUBLIC_ARCHIVE")
                run.assert_not_called()
                market.return_value=(1,"a"*64,{})
                a=c.cycle(org,now,run_daily=run,archive_dir=root,attach=attach,market_today=market,clock=lambda:now)
                run.assert_called_once()
                self.assertEqual(a["reference_analysis"],"LOCAL_REFERENCE_ANALYZED")
                self.assertEqual(a["verified_completed"],0)
                self.assertFalse(a["order_authorized"])
                self.assertTrue(k.verify_ledger_chain())
            finally:k.close()

    def test_scope_uses_holdings_not_fixed_sample_and_stress_is_securities_only(self):
        from reference_assessment import assessment
        from local_department_review import build
        a=assessment({},held_issuers=["US:NEW","KRX:123456","US:NEW"])
        self.assertEqual(a["required_cells"],99)
        self.assertEqual(a["issuer_count"],2)
        self.assertEqual(a["reference_cells"],0)
        self.assertEqual({x["subject"] for x in a["cells"] if x["scope"]=="ISSUER"},{"US:NEW","KRX:123456"})
        broker={"finished_at":"2026-12-08T10:35:00+00:00","qualification":"SEQUENTIAL_NOT_ATOMIC",
                "accounts":[{"holdings":[{"currency":"USD","quantity":"2","market_value":"100","unrealized_pnl":"10"}]}]}
        port={"securities_value_krw":None,"top3_securities_weight_fraction":None,"hhi_securities":None}
        r=build(broker,port,a,[],{}, {})
        self.assertEqual(len(r),15)
        self.assertEqual(r["RISK"]["facts"]["securities_stress_native"]["USD"]["20"],"-20")
        self.assertIsNone(r["RISK"]["facts"]["actual_nav_stress"])
        self.assertEqual(r["PERF"]["facts"]["unrealized_pnl_native"]["USD"],"10")
        self.assertEqual(r["IC"]["state"],"BLOCKED")
        self.assertTrue(all(not x["accepted"] and not x["order_authorized"] for x in r.values()))

    def test_inventory_movement_not_performance(self):
        from local_department_review import compare_observed_securities
        from decimal import Decimal
        def snap(at,positions):
            return {"finished_at":at,"source":"TOSS_REST","accounts":[{"holdings":[
                {"currency":"USD","symbol":symbol,"quantity":q,"market_value":v}
                for symbol,q,v in positions]}]}
        p=snap("2026-12-08T10:35:00+00:00",[("A","2","100"),("B","1","20")])
        n=snap("2026-12-09T10:35:00+00:00",[("A","3","180"),("C","1","40")])
        r=compare_observed_securities(p,n);rows={x["symbol"]:x for x in r["positions"]}
        self.assertEqual(Decimal(rows["A"]["mark_effect_native"]),Decimal(20))
        self.assertEqual(Decimal(rows["A"]["quantity_effect_native"]),Decimal(60))
        self.assertIsNone(rows["B"]["mark_effect_native"])
        self.assertIsNone(rows["C"]["quantity_effect_native"])
        self.assertIsNone(r["total_return"])
        self.assertFalse(r["account_scope_reconciled"])
        with self.assertRaises(ValueError):compare_observed_securities(n,p)
