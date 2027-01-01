import unittest
from dataclasses import replace
from datetime import datetime,timedelta
from decimal import Decimal as D
from quantrade.workbench import local_report as report
from quantrade.workbench.entry_monitor import check_entry,Quote,Target
import portfolio_projection as portfolio
from scripts import qt_release_pin_plan as pins

class Observations(unittest.TestCase):
    def setUp(self):
        self.now=datetime.fromisoformat("2026-11-28T10:00:00+09:00")
        self.age=timedelta(seconds=10)
        self.q=Quote("KRX:000001",D("80"),"KRW",self.now-self.age,"fixture")

    def get(self,quotes):
        return report.current_quote(self.q.instrument,quotes,as_of=self.now,max_age=self.age)

    def test_exact_symbol_timestamp_and_decision_separation(self):
        q=self.get([self.q,replace(self.q,instrument="KRX:000002")])
        self.assertEqual((q.price,q.observed_at),(D("80"),self.q.observed_at))
        t=Target(q.instrument,D("100"),D(".20"),"KRW","v1","fixture",self.now-self.age,self.now+self.age)
        self.assertEqual(check_entry(q,t,as_of=self.now,max_age=self.age)["status"],"REVIEW")
        self.assertEqual(check_entry(q,None,as_of=self.now,max_age=self.age)["status"],"BLOCKED")

    def test_current_quote_ambiguous_missing_bad_or_stale(self):
        for data in ([],[self.q,self.q],[replace(self.q,price=D("NaN"))],[replace(self.q,currency="USD")],
                [replace(self.q,instrument="OTHER")],[replace(self.q,price=D("0"))],
                [replace(self.q,observed_at=self.now+self.age)],[replace(self.q,observed_at=self.now-2*self.age)],
                [replace(self.q,source="")],[replace(self.q,observed_at=self.now.replace(tzinfo=None))]):
            with self.assertRaises(ValueError):self.get(data)

    def test_two_accounts_cash_no_fx_assumption(self):
        base=dict(account_identity_sha="a"*64,identity_reconciled=True,environment="SCENARIO",
                  cash={"KRW":"10000","USD":"3.75"})
        other=dict(base,account_identity_sha="b"*64,cash={"KRW":"0","USD":"10"})
        view=portfolio.cash_by_account([base,other])
        self.assertEqual(view["accounts"][0]["cash"],base["cash"])
        self.assertEqual(view["accounts"][1]["cash"],other["cash"])
        self.assertFalse(view["order_authorized"] or view["identity_independently_verified"])
        self.assertNotIn("a"*64,str(view))
        self.assertNotIn("total_nav",view)
        for change in (dict(cash={"KRW":"0"}),dict(cash={"USD":"3","KRW":"-1"}),dict(cash={}),
                       dict(environment="LIVE"),dict(identity_reconciled=False),dict(account_identity_sha="a"*64),
                       dict(cash={"USD":"0","KRW":False}),dict(cash=None,buying_power={"USD":"123"})):
            with self.assertRaises(ValueError):portfolio.cash_by_account([base,dict(other,**change)])

    def test_staged_rollback_byte_for_byte(self):
        old,new="a"*40,"b"*40
        current={u:pins.render(u,old) for u in pins.UNITS}
        plan=pins.plan(current,old,new)
        proof=pins.rehearse(current,old,new)
        self.assertTrue(proof["verified_in_temporary_files"])
        self.assertFalse(proof["actual_rollback"] or proof["deployment_authorized"])
        for unit in pins.UNITS:
            self.assertEqual(proof["restored"][unit],plan[unit]["before_sha256"])
        bad=dict(current)
        bad["qt-broker-read"]+=b"unexpected"
        with self.assertRaises(ValueError):pins.rehearse(bad,old,new)
