import unittest
from copy import deepcopy
from datetime import datetime

from local_department_review import compare_observed_securities
from ordinary_order_read import parse_page
from ordinary_quantity_review import quantity_review


def stamp(day, minute):
    return f"2026-12-{day}T10:{minute}:00+00:00"


def snapshot(day, usd, krw):
    return {"source": "TOSS_REST", "started_at": stamp(day,"00"), "finished_at": stamp(day,"01"),
            "accounts": [{"snapshot_account_index": 1, "holdings": [
                {"currency": c, "symbol": "TEST", "quantity": q, "market_value": q}
                for c, q in (("USD",usd),("KRW",krw)) if q != "0"]}]}


class OrdinaryQuantityTests(unittest.TestCase):
    def setUp(self):
        self.opening = snapshot(10, "0", "7")
        self.closing = snapshot(11, "3", "5")
        self.now = datetime.fromisoformat(stamp(11,"10"))
        self.account = {"snapshot_account_index": 1,
                        "OPEN": {"state":"COMPLETE_QUERY", "orders":[]},
                        "CLOSED": {"state":"COMPLETE_QUERY", "orders":[]}}
        self.packet = {"schema":"QT-ORDINARY-ORDER-OBSERVATION-v1", "observed_at":stamp(11,"05"),
                       "accounts":[self.account], "ordinary_open_scope_complete":True,
                       "closed_window_complete":True, "closed_window_basis":"orderedAt KST",
                       "closed_from":"2026-12-04", "closed_to":"2026-12-11"}

    def add_order(self, ident, status, filled, *, group="CLOSED", qty="10", ccy="USD", side="BUY"):
        order = {"orderId":ident,"status":status,"currency":ccy,"side":side,"symbol":"TEST",
                 "orderedAt":stamp(10,"30"),"quantity":qty,
                 "execution":{"filledAt":stamp(10,"32") if filled != "0" else None, "filledQuantity":filled}}
        page, _ = parse_page({"orders":[order],"hasNext":False,"nextCursor":None},group,self.now)
        self.account[group]["orders"].extend(page)
        return page[0]

    def review(self):
        movement = compare_observed_securities(self.opening,self.closing)
        return quantity_review(self.opening,self.closing,movement,self.packet,self.now)

    def test_match_new_position_partial_canceled_and_pending(self):
        self.add_order("partial","PARTIAL_FILLED","3",group="OPEN")
        self.add_order("canceled","CANCELED","2",ccy="KRW",side="SELL")
        self.add_order("never-filled","CANCELED","0")
        self.add_order("pending","PENDING","0",group="OPEN")
        result = self.review()
        self.assertEqual(result["state"],"QUANTITY_REFERENCE_ONLY")
        self.assertEqual(result["order_status_counts_at_observation"],{"PARTIAL_FILLED":1,"CANCELED":2,"PENDING":1})
        self.assertEqual([p["timed_net_fill"] for p in result["positions"]],["-2","3"])
        self.assertEqual(result["currencies"],{c:{"OBSERVED_QUANTITY_MATCH":1} for c in ("USD","KRW")})
        self.assertIsNone(result["realized_pnl"])
        self.assertIsNone(result["total_return"])
        self.assertFalse(result["account_scope_reconciled"])

    def test_mismatch_and_position_exit_with_fractional_sale(self):
        self.opening = snapshot(10,"1.00000001","7")
        self.closing = snapshot(11,"0","8")
        self.add_order("sell","FILLED","1.00000001",qty="1.00000001",side="SELL")
        self.add_order("buy","FILLED","2",qty="2",ccy="KRW")
        result = self.review()
        self.assertEqual(result["state"],"BLOCKED")
        krw,usd = result["positions"]
        self.assertEqual(krw["unexplained_quantity"],"-1")
        self.assertEqual(usd["state"],"OBSERVED_QUANTITY_MATCH")
        self.assertFalse(result["cash_reconciled"])

    def test_round_trip_and_small_fractional_fill(self):
        self.closing = snapshot(11,"0","7")
        for side in ("BUY", "SELL"):
            self.add_order(side,"FILLED","0.00000001",qty="0.00000001",side=side)
        usd = self.review()["positions"][1]
        self.assertEqual(usd["state"],"OBSERVED_QUANTITY_MATCH")
        self.assertEqual((usd["buy_fill_quantity"],usd["sell_fill_quantity"]),("0.00000001","0.00000001"))

    def test_duplicates_and_conflict(self):
        row = self.add_order("same","PARTIAL_FILLED","3",group="OPEN")
        other = deepcopy(row)
        self.account["CLOSED"]["orders"].append(other)
        result = self.review()
        self.assertEqual(result["duplicate_rows_excluded"],1)
        self.assertEqual(result["positions"][1]["timed_net_fill"],"3")
        other["filled_quantity"] = "4"
        result = self.review()
        self.assertEqual(result["reason"],"CONFLICTING_ORDER_OBSERVATIONS")
        self.assertEqual(result["positions"],[])

    def test_missing_fill_and_cumulative_boundary(self):
        row = self.add_order("fill","PARTIAL_FILLED","3",group="OPEN")
        for placed, filled, reason in [
            (stamp(10,"30"),None,"FILL_TIME_MISSING"),
            (stamp(10,"01"),stamp(10,"30"),"CUMULATIVE_FILL_AT_BOUNDARY"),
            (stamp(10,"30"),stamp(11,"00"),"CUMULATIVE_FILL_AT_BOUNDARY"),
        ]:
            row.update(ordered_at=placed,filled_at=filled)
            pos = self.review()["positions"][1]
            self.assertEqual(pos["blockers"],[reason])
            self.assertEqual(pos["timed_net_fill"],"0")
        row.update(filled_quantity=None)
        self.assertIn("FILLED_QUANTITY_MISSING",self.review()["positions"][1]["blockers"])

    def test_uncovered_window_account_and_incomplete_query(self):
        self.packet["closed_from"] = "2026-12-11"
        self.assertEqual(self.review()["reason"],"ORDER_WINDOW_INCOMPLETE")
        self.packet["closed_from"] = "2026-12-04"
        self.account["CLOSED"]["state"] = "PARTIAL_PAGE"
        self.assertEqual(self.review()["reason"],"ORDER_QUERY_INCOMPLETE")
        self.account["snapshot_account_index"] = 2
        self.assertEqual(self.review()["reason"],"ORDER_ACCOUNT_SCOPE")
        self.opening["accounts"].append({"snapshot_account_index":2,"holdings":[]})
        self.assertEqual(self.review()["reason"],"HOLDINGS_ACCOUNT_SCOPE")
        self.packet = None
        self.assertEqual(self.review()["reason"],"ORDER_ARCHIVE_MISSING")

    def test_future_inputs_and_later_orders(self):
        row = self.add_order("future","FILLED","3",qty="3")
        row.update(ordered_at=stamp(11,"02"),filled_at=stamp(11,"03"))
        self.assertEqual(self.review()["positions"][1]["timed_net_fill"],"0")
        row.update(filled_at=stamp(11,"06"))
        self.assertEqual(self.review()["reason"],"ORDER_TIME_INVALID")
        self.now = datetime.fromisoformat(stamp(11,"04"))
        self.assertEqual(self.review()["reason"],"OBSERVATION_WINDOW_INVALID")
