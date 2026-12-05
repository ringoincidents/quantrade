import unittest
from datetime import date,datetime
from quantrade.workbench.session_calendar import review_windows,availability_diagnostic
class SOPCalendar(unittest.TestCase):
    def session(self,market,day,o,c):
        return {"market":market,"session_date":day.isoformat(),"state":"SCHEDULED","source":"fixture","version":"fixture","open_at":o,"close_at":c}
    def test_kr_us_dst_and_short_day(self):
        d=date(2026,11,27)
        kr=review_windows("XKRX",d,official_session=self.session("XKRX",d,"2026-11-27T09:00:00+09:00","2026-11-27T15:30:00+09:00"))
        self.assertIn("09:20",kr["windows"][0]["start"])
        self.assertIn("14:30",kr["points"]["reconcile_open_orders"])
        us=review_windows("XNYS",d,official_session=self.session("XNYS",d,"2026-11-27T09:30:00-05:00","2026-11-27T13:00:00-05:00"))
        self.assertEqual(us["kst"]["open"],"2026-11-27T23:30:00+09:00")
        self.assertEqual(us["kst"]["close"],"2026-11-28T03:00:00+09:00")
        day=date(2026,7,2)
        summer=review_windows("XNYS",day,official_session=self.session("XNYS",day,"2026-07-02T09:30:00-04:00","2026-07-02T16:00:00-04:00"))
        self.assertEqual(summer["kst"]["open"],"2026-07-02T22:30:00+09:00")
        short=review_windows("XNYS",d,official_session=self.session("XNYS",d,"2026-11-27T09:30:00-05:00","2026-11-27T11:00:00-05:00"))
        self.assertEqual(short["windows"],[])
        with self.assertRaises(ValueError):review_windows("XKRX",d,official_session={})
    def test_availability_expiry(self):
        now=datetime.fromisoformat("2026-11-29T12:30:00+09:00")
        p=datetime.fromisoformat("2026-11-29T13:00:00+09:00")
        a={"state":"AVAILABLE","explicit":True,"at":"2026-11-29T12:00:00+09:00"}
        self.assertEqual(availability_diagnostic(a,now,plan_expiry=p)["reason"],"UNSAFE_ORDER_VALIDITY")
        v=availability_diagnostic(a,now,plan_expiry=p,broker_expiry_confirmed=True,explicit_approval=True)
        self.assertEqual(v["state"],"REFERENCE_CONDITIONS_MET");self.assertFalse(v["order_authorized"])
        self.assertEqual(availability_diagnostic(a,p,plan_expiry=p)["reason"],"AVAILABILITY_EXPIRED")
