import unittest
from datetime import date
from quantrade.workbench.session_calendar import annual_reference,scheduled_sessions_between,latest_scheduled_close
class Annual(unittest.TestCase):
    def test_us_holidays_and_early_close(self):
        for market in ("XNYS","XNAS"):
            self.assertEqual(annual_reference(market,date(2026,7,3))["state"],"CLOSED")
            self.assertIn("13:00",annual_reference(market,date(2026,12,24))["close_at"])
            self.assertIn("-04:00",annual_reference(market,date(2026,7,2))["open_at"])
            self.assertEqual(len(scheduled_sessions_between(market,date(2026,11,20),date(2026,11,27))),4)
    def test_kr_partial_fail_closed_and_f08_unchanged(self):
        self.assertEqual(annual_reference("XKRX",date(2026,12,31))["state"],"CLOSED")
        self.assertEqual(annual_reference("XKRX",date(2026,12,30))["state"],"UNKNOWN")
        with self.assertRaises(ValueError):scheduled_sessions_between("XKRX",date(2026,12,24),date(2026,12,31))
        from datetime import datetime
        with self.assertRaises(ValueError):latest_scheduled_close("XNYS",datetime.fromisoformat("2026-12-24T19:00:00-05:00"))
