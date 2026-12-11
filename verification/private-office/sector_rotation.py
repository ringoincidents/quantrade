"""Dated sector-index research input for the departmental market_facts mapping.

SECTOR_ROTATION_PANEL is one market/currency/return basis, with a declared
calendar and comparison universe. Sessions carry venue close and end-of-day
research cutoff instants. Each series supplies one ordered, dated observation
per session, including the first availability of that vintage. Sector rows also
carry the PIT roster digest, roster and breadth coverage counts, advances versus
the prior close, share volume and traded value in the panel currency.
"""
from decimal import Decimal, localcontext
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from feature_bridge import Blocked, digest, evidence, instant, iso_day, need
from indicators import volume_ratio

WINDOW = 62  # 60-session return at each of two consecutive closes
PERIODS = (20, 60)


def amount(value, *, positive=False):
    need(type(value) in (int, float, str), "INVALID_NUMBER")
    number = Decimal(str(value))
    need(number.is_finite() and number >= 0 and (not positive or number > 0), "INVALID_NUMBER")
    # Keep reference metrics representable as finite JSON numbers.
    need(number == 0 or -20 <= number.adjusted() <= 30, "NUMBER_OUT_OF_RANGE")
    return number


def window(panel, as_of):
    sessions = panel["sessions"]
    need(isinstance(sessions, list) and len(sessions) >= WINDOW, "INSUFFICIENT_SESSIONS")
    zone = ZoneInfo(panel["timezone"])
    dates, closes, cutoffs = [], [], []
    for session in sessions[-WINDOW:]:
        day = iso_day(session["session"])
        close, cutoff = instant(session["close_at"]), instant(session["cutoff_at"])
        need(close.astimezone(zone).date() == day and close <= cutoff <= as_of, "SESSION_CUTOFF")
        need(not dates or (dates[-1] < day and cutoffs[-1] < close), "SESSION_ORDER")
        dates.append(day)
        closes.append(close)
        cutoffs.append(cutoff)
    need(instant(panel["universe_available_at"]) <= closes[0], "UNIVERSE_NOT_POINT_IN_TIME")
    need(cutoffs[-1] <= instant(panel["available_at"]) <= as_of, "PANEL_NOT_AVAILABLE")
    return dates, closes, cutoffs


def observations(series, panel, kind, dates, closes, cutoffs):
    need(series["kind"] == kind and evidence(series["id"]) and evidence(series["source_ref"]),
         "SERIES_SOURCE_OR_KIND")
    need(all(series[k] == panel[k] for k in ("market", "currency", "return_basis")), "BASIS_MISMATCH")
    rows = series["rows"]
    need(isinstance(rows, list) and len(rows) == len(panel["sessions"]), "SERIES_LENGTH_MISMATCH")
    rows = rows[-WINDOW:]
    for row, day, close, cutoff in zip(rows, dates, closes, cutoffs):
        need(iso_day(row["session"]) == day, "TRADING_SESSION_MISMATCH")
        need(close <= instant(row["available_at"]) <= cutoff, "VINTAGE_NOT_AVAILABLE_AT_CUTOFF")
    return rows, [amount(row["close"], positive=True) for row in rows]


def relative_return(prices, benchmark, end, periods):
    # Same gross-return ratio convention as the SPY-relative assessment.
    start = end - periods
    return 100 * ((prices[end] * benchmark[start]) / (prices[start] * benchmark[end]) - 1)


def ranks(values):
    # Competition ranks, including a gap after a tie (1, 1, 3).
    result = {}
    for rank, value in enumerate(sorted(values, reverse=True), 1):
        result.setdefault(value, rank)
    return result


def sector_metrics(rows, prices, benchmark):
    first = rows[0]
    roster = first["membership_sha256"]
    size = first["member_count"]
    need(isinstance(roster, str) and re.fullmatch("[0-9a-f]{64}", roster), "MEMBERSHIP_MISSING")
    need(type(size) is int and size > 0, "MEMBERSHIP_MISSING")
    for row in rows:
        need(row["membership_sha256"] == roster and type(row["member_count"]) is int and
             row["member_count"] == size, "MEMBERSHIP_CHANGED")
    last = rows[-1]
    need(type(last["observed_members"]) is int and last["observed_members"] == size and
         type(last["advancing"]) is int and 0 <= last["advancing"] <= size, "BREADTH_INCOMPLETE")
    metrics = {"advancing_fraction": last["advancing"] / size, "member_count": size,
               "membership_sha256": roster}
    for field in ("volume", "traded_value"):
        values = [float(amount(row[field])) for row in rows[-21:]]
        ratio = volume_ratio(values, 20)[-1]
        need(ratio is not None, "ZERO_ACTIVITY_BASELINE")
        metrics[field + "_vs_prior20_mean_pct"] = 100 * (ratio - 1)
    strength = {n: (relative_return(prices, benchmark, -2, n),
                    relative_return(prices, benchmark, -1, n)) for n in PERIODS}
    return metrics, strength


def analyze(panel, as_of):
    result = {"state":"BLOCKED", "reason":"SECTOR_PANEL_MISSING", "mode":None,
              "net_capital_flow":None, "decision_authorized":False, "order_authorized":False}
    if panel is None:
        return result
    try:
        now = instant(as_of)
        need(panel["mode"] in ("OBSERVED", "SYNTHETIC"), "SOURCE_MODE")
        result["mode"] = panel["mode"]
        need(all(evidence(panel[k]) for k in ("market","currency","calendar_ref","universe_ref")) and
             panel["return_basis"] in ("PRICE_RETURN","TOTAL_RETURN"), "PANEL_BASIS")
        dates, closes, cutoffs = window(panel, now)
        universe, sectors = panel["sector_ids"], panel["sectors"]
        need(isinstance(universe, list) and len(universe) >= 2 and all(evidence(s) for s in universe)
             and len(set(universe)) == len(universe), "SECTOR_UNIVERSE")
        need(isinstance(sectors, list) and len(sectors) == len(universe) and
             {s["id"] for s in sectors} == set(universe), "SECTOR_UNIVERSE_MISMATCH")
        market = panel["benchmark"]
        need(market["id"] not in universe, "BENCHMARK_IS_SECTOR")
        _, benchmark = observations(market, panel, "MARKET_INDEX", dates, closes, cutoffs)
        metrics, strengths = {}, {}
        with localcontext() as context:
            context.prec = 50
            for s in sectors:
                rows, prices = observations(s, panel, "SECTOR_INDEX", dates, closes, cutoffs)
                metrics[s["id"]], strengths[s["id"]] = sector_metrics(rows, prices, benchmark)
            for n in PERIODS:
                prior = ranks(v[n][0] for v in strengths.values())
                current = ranks(v[n][1] for v in strengths.values())
                # Competition ranking: equal strength shares rank, no ID tiebreak.
                for sid, values in strengths.items():
                    before, after = values[n]
                    old_rank, rank = prior[before], current[after]
                    metrics[sid][str(n)] = {"relative_return_pct":float(after),
                        "prior_relative_return_pct":float(before), "change_pp":float(after-before),
                        "rank":rank, "prior_rank":old_rank, "rank_gain":old_rank-rank}
        result.update(state="SYNTHETIC_ONLY" if panel["mode"]=="SYNTHETIC" else "OBSERVED_REFERENCE",
                      reason=None, market=panel["market"], currency=panel["currency"], return_basis=panel["return_basis"],
                      benchmark=market["id"], calendar_ref=panel["calendar_ref"], universe_ref=panel["universe_ref"],
                      independent_calendar_verified=False, independent_membership_verified=False,
                      session=dates[-1].isoformat(), prior_session=dates[-2].isoformat(),
                      as_of=now.isoformat(), sector_count=len(metrics), sectors=metrics, source_sha256=digest(panel))
    except Blocked as exc:
        result["reason"] = str(exc)
    except (KeyError, TypeError, ValueError, ArithmeticError, ZoneInfoNotFoundError):
        result["reason"] = "INVALID_OR_MISSING_SECTOR_INPUT"
    return result
