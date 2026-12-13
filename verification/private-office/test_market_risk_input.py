"""Synthetic point-in-time fixtures. No account data, network or ledger."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
import math
import unittest

from market_risk_input import analyze, prepare_risk_input
from quantrade.capabilities.risk_opinion import (
    CandidateRiskProfile, RiskOpinionInput, RiskPolicySnapshot, RiskStateSnapshot, create_risk_opinion,
)
from quantrade.capabilities.risk_opinion_evaluation import _portfolio_assessment, reference_risk_opinions


CANDIDATE = "KRX:REFERENCE-A"
HELD = "KRX:REFERENCE-B"
BENCH = "MKT"


def fixture(count=60):
    days = []
    day = date(2026, 5, 4)
    while len(days) <= count:
        if day.weekday() < 5:
            days.append(day.isoformat())
        day += timedelta(days=1)
    shared = {"market":"FIXTURE", "currency":"KRW", "return_basis":"PRICE_RETURN"}
    series = []
    # On each full block of four days, A and B move oppositely and the
    # benchmark is orthogonal to both. Prices return to their opening level.
    for asset, directions in [(CANDIDATE,(1,-1,1,-1)),(HELD,(-1,1,-1,1)),(BENCH,(1,1,-1,-1))]:
        price = Decimal(100)
        rows = []
        for i, day in enumerate(days):
            if i:
                price *= Decimal(2) ** directions[(i-1) % 4]
            rows.append({"session":day, "available_at":day+"T08:05:00Z", "close":str(price)})
        series.append({**shared, "id":asset, "kind":"MARKET_BENCHMARK" if asset==BENCH else "SECURITY",
                       "source_ref":"fixture:"+asset, "rows":rows})
    return {**shared, "mode":"SYNTHETIC", "benchmark_id":BENCH, "series":series, "timezone":"Asia/Seoul",
            "sessions":[{"session":d,"close_at":d+"T08:00:00Z"} for d in days],
            "calendar_ref":"fixture:weekday-calendar", "available_at":days[-1]+"T08:10:00Z"}


def measure(panel):
    return analyze(panel,as_of=panel["available_at"],end_session=panel["sessions"][-1]["session"])


class MarketRiskTests(unittest.TestCase):
    def test_known_correlations_volatility_downside_tracking_error_and_recovered_drawdown(self):
        p = fixture()
        p["series"][1]["rows"].reverse()  # align by session, never by input order
        r = measure(p)
        self.assertEqual(r["state"], "PRICE_RISK_REFERENCE")
        self.assertEqual(r["mode"], "SYNTHETIC")
        self.assertEqual(r["available_returns"], 60)
        self.assertEqual(r["max_price_drawdown_pct"], {CANDIDATE:-50, HELD:-50, BENCH:-75})
        for n in (20,60):
            w = r["windows"][str(n)]
            self.assertEqual(w["sample_count"], n)
            self.assertAlmostEqual(w["correlations"][CANDIDATE][HELD], -1.0)
            self.assertAlmostEqual(w["correlations"][CANDIDATE][BENCH], 0.0)
            stats = w["assets"][CANDIDATE]
            self.assertAlmostEqual(stats["annual_volatility_pct"],100*math.log(2)*math.sqrt(252*n/(n-1)))
            self.assertAlmostEqual(stats["annual_downside_deviation_pct"],100*math.log(2)*math.sqrt(252/2))
            self.assertAlmostEqual(stats["annual_tracking_error_pct"],stats["annual_volatility_pct"]*math.sqrt(2))
            self.assertEqual(w["assets"][BENCH]["annual_tracking_error_pct"], 0)
            self.assertAlmostEqual(stats["benchmark_beta"], 0)
            self.assertAlmostEqual(w["assets"][BENCH]["benchmark_beta"], 1)
        self.assertFalse(r["nav_risk_measured"])

    def test_windows_use_trailing_returns(self):
        p = fixture()
        # B tracks A exactly for the last 20, after 40 opposite daily returns.
        p["series"][1]["rows"][-21:] = deepcopy(p["series"][0]["rows"][-21:])
        w = measure(p)["windows"]
        self.assertAlmostEqual(w["20"]["correlations"][CANDIDATE][HELD], 1)
        self.assertAlmostEqual(w["60"]["correlations"][CANDIDATE][HELD], -1/3)

    def test_partial_history_and_constant_growth(self):
        for count in (19,20,59):
            r = measure(fixture(count))
            self.assertEqual((r["state"],r["available_returns"]),("PARTIAL_REFERENCE",count))
            self.assertEqual(r["windows"]["60"],{"reason":"INSUFFICIENT_RETURNS","sample_count":count})
            self.assertEqual("assets" in r["windows"]["20"],count>=20)
        p = fixture()
        for i,row in enumerate(p["series"][1]["rows"]):
            row["close"] = str(2**i)  # nonconstant prices, constant returns
        r = measure(p)
        self.assertEqual(r["reason"], "UNDEFINED_CORRELATION")
        for w in r["windows"].values():
            self.assertIsNone(w["correlations"][CANDIDATE][HELD])
            self.assertEqual(w["flat_series"],[HELD])

    def test_missing_duplicate_basis_and_session_mismatch(self):
        self.assertEqual(analyze(None,as_of="2026-10-05T00:00:00Z",end_session="2026-10-02")["reason"],
                         "PRICE_PANEL_MISSING")
        for change, reason in [
            (lambda p:p["series"][0]["rows"].pop(22), "MISSING_OR_EXTRA_ROWS"),
            (lambda p:p["series"][0]["rows"][4].update(session=p["sessions"][3]["session"]), "DUPLICATE_PRICE_SESSION"),
            (lambda p:p["sessions"].insert(5,p["sessions"][4]), "DUPLICATE_OR_UNSORTED_SESSION"),
            (lambda p:p["series"][0]["rows"][10].update(session="2026-04-05"), "TRADING_SESSION_MISMATCH"),
            (lambda p:p["series"][1].update(id=CANDIDATE), "INVALID_OR_DUPLICATE_ASSET"),
            (lambda p:p["series"][0].update(currency="USD"), "COMMON_CURRENCY_OR_FX_REQUIRED"),
            (lambda p:p["series"][0].update(return_basis="TOTAL_RETURN"), "MARKET_OR_RETURN_BASIS_MISMATCH"),
            (lambda p:p["series"][0]["rows"][0].update(close=0), "PRICE_INVALID"),
            (lambda p:p["series"].pop(), "BENCHMARK_MISSING"),
        ]:
            with self.subTest(reason):
                p = fixture()
                change(p)
                r = measure(p)
                self.assertEqual((r["state"],r["reason"]),("BLOCKED",reason))
                self.assertNotIn("windows",r)

    def test_lookahead(self):
        p = fixture()
        end = p["sessions"][-1]["session"]
        self.assertEqual(analyze(p,as_of=end+"T08:09:59Z",end_session=end)["reason"],"PANEL_NOT_AVAILABLE")
        self.assertEqual(analyze(p,as_of=p["available_at"],end_session=p["sessions"][-2]["session"])["reason"],
                         "REQUESTED_SESSION_MISMATCH")
        for unavailable in (end+"T08:10:01Z", end+"T07:59:59Z"):
            p["series"][0]["rows"][-1]["available_at"] = unavailable
            self.assertEqual(measure(p)["reason"],"PRICE_NOT_AVAILABLE")

    def test_risk_opinion_adapter_and_blockers(self):
        # Exercise observed-mode admission using only the synthetic evaluation harness.
        base = reference_risk_opinions()["cases"]["pass_with_limits"]
        request = RiskOpinionInput(_portfolio_assessment(), CandidateRiskProfile(**base["candidate"]),
                                   RiskPolicySnapshot(**base["policy"]), RiskStateSnapshot(**base["state"]))
        holdings = {"as_of":request.state.as_of, "available_at":request.state.as_of,
                    "complete":True,"asset_ids":[HELD],"snapshot_id":request.state.snapshot_id,
                    "source_ref":"fixture:holdings"}
        p = fixture()
        def prepare(req=request):
            return prepare_risk_input(req,p,end_session=p["sessions"][-1]["session"],holdings=holdings)
        self.assertEqual(prepare()["reason"],"OBSERVED_RISK_PRICES_REQUIRED")
        p["mode"] = "OBSERVED"
        prepared = prepare()
        updated = prepared["request"]
        self.assertEqual(prepared["status"],"INPUT_PREPARED")
        self.assertAlmostEqual(updated.candidate.max_abs_correlation_to_portfolio,1)
        self.assertEqual(updated.candidate.worst_case_return_pct,request.candidate.worst_case_return_pct)
        self.assertEqual(updated.state,request.state)
        opinion = create_risk_opinion(updated)
        self.assertIn("CORRELATION_LIMIT_BREACH",opinion.reasons)
        self.assertFalse(opinion.authority["committee_decision_created"])
        # A valid panel cannot supply missing liquidity for an otherwise eligible case.
        no_liquidity = replace(updated, candidate=replace(updated.candidate,estimated_exit_days=None),
                               policy=replace(updated.policy,max_abs_correlation_to_portfolio=1.0))
        self.assertEqual(create_risk_opinion(prepare(no_liquidity)["request"]).status,"REQUIRE_MORE_INFORMATION")
        for field,value,reason in [
            ("snapshot_id","other","HOLDINGS_SNAPSHOT_MISMATCH"),
            ("complete",False,"COMPLETE_HOLDINGS_SCOPE_REQUIRED"),
            ("asset_ids",["absent"],"MISSING_REQUIRED_ASSET"),
            ("available_at","2027-01-01T00:00:00Z","HOLDINGS_NOT_AVAILABLE"),
        ]:
            old = holdings[field]
            holdings[field] = value
            blocked = prepare()
            self.assertEqual((blocked["status"],blocked["request"],blocked["reason"]),("REQUIRE_MORE_INFORMATION",None,reason))
            holdings[field] = old
        for row in p["series"][0]["rows"]:
            row["close"] = 100
        self.assertEqual(prepare()["reason"],"UNDEFINED_CORRELATION")
