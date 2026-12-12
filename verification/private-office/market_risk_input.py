"""Point-in-time, same-market price risk for candidates, holdings and a benchmark.

analyze() expects one declared calendar (session and timezone-aware close_at)
and one series per asset with id, kind, source_ref, market, currency,
return_basis and rows (session, close, available_at). The panel's available_at
is the receipt time. end_session is the requested market date. All rows must
match the calendar exactly. No filling, FX conversion or portfolio weighting.

prepare_risk_input() binds an observed panel to an existing RiskOpinionInput
and the caller's complete held-ID scope for its RiskStateSnapshot.
"""
from dataclasses import replace
from decimal import Decimal, localcontext
from itertools import combinations
import math
from statistics import correlation, covariance, stdev, variance
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from feature_bridge import Blocked, MAX_SESSIONS, digest, evidence, instant, iso_day, need
from quantrade.capabilities.risk_opinion import RiskOpinionInput, RiskOpinionStatus

WINDOWS = (20, 60)
ANNUAL = math.sqrt(252)


def calendar(panel, as_of, end_session):
    receipt = instant(panel["available_at"])
    need(receipt <= instant(as_of), "PANEL_NOT_AVAILABLE")
    zone = ZoneInfo(panel["timezone"])
    sessions = panel["sessions"]
    need(isinstance(sessions, list) and 2 <= len(sessions) <= MAX_SESSIONS, "SESSION_COUNT")
    closes = {}
    prior = None
    for row in sessions:
        day = iso_day(row["session"])
        close = instant(row["close_at"])
        need(prior is None or prior < day, "DUPLICATE_OR_UNSORTED_SESSION")
        need(close.astimezone(zone).date() == day and close <= receipt, "SESSION_CLOSE_INVALID")
        closes[day] = close
        prior = day
    need(prior == iso_day(end_session), "REQUESTED_SESSION_MISMATCH")
    return closes, receipt


def aligned_prices(series, panel, closes, receipt):
    need(evidence(series["source_ref"]), "PRICE_SOURCE_MISSING")
    need(series["currency"] == panel["currency"], "COMMON_CURRENCY_OR_FX_REQUIRED")
    need(series["market"] == panel["market"] and series["return_basis"] == panel["return_basis"],
         "MARKET_OR_RETURN_BASIS_MISMATCH")
    rows = series["rows"]
    need(isinstance(rows, list) and len(rows) == len(closes), "MISSING_OR_EXTRA_ROWS")
    prices = {}
    for row in rows:
        day = iso_day(row["session"])
        need(day in closes, "TRADING_SESSION_MISMATCH")
        need(day not in prices, "DUPLICATE_PRICE_SESSION")
        need(closes[day] <= instant(row["available_at"]) <= receipt, "PRICE_NOT_AVAILABLE")
        value = row["close"]
        need(type(value) in (int, float, str), "PRICE_INVALID")
        price = Decimal(str(value))
        need(price.is_finite() and price > 0 and -20 <= price.adjusted() <= 30, "PRICE_INVALID")
        prices[day] = price
    return [prices[day] for day in closes]


def max_drawdown(prices):
    high = prices[0]
    deepest = Decimal(0)
    for price in prices:
        high = max(high, price)
        deepest = min(deepest, price / high - 1)
    return float(100 * deepest)


def variable(values):
    # Rounded input closes can introduce machine-scale noise into a flat series.
    return max(values) - min(values) > 16 * math.ulp(max(1.0, max(map(abs, values))))


def measure_window(returns, benchmark_id, n):
    sample = {asset: values[-n:] for asset, values in returns.items()}
    benchmark = sample[benchmark_id]
    stats = {}
    varying = {asset: variable(values) for asset, values in sample.items()}
    benchmark_variance = variance(benchmark) if varying[benchmark_id] else None
    for asset, values in sample.items():
        active = [v - b for v, b in zip(values, benchmark)]
        stats[asset] = {
            "annual_volatility_pct": 100 * ANNUAL * stdev(values),
            "annual_downside_deviation_pct": 100 * ANNUAL * math.sqrt(math.fsum(min(0, v)**2 for v in values) / n),
            "annual_tracking_error_pct": 100 * ANNUAL * stdev(active),
            "benchmark_beta": covariance(values, benchmark) / benchmark_variance if benchmark_variance else None,
        }
    pairs = {}
    for a, b in combinations(sorted(sample), 2):
        value = None
        if varying[a] and varying[b]:
            value = min(1.0, max(-1.0, correlation(sample[a], sample[b])))
        pairs.setdefault(a, {})[b] = value
    flat = sorted(asset for asset, valid in varying.items() if not valid)
    return {"sample_count": n, "assets": stats, "correlations": pairs, "flat_series": flat,
            "reason": "UNDEFINED_CORRELATION" if flat else None}


def analyze(panel, *, as_of, end_session):
    result = {"state":"BLOCKED", "reason":"PRICE_PANEL_MISSING", "available_returns":0,
              "nav_risk_measured":False, "independent_review":False, "order_authorized":False}
    if panel is None:
        return result
    try:
        need(panel["mode"] in ("OBSERVED", "SYNTHETIC"), "SOURCE_MODE")
        need(all(evidence(panel[k]) for k in ("market","calendar_ref","currency","benchmark_id")) and
             panel["return_basis"] in ("PRICE_RETURN","TOTAL_RETURN"), "PANEL_BASIS")
        closes, receipt = calendar(panel, as_of, end_session)
        benchmark = panel["benchmark_id"]
        returns, drawdowns = {}, {}
        need(isinstance(panel["series"], list) and len(panel["series"]) >= 2, "ASSET_AND_BENCHMARK_REQUIRED")
        with localcontext() as context:
            context.prec = 50
            for series in panel["series"]:
                asset = series["id"]
                need(evidence(asset) and asset not in returns, "INVALID_OR_DUPLICATE_ASSET")
                need(series["kind"] == ("MARKET_BENCHMARK" if asset == benchmark else "SECURITY"), "SERIES_KIND")
                prices = aligned_prices(series, panel, closes, receipt)
                # Same close-to-close log return and annualization convention as price_reference.
                returns[asset] = [math.log(float(b/a)) for a,b in zip(prices,prices[1:])]
                drawdowns[asset] = max_drawdown(prices)
        need(benchmark in returns, "BENCHMARK_MISSING")
        count = len(closes) - 1
        windows = {}
        for n in WINDOWS:
            if count < n:
                windows[str(n)] = {"sample_count":count, "reason":"INSUFFICIENT_RETURNS"}
            else:
                windows[str(n)] = measure_window(returns, benchmark, n)
        reasons = sorted({w["reason"] for w in windows.values() if w["reason"]})
        result.update(state="PARTIAL_REFERENCE" if reasons else "PRICE_RISK_REFERENCE",
                      reason=reasons[0] if reasons else None, mode=panel["mode"], start_session=next(iter(closes)).isoformat(),
                      end_session=end_session, available_returns=count, as_of=instant(as_of).isoformat(),
                      benchmark_id=benchmark, currency=panel["currency"], market=panel["market"],
                      return_basis=panel["return_basis"], source_sha256=digest(panel),
                      return_method="CLOSE_TO_CLOSE_LOG", annualization_sessions=252, downside_target_daily_log_return=0,
                      calendar_ref=panel["calendar_ref"], independent_calendar_verified=False,
                      max_price_drawdown_pct=drawdowns, windows=windows)
    except Blocked as exc:
        result["reason"] = str(exc)
    except (ValueError, TypeError, KeyError, ArithmeticError, ZoneInfoNotFoundError):
        result["reason"] = "INVALID_OR_MISSING_RISK_INPUT"
    return result


def prepare_risk_input(request: RiskOpinionInput, panel, *, end_session, holdings):
    """Return measurements and a prepared request, or REQUIRE_MORE_INFORMATION.

    The conservative correlation input is the maximum absolute candidate-to-held
    correlation across both windows. Worst-case scenarios, liquidity, policy and
    portfolio NAV state must already come from their own sources.
    """
    as_of = request.portfolio_assessment.constraints["as_of"]
    report = analyze(panel, as_of=as_of, end_session=end_session)
    reason = report["reason"]
    try:
        need(reason is None, reason)
        need(report["mode"] == "OBSERVED", "OBSERVED_RISK_PRICES_REQUIRED")
        need(holdings and holdings["complete"] is True and evidence(holdings["source_ref"]),
             "COMPLETE_HOLDINGS_SCOPE_REQUIRED")
        need(holdings["snapshot_id"] == request.state.snapshot_id and
             instant(holdings["as_of"]) == instant(request.state.as_of) <= instant(as_of), "HOLDINGS_SNAPSHOT_MISMATCH")
        need(instant(holdings["as_of"]) <= instant(holdings["available_at"]) <= instant(as_of),
             "HOLDINGS_NOT_AVAILABLE")
        need(bool(request.candidate.risk_refs), "SCENARIO_RISK_REFERENCES_REQUIRED")
        candidate = request.candidate.asset_id
        ids = holdings["asset_ids"]
        need(isinstance(ids, list) and ids and len(set(ids)) == len(ids) and all(evidence(i) for i in ids),
             "INVALID_HOLDINGS_SCOPE")
        assets = report["max_price_drawdown_pct"]
        need(candidate in assets and all(i in assets for i in ids), "MISSING_REQUIRED_ASSET")
        coefficients = []
        for n in WINDOWS:
            pairs = report["windows"][str(n)]["correlations"]
            for held in ids:
                a, b = sorted((candidate, held))
                coefficients.append(1.0 if a == b else abs(pairs[a][b]))
        refs = (*request.candidate.risk_refs, "sha256:" + report["source_sha256"], holdings["source_ref"])
        profile = replace(request.candidate, max_abs_correlation_to_portfolio=max(coefficients), risk_refs=refs)
        return {"status":"INPUT_PREPARED", "measurements":report, "request":replace(request, candidate=profile)}
    except Blocked as exc:
        reason = str(exc)
    except (TypeError, KeyError, ValueError):
        reason = "INVALID_OR_MISSING_HOLDINGS_SCOPE"
    return {"status":RiskOpinionStatus.REQUIRE_MORE_INFORMATION.value, "reason":reason,
            "measurements":report, "request":None}
