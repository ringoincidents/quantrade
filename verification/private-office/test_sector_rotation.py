"""Deterministic synthetic sector panels, including observed-mode contract tests."""
import unittest
from copy import deepcopy
from datetime import date, timedelta

from local_department_review import build
from research_handoff_audit import audit_task
from sector_rotation import analyze


def fixture():
    first = date(2026, 1, 5)
    sessions = []
    day = first
    while len(sessions) < 62:
        if day.weekday() < 5:  # deliberately synthetic calendar
            sessions.append({"session":day.isoformat(), "close_at":f"{day}T16:00:00Z",
                             "cutoff_at":f"{day}T18:00:00Z"})
        day += timedelta(days=1)
    basis = {"market":"FIXTURE","return_basis":"TOTAL_RETURN","currency":"USD"}
    def series(identifier, kind):
        return {**basis,"id":identifier,"kind":kind,"source_ref":"fixture:"+identifier,"rows":[]}
    market = series("M", "MARKET_INDEX")
    a, b = [series(s, "SECTOR_INDEX") for s in ("A", "B")]
    for i, session in enumerate(sessions):
        day = session["session"]
        row = {"session":day,"available_at":f"{day}T17:00:00Z"}
        market["rows"].append({**row,"close":{60:110,61:120}.get(i,100)})
        for sector, prices in [(a,{40:110,41:80,60:132,61:144}), (b,{60:143,61:108})]:
            sector["rows"].append({**row, "close":prices.get(i,100),
                "membership_sha256":sector["id"].lower()*64, "member_count":4,
                "observed_members":4, "advancing":3, "volume":300 if i==61 else 100,
                "traded_value":1500 if i==61 else 1000})
    return {**basis, "mode":"SYNTHETIC", "calendar_ref":"fixture:calendar",
            "timezone":"UTC", "universe_ref":"fixture:peer-set", "sector_ids":["A","B"],
            "universe_available_at":f"{first}T00:00:00Z","available_at":sessions[-1]["cutoff_at"],
            "sessions":sessions, "benchmark":market,"sectors":[a,b]}


def departments(facts, as_of):
    broker = {"finished_at":as_of,"accounts":[],"qualification":"SYNTHETIC"}
    portfolio = dict.fromkeys(("top3_securities_weight_fraction","hhi_securities","securities_value_krw"))
    return build(broker,portfolio,{"cells":[]},[],facts,{})


def handoff(depts):
    return audit_task({"id":"HO-02","inputs":"","work":"","acceptance":""},
                      {"departmental_outputs":depts},None)


class SectorRotationTests(unittest.TestCase):
    def setUp(self):
        self.panel = fixture()
        self.as_of = self.panel["available_at"]

    def check_block(self, panel, reason):
        r = analyze(panel, self.as_of)
        self.assertEqual((r["state"],r["reason"]),("BLOCKED",reason))
        self.assertNotIn("sectors", r)

    def test_aligned_relative_returns_ranks_and_activity(self):
        r = analyze(self.panel, self.as_of)
        self.assertEqual(r["state"],"SYNTHETIC_ONLY")
        a,b = r["sectors"]["A"],r["sectors"]["B"]
        # A: 144/80 versus 120/100, and 144/100 versus 120/100.
        self.assertEqual(a["20"]["relative_return_pct"],50)
        self.assertAlmostEqual(a["20"]["prior_relative_return_pct"],100*((132/110)/(110/100)-1))
        self.assertAlmostEqual(a["20"]["change_pp"],50-a["20"]["prior_relative_return_pct"])
        self.assertEqual(a["60"]["relative_return_pct"],20)
        self.assertEqual(a["60"]["change_pp"],0)
        self.assertEqual(b["60"]["relative_return_pct"],-10)
        for n in ("20","60"):
            self.assertEqual((a[n]["prior_rank"],a[n]["rank"],a[n]["rank_gain"]),(2,1,1))
            self.assertEqual(b[n]["rank_gain"],-1)
        self.assertEqual(a["volume_vs_prior20_mean_pct"],200)
        self.assertEqual(a["traded_value_vs_prior20_mean_pct"],50)
        self.assertEqual(a["advancing_fraction"],0.75)
        self.assertIsNone(r["net_capital_flow"])
        self.assertFalse(r["order_authorized"])

    def test_ties_and_order_independence(self):
        other = deepcopy(self.panel["sectors"][0])
        other["id"] = "C"
        self.panel["sector_ids"].append("C")
        self.panel["sectors"].append(other)
        sectors = analyze(self.panel,self.as_of)["sectors"]
        for n in ("20","60"):
            self.assertEqual([sectors[k][n]["rank"] for k in "ABC"],[1,3,1])
        self.panel["sectors"].reverse()
        self.assertEqual(sectors,analyze(self.panel,self.as_of)["sectors"])

    def test_panel_unavailable_and_proxies(self):
        self.check_block(None, "SECTOR_PANEL_MISSING")
        for kind in ("EQUITY","MARKET_INDEX"):
            self.panel["sectors"][0]["kind"] = kind
            self.check_block(self.panel,"SERIES_SOURCE_OR_KIND")
        self.panel["sectors"].pop()
        self.check_block(self.panel,"SECTOR_UNIVERSE_MISMATCH")

    def test_short_history_absent_row_mismatch_and_duplicate_session(self):
        p = deepcopy(self.panel)
        p["sessions"].pop(0)
        self.check_block(p,"INSUFFICIENT_SESSIONS")
        p = deepcopy(self.panel)
        p["benchmark"]["rows"].pop(20)
        self.check_block(p,"SERIES_LENGTH_MISMATCH")
        p = deepcopy(self.panel)
        p["sectors"][1]["rows"][22]["session"] = p["sessions"][21]["session"]
        self.check_block(p,"TRADING_SESSION_MISMATCH")
        self.panel["sessions"][33] = self.panel["sessions"][32]
        self.check_block(self.panel,"SESSION_ORDER")

    def test_membership_basis_breadth_and_activity_gates(self):
        for field, value, index, reason in [
            ("membership_sha256","e"*64,31,"MEMBERSHIP_CHANGED"),
            ("member_count",3,44,"MEMBERSHIP_CHANGED"),
            ("observed_members",3,-1,"BREADTH_INCOMPLETE"),
            ("advancing",5,-1,"BREADTH_INCOMPLETE"),
            ("close","NaN",3,"INVALID_NUMBER"),
        ]:
            p = deepcopy(self.panel)
            p["sectors"][0]["rows"][index][field] = value
            self.check_block(p,reason)
        p = deepcopy(self.panel)
        p["benchmark"]["return_basis"] = "PRICE_RETURN"
        self.check_block(p,"BASIS_MISMATCH")
        for row in self.panel["sectors"][1]["rows"][-21:-1]:
            row["volume"] = 0
        self.check_block(self.panel,"ZERO_ACTIVITY_BASELINE")

    def test_future_information_and_revisions(self):
        for src in ("benchmark","sector"):
            p = deepcopy(self.panel)
            series = p["benchmark"] if src=="benchmark" else p["sectors"][0]
            # Prior session's revision first published today cannot enter prior rank.
            series["rows"][-2]["available_at"] = self.as_of
            self.check_block(p,"VINTAGE_NOT_AVAILABLE_AT_CUTOFF")
        p = deepcopy(self.panel)
        p["universe_available_at"] = self.as_of
        self.check_block(p,"UNIVERSE_NOT_POINT_IN_TIME")
        p = deepcopy(self.panel)
        p["available_at"] = "2027-01-01T00:00:00Z"
        self.check_block(p,"PANEL_NOT_AVAILABLE")
        self.as_of = self.panel["sessions"][-2]["cutoff_at"]
        self.check_block(self.panel,"SESSION_CUTOFF")

    def test_department_and_handoff_evidence_modes(self):
        missing = departments({"MARKET:US":{"spy_return20_pct":5},"US:A":{"relative_spy20_pct":7}},self.as_of)
        self.assertEqual(missing["STR"]["facts"]["sector_rotation"]["reason"],"SECTOR_PANEL_MISSING")
        self.assertEqual(handoff(missing)["state"],"BLOCKED")
        depts = departments({"SECTOR_ROTATION_PANEL":self.panel},self.as_of)
        for role in ("TECH","STR"):
            self.assertEqual(depts[role]["facts"]["sector_rotation"]["state"],"SYNTHETIC_ONLY")
            self.assertEqual(depts[role]["state"],"BLOCKED")
        self.assertEqual(handoff(depts)["facts"],{})
        # Exercise the observed-source branch on fixture rows only.
        self.panel["mode"] = "OBSERVED"
        depts = departments({"SECTOR_ROTATION_PANEL":self.panel},self.as_of)
        self.assertEqual(depts["STR"]["state"],"PARTIAL_REFERENCE")
        audit = handoff(depts)
        self.assertEqual(audit["state"],"PARTIAL_INPUT_AUDIT")
        self.assertEqual(audit["facts"]["observed_sectors"],2)
        self.assertFalse(audit["facts"]["capital_flows_verified"])
        self.assertFalse(audit["handoff_accepted"])
