"""Point-in-time annual diagnostics in one declared unit and accounting perimeter."""
from decimal import Decimal, localcontext
from statistics import mean, median

from normalized_earnings import _date, _money, _ref, adjusted_profit

# The evidence a method needs depends on the business. Selection remains research.
METHODS = {
    "SEMICONDUCTOR": {"FULL_CYCLE", "OPERATING_MARGIN", "ROIC"},
    "ENERGY": {"FULL_CYCLE", "OPERATING_MARGIN", "ROIC"},
    "MANUFACTURING": {"OPERATING_MARGIN", "ROIC", "FULL_CYCLE"},
    "SOFTWARE": {"OPERATING_MARGIN", "ROIC"},
    "BANK": {"RETURN_ON_EQUITY"}, "INSURANCE": {"RETURN_ON_EQUITY"},
    "CONSUMER": {"OPERATING_MARGIN", "ROIC"},
}


def _review(record, as_of):
    _ref(record["source_ref"])
    if _date(record["available_date"]) >= _date(as_of):
        raise ValueError("FUTURE_REVIEW")


def benchmarks(rows, *, issuer, currency, unit, as_of, adjusted=False):
    """Compare trailing windows on the same history. No extrapolation or zero-fill."""
    if not rows or unit not in {"MAJOR", "MILLION_MAJOR"} or currency not in {"KRW", "USD"}:
        raise ValueError("ANNUAL_INPUT_REQUIRED")
    previous = None
    values = []
    for row in rows:
        end, known = _date(row["period_end"]), _date(row["available_date"])
        if (row["issuer"] != issuer or row["currency"] != currency or row["unit"] != unit or
                row["scope"] != "CONSOLIDATED_PARENT" or not end < known < _date(as_of)):
            raise ValueError("PERIOD_BASIS_OR_PROVENANCE")
        if previous and (end.year != previous.year + 1 or end.month != previous.month or
                         end.day != previous.day):
            raise ValueError("DUPLICATE_MISSING_OR_CHANGED_FISCAL_YEAR")
        _ref(row["filing_ref"])
        value = _money(row["profit"])
        previous = end
        if adjusted:
            review = row.get("adjustment_review")
            if not review:
                raise ValueError("NO_AFTER_TAX_PARENT_REVIEW")
            _review(review, as_of)
            if _date(review["available_date"]) < known:
                raise ValueError("REVIEW_PREDATES_SOURCE")
            items = review["items"]
            for item in items:
                if item["cash_character"] not in {"CASH", "NONCASH", "MIXED"} or item["recurrence"] != "NONRECURRING":
                    raise ValueError("UNRESOLVED_ADJUSTMENT_CHARACTER")
            # Convert the 04A KRW-major adjustment contract explicitly.
            if unit != "MAJOR" or currency != "KRW":
                raise ValueError("04A_ADJUSTMENTS_REQUIRE_KRW_MAJOR_UNITS")
            value = adjusted_profit(value, items, review["source_ref"])
        values.append(value)
    stats = {}
    with localcontext() as ctx:
        ctx.prec = 50
        for n in (3, 5, 7, 10):
            sample = values[-n:]
            if len(sample) < n:
                stats[str(n)] = {"state": "INSUFFICIENT_HISTORY", "available": len(sample)}
                continue
            ordered = sorted(sample)
            trim = n // 5  # symmetric 20% tails, rounded down
            stats[str(n)] = {"mean": str(mean(sample)), "median": str(median(sample)),
                             "trimmed_mean": str(mean(ordered[trim:n-trim])), "trim_each_tail": trim}
    return {"basis": "ADJUSTED_PARENT" if adjusted else "FILED_PARENT", "unit": unit,
            "currency": currency, "latest": str(values[-1]), "windows": stats,
            "adopted_normal_earnings": None}


def driver_estimate(method, *, industry, driver, as_of):
    """A documented scenario, in the declared currency's full units."""
    if method not in METHODS.get(industry, ()):
        raise ValueError("METHOD_OUTSIDE_INDUSTRY_PROFILE")
    _review(driver, as_of)
    if driver["unit"] != "MAJOR" or driver["currency"] not in {"USD", "KRW"}:
        raise ValueError("DRIVER_CURRENCY_OR_UNIT")
    _ref(driver["structural_comparability_ref"])  # FX, inflation, perimeter and regime
    if method == "FULL_CYCLE":
        rows = driver["rows"]
        for ref in ("cycle_start_ref", "cycle_end_ref", "industry_indicators_ref"):
            _ref(driver[ref])
        benchmarks(rows, issuer=driver["issuer"], currency=driver["currency"],
                   unit="MAJOR", as_of=as_of, adjusted=True)
        if len(rows) < 2 or _date(rows[-1]["available_date"]) > _date(driver["available_date"]):
            raise ValueError("CYCLE_COVERAGE")
        vals = [adjusted_profit(_money(r["profit"]), r["adjustment_review"]["items"],
                                r["adjustment_review"]["source_ref"]) for r in rows]
        estimate = mean(vals)
    elif method == "RETURN_ON_EQUITY":
        equity = _money(driver["parent_common_equity"])
        if equity <= 0:
            raise ValueError("NONPOSITIVE_EQUITY")
        estimate = equity * _money(driver["normalized_roe_pct"]) / 100
        return {"estimate": str(estimate), "basis": "COMMON_EQUITY_INCOME_SCENARIO", "method": method}
    else:
        revenue = _money(driver["revenue"])
        if revenue <= 0:
            raise ValueError("NONPOSITIVE_REVENUE")
        if method == "OPERATING_MARGIN":
            tax = _money(driver["operating_tax_pct"])
            if not 0 <= tax <= 100:
                raise ValueError("TAX_RATE")
            nopat = revenue * _money(driver["normalized_ebit_margin_pct"]) / 100 * (1 - tax / 100)
        else:
            turnover = _money(driver["sales_to_invested_capital"])
            if turnover <= 0:
                raise ValueError("CAPITAL_TURNOVER")
            nopat = revenue / turnover * _money(driver["normalized_roic_pct"]) / 100
        estimate = nopat + _money(driver["after_tax_nonoperating_net_of_financing"]) - _money(driver["nci_income"])
    return {"estimate": str(estimate), "basis": "PARENT_INCOME_SCENARIO", "method": method}
