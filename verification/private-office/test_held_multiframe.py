import unittest
from datetime import date, datetime, timedelta

from held_candles import features
from held_multiframe import observed_multiframe
from research_handoff_audit import audit_task


def bar(timestamp, price=10):
    return {"timestamp": timestamp, "open": str(price), "high": str(price+4),
            "low": str(price-3), "close": str(price+1), "volume": "0.015"}


def snapshot(bars, at, *, currency="USD"):
    return {"observed_at": at, "rows": [{"state": "PARTIAL_ERROR", "failure_code": "CANDLE_CURSOR",
            "symbol": "FIXTURE", "currency": currency, "daily": bars, "minute": []}]}


class HeldMultiframeTests(unittest.TestCase):
    def test_local_year_month_and_monday_boundaries(self):
        bars = [bar("2025-12-30T20:00:00Z", 10), bar("2026-01-01T00:15:00Z", 8),
                bar("2026-01-02T20:00:00Z", 12), bar("2026-01-05T20:00:00Z", 14)]
        cutoff = "2026-01-05T21:00:00Z"
        chart = features(snapshot(bars, cutoff))
        row = chart["rows"][0]
        self.assertEqual(row["state"], "PARTIAL_ERROR")
        multi = row["frames"]["daily"]["multiframe"]
        self.assertFalse(multi["finality_verified"])
        for frame, start, end, expected in [
            ("W", "2025-12-29", "2026-01-04", ("10", "16", "5", "13", "0.045", 3)),
            ("M", "2025-12-01", "2025-12-31", ("10", "14", "5", "9", "0.030", 2)),
            ("Y", "2025-01-01", "2025-12-31", ("10", "14", "5", "9", "0.030", 2)),
        ]:
            first, current = multi["frames"][frame]["periods"]
            self.assertEqual((first["period_start"], first["period_end"]), (start, end))
            self.assertEqual(tuple(first[k] for k in ("open","high","low","close","volume","observed_days")), expected)
            self.assertEqual(first["calendar_state"], "ELAPSED")
            self.assertGreater(first["unobserved_weekdays_through_cutoff"], 0)
            self.assertEqual(current["calendar_state"], "IN_PROGRESS")
            self.assertIsNone(multi["frames"][frame]["elapsed_sma5"])
        kr = observed_multiframe(bars, "KRW", datetime.fromisoformat(cutoff))
        self.assertEqual(kr["frames"]["Y"]["periods"][0]["observed_days"], 1)
        audit = audit_task({"id":"HO-04","inputs":"","work":"","acceptance":""},
                           {"departmental_outputs":{"TECH":{"facts":{"held_chart_reference":chart}}}}, None)
        self.assertEqual(audit["facts"]["observed_period_counts"], {"W":2,"M":2,"Y":2})
        self.assertFalse(audit["handoff_accepted"])
        self.assertFalse(audit["facts"]["corporate_actions_verified"])

    def test_sma_excludes_current_period_and_breaks_on_gaps(self):
        start = date(2026, 3, 2)  # spans the US daylight-saving transition
        bars = [bar(f"{start + timedelta(days=i)}T20:00:00Z", 10+i)
                for i in range(36) if i % 7 < 5]
        cutoff = datetime.fromisoformat(bars[-1]["timestamp"])
        def weekly(rows):
            return observed_multiframe(rows, "USD", cutoff)["frames"]["W"]
        full = weekly(bars)
        self.assertEqual(full["elapsed_sma5"], 29)
        self.assertEqual(weekly(bars[:-1]+[bar(bars[-1]["timestamp"], 999)])["elapsed_sma5"], 29)
        self.assertIsNone(weekly(bars[:-1])["elapsed_sma5"])
        for removed in ([8], range(5,10)):
            short = weekly([b for i,b in enumerate(bars) if i not in removed])
            self.assertEqual(short["sma5_state"], "INSUFFICIENT_HISTORY")
            if len(removed) == 5:
                self.assertTrue(short["periods"][1]["empty_periods_before"])
            else:
                self.assertEqual(short["periods"][1]["unobserved_weekdays_through_cutoff"], 1)

    def test_cutoff_and_duplicate_local_day(self):
        stamp = "2026-12-08T10:00:00+00:00"
        for bars, cutoff in (([bar(stamp)], "2026-12-08T09:59:59Z"),
                             ([bar(stamp),bar("2026-12-08T10:01:00Z")], "2026-12-09T00:00:00Z")):
            with self.assertRaises(ValueError):
                features(snapshot(bars, cutoff))
        row = features(snapshot([], stamp))["rows"][0]
        self.assertEqual(row["frames"], {})
        self.assertEqual(row["multiframe_state"], "NO_DAILY_DATA")
