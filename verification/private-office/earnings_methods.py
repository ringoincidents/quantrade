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
        if len(rows) < 2 or any(
                max(_date(row["available_date"]), _date(row["adjustment_review"]["available_date"])) >
                _date(driver["available_date"]) for row in rows):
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


def reinvestment_diagnostics(operating_rows, cash_rows, *, issuer, currency, as_of):
    """Matched annual accounting observations; lag ratios are NOT ROIIC or causal."""
    from owner_cash import capex_diagnostics
    cash = capex_diagnostics(cash_rows, issuer=issuer, currency=currency, as_of=as_of)
    if not isinstance(operating_rows, (list, tuple)) or len(operating_rows) != len(cash_rows):
        raise ValueError("OPERATING_CASH_COVERAGE")
    result = []
    with localcontext() as ctx:
        ctx.prec = 50
        for op, cr, cd in zip(operating_rows, cash_rows, cash["years"]):
            end, known = _date(op["period_end"]), _date(op["available_date"])
            if (op["issuer"] != issuer or op["currency"] != currency
                    or op["unit"] != "MILLION_MAJOR" or op["basis"] != "CONSOLIDATED_AS_REPORTED"
                    or op["period_end"] != cr["period_end"]
                    or not end < known < _date(as_of)):
                raise ValueError("OPERATING_CASH_SCOPE_OR_DATE")
            _ref(op["source_ref"])
            if type(op["printed_page"]) is not int or op["printed_page"] <= 0:
                raise ValueError("OPERATING_SOURCE_LOCATOR")
            sales, ebit = _money(op["revenue"]), _money(op["operating_profit"])
            if sales <= 0:
                raise ValueError("NONPOSITIVE_REVENUE")
            capex = Decimal(cd["gross_cash_capex"])
            result.append({"year": end.year, "revenue": str(sales), "operating_profit": str(ebit),
                           "gross_cash_capex": str(capex), "operating_margin_pct": str(ebit/sales*100),
                           "gross_capex_to_sales_pct": str(capex/sales*100),
                           "source_refs": [op["source_ref"], cr["source_ref"]]})
        lag = []
        for horizon in (1, 2, 3):
            for i in range(horizon, len(result)):
                earlier, later = result[i-horizon], result[i]
                # Cash purchases from baseline year through year before endpoint.
                spending = sum(Decimal(x["gross_cash_capex"]) for x in result[i-horizon:i])
                delta = Decimal(later["operating_profit"]) - Decimal(earlier["operating_profit"])
                lag.append({"start_year": earlier["year"], "end_year": later["year"],
                            "horizon_years": horizon, "gross_capex": str(spending),
                            "operating_profit_change": str(delta),
                            "change_over_prior_gross_capex_pct": str(delta/spending*100) if spending > 0 else None})
    return {"state": "HISTORICAL_REFERENCE_ONLY", "unit": "MILLION_MAJOR", "currency": currency,
            "years": result, "lag_diagnostics": lag, "roiic": None,
            "causality_verified": False, "cycle_peak_verified": False,
            "valuation_authorized": False, "decision_authorized": False, "order_authorized": False}


def invested_capital_diagnostics(rows, *, issuer, industry, currency, as_of):
    """Conditional ROIC and endpoint ROIIC from supplied reconciled capital/NOPAT.

    The caller supplies a consistently scoped NOPAT and operating invested capital
    bridge. References alone do not certify its economic correctness. ROIIC is
    descriptive delta NOPAT / delta closing capital, not marginal project IRR.
    """
    if industry not in METHODS or "ROIC" not in METHODS[industry]:
        raise ValueError("ROIC_OUTSIDE_INDUSTRY_PROFILE")
    if currency not in {"KRW", "USD"} or not isinstance(rows, (list, tuple)) or not 2 <= len(rows) <= 20:
        raise ValueError("CAPITAL_HISTORY_REQUIRED")
    values, prior = [], None
    with localcontext() as ctx:
        ctx.prec = 50
        for row in rows:
            end, known = _date(row["period_end"]), _date(row["available_date"])
            if (row["issuer"] != issuer or row["currency"] != currency or row["unit"] != "MAJOR"
                    or row["basis"] != "CONSOLIDATED_OPERATING_CAPITAL_AND_NOPAT"
                    or not end < known < _date(as_of)):
                raise ValueError("CAPITAL_SCOPE_OR_DATE")
            _ref(row["source_ref"])
            _ref(row["capital_reconciliation_ref"])
            _ref(row["operating_tax_review_ref"])
            _ref(row["comparability_ref"])
            opening, closing, nopat = (_money(row[k]) for k in ("opening_capital", "closing_capital", "nopat"))
            if min(opening, closing) <= 0:
                raise ValueError("NONPOSITIVE_OPERATING_CAPITAL")
            if prior is not None and (end.year != prior[0].year + 1 or (end.month,end.day) != (prior[0].month,prior[0].day) or opening != prior[1]):
                raise ValueError("CAPITAL_CONTINUITY")
            prior = (end, closing)
            values.append((end, closing, nopat, nopat / ((opening+closing)/2)*100))
        ratios = []
        for h in (1, 3, 5):
            for i in range(h, len(values)):
                start, end = values[i-h], values[i]
                dc, dn = end[1]-start[1], end[2]-start[2]
                ratios.append({"start": start[0].isoformat(), "end": end[0].isoformat(),
                               "delta_capital": str(dc), "delta_nopat": str(dn),
                               "roiic_pct": str(dn/dc*100) if dc > 0 else None,
                               "state": "CONDITIONAL_RATIO" if dc > 0 else "NONPOSITIVE_CAPITAL_CHANGE"})
    return {"state": "CONDITIONAL_ARITHMETIC_ONLY",
            "annual_roic": [{"period_end": x[0].isoformat(), "roic_pct": str(x[3])} for x in values],
            "roiic": ratios, "source_verified": False, "sustainable_growth_pct": None,
            "valuation_authorized": False, "decision_authorized": False, "order_authorized": False}


def operating_capital_scenarios(balance_rows, operating_rows, *, issuer, industry, currency, as_of):
    """Reported financing bridge under explicitly uncalibrated operating assumptions.

    Residual assets/liabilities are treated as operating, not certified. Tax grid
    is a scenario, not reported effective tax or a country statutory rate.
    Lease debt is a subset of borrowings; never added twice. Reuses existing
    invested_capital_diagnostics for conditional ratios, not an accepted DCF feed.
    """
    if industry not in METHODS or "ROIC" not in METHODS[industry]:
        raise ValueError("ROIC_OUTSIDE_INDUSTRY_PROFILE")
    if not isinstance(balance_rows, (list, tuple)) or not 3 <= len(balance_rows) <= 20:
        raise ValueError("BALANCE_HISTORY_REQUIRED")
    if len(operating_rows) != len(balance_rows):
        raise ValueError("BALANCE_OPERATING_COVERAGE")
    cutoff = _date(as_of)
    prior = None
    facts = []
    with localcontext() as ctx:
        ctx.prec = 50
        for bal, op in zip(balance_rows, operating_rows):
            end = _date(bal["period_end"])
            for row in (bal, op):
                if (row["issuer"] != issuer or row["currency"] != currency or currency != "KRW"
                        or row["unit"] != "MILLION_MAJOR" or row["basis"] != "CONSOLIDATED_AS_REPORTED"
                        or _date(row["period_end"]) != end
                        or not end < _date(row["available_date"]) < cutoff):
                    raise ValueError("CAPITAL_BRIDGE_SCOPE_DATE_OR_UNIT")
                _ref(row["source_ref"])
            if (end.month, end.day) != (12, 31) or (prior is not None and end.year != prior + 1):
                raise ValueError("CAPITAL_BRIDGE_PERIOD_CONTINUITY")
            prior = end.year
            _ref(bal["presentation_note"])
            if (not isinstance(bal["printed_pages"], list) or len(bal["printed_pages"]) != 5
                    or any(type(p) is not int or p <= 0 for p in bal["printed_pages"])
                    or type(op["printed_page"]) is not int or op["printed_page"] <= 0):
                raise ValueError("CAPITAL_SOURCE_LOCATOR")

            def amount(key):
                value = _money(bal[key])
                if value < 0:
                    raise ValueError("NEGATIVE_BALANCE_LINE")
                return value

            assets, liabilities, equity = (amount(k) for k in ("assets", "liabilities", "equity"))
            if assets != liabilities + equity or equity != amount("parent_equity") + amount("nci"):
                raise ValueError("BALANCE_IDENTITY")
            debt = sum(amount(k) for k in ("short_borrowings","current_long_liabilities","debentures","long_borrowings"))
            lease = amount("lease_current") + amount("lease_long")
            if amount("lease_current") > amount("current_long_liabilities") or amount("lease_long") > amount("long_borrowings"):
                raise ValueError("LEASE_SUBSET_OF_DEBT")
            other_excluded_assets = sum(amount(k) for k in ("short_financial","short_amortized_cost","short_fvpl",
                "long_fvoci","long_fvpl","associates","deferred_tax_assets","held_for_sale_assets"))
            excluded_liabilities = sum(amount(k) for k in ("current_tax_liabilities","deferred_tax_liabilities","held_for_sale_liabilities"))
            cash = amount("cash")
            if debt + excluded_liabilities > liabilities or cash + other_excluded_assets > assets:
                raise ValueError("EXCLUDED_BALANCE_EXCEEDS_TOTAL")
            operating_liabilities = liabilities - debt - excluded_liabilities
            sales, ebit = _money(op["revenue"]), _money(op["operating_profit"])
            if sales <= 0:
                raise ValueError("NONPOSITIVE_REVENUE")
            pretax, tax = _money(bal["profit_before_tax"]), _money(bal["income_tax_expense"])
            facts.append(dict(end=end, known=max(bal["available_date"],op["available_date"]),
                              refs=[bal["source_ref"],op["source_ref"]], assets=assets, equity=equity,
                              debt=debt, lease=lease, excluded_assets=other_excluded_assets,
                              excluded_liabilities=excluded_liabilities, operating_liabilities=operating_liabilities,
                              cash=cash, sales=sales, ebit=ebit, pretax=pretax, tax=tax))
        scenarios = []
        for cash_pct in (Decimal(0), Decimal(5)):
            capital = []
            for x in facts:
                retained = min(x["cash"], x["sales"]*cash_pct/100)
                excluded = x["cash"]-retained+x["excluded_assets"]
                asset_side = x["assets"]-excluded-x["operating_liabilities"]
                finance_side = x["equity"]+x["debt"]+x["excluded_liabilities"]-excluded
                if asset_side != finance_side or asset_side <= 0:
                    raise ValueError("CAPITAL_BRIDGE_PARITY_OR_NONPOSITIVE")
                capital.append(dict(period_end=x["end"].isoformat(), operating_cash=str(retained),
                                    excluded_assets=str(excluded), invested_capital_proxy=str(asset_side),
                                    asset_side=str(asset_side), financing_side=str(finance_side)))
            for tax_pct in (Decimal(20), Decimal(25), Decimal(30)):
                bridge = []
                for i in range(1,len(facts)):
                    x = facts[i]
                    # Explicit conversion from reported KRW millions to full KRW.
                    bridge.append(dict(issuer=issuer,currency=currency,unit="MAJOR",
                        basis="CONSOLIDATED_OPERATING_CAPITAL_AND_NOPAT",period_end=x["end"].isoformat(),
                        available_date=max(x["known"],facts[i-1]["known"]),source_ref=x["refs"][0],
                        capital_reconciliation_ref="QT04E:conditional_financing_and_asset_bridge",
                        operating_tax_review_ref="QT04E:uncalibrated_tax_grid_not_reviewed",
                        comparability_ref="QT04E:unadjusted_book_basis_not_reviewed",
                        opening_capital=str(Decimal(capital[i-1]["invested_capital_proxy"])*1000000),
                        closing_capital=str(Decimal(capital[i]["invested_capital_proxy"])*1000000),
                        nopat=str(x["ebit"]*(1-tax_pct/100)*1000000)))
                ratios = invested_capital_diagnostics(bridge,issuer=issuer,industry=industry,currency=currency,as_of=as_of)
                scenarios.append(dict(operating_cash_pct_of_sales=str(cash_pct), assumed_operating_tax_pct=str(tax_pct),
                                      capital=capital, ratios=ratios))
        return dict(state="CONDITIONAL_BOOK_CAPITAL_STRESS_ONLY",unit="MILLION_MAJOR",currency=currency,
                    years=[dict(period_end=x["end"].isoformat(),source_refs=x["refs"],debt_including_leases=str(x["debt"]),
                                lease_subset=str(x["lease"]),reported_tax_expense=str(x["tax"]),
                                reported_effective_tax_pct=str(x["tax"]/x["pretax"]*100) if x["pretax"]>0 else None)
                           for x in facts], scenarios=scenarios, actual_operating_capital=None,
                    actual_nopat=None, actual_roiic=None, normalized_growth_pct=None,
                    source_verified=False, valuation_authorized=False,decision_authorized=False,order_authorized=False,
                    blockers=["OPERATING_CASH_AND_FINANCIAL_ASSET_CLASSIFICATION","RESIDUAL_ASSET_LIABILITY_CLASSIFICATION",
                              "OPERATING_TAX_RECONCILIATION","R_AND_D_ACQUISITION_FX_AND_STRUCTURAL_COMPARABILITY",
                              "INDEPENDENT_REVIEW"])


def rd_cohorts(rows, *, issuer, currency, as_of, life, eligible_pct):
    """Straight-line economic reclassification; additions amortize next year.

    Uses expense net of separately capitalized additions, not gross spending.
    Eligibility is a stress assumption; embedded depreciation/amortization,
    failed research and tax treatment need separate review. No zero-filled
    opening cohorts. Units remain millions of major currency.
    """
    if type(life) is not int or not 1 <= life <= 10:
        raise ValueError("RD_USEFUL_LIFE")
    if not isinstance(rows, (list, tuple)) or not life+1 <= len(rows) <= 30:
        raise ValueError("RD_COHORT_HISTORY")
    pct = _money(eligible_pct)
    if not 0 <= pct <= 100 or currency not in {"KRW","USD"}:
        raise ValueError("RD_ELIGIBILITY_OR_CURRENCY")
    with localcontext() as ctx:
        ctx.prec = 50
        additions, dates, prior, output = [], [], None, []
        for row in rows:
            end, known = _date(row["period_end"]), _date(row["available_date"])
            if (row["issuer"] != issuer or row["currency"] != currency or row["unit"] != "MILLION_MAJOR"
                    or row["basis"] != "EXPENSED_R_AND_D_SGA_NET_AS_REPORTED"
                    or (end.month,end.day) != (12,31) or not end < known < _date(as_of)
                    or (prior is not None and end.year != prior+1)):
                raise ValueError("RD_SCOPE_DATE_OR_UNIT")
            _ref(row["source_ref"])
            if type(row["printed_page"]) is not int or row["printed_page"] <= 0:
                raise ValueError("RD_SOURCE_LOCATOR")
            expense = _money(row["expense"])
            if expense < 0:
                raise ValueError("NEGATIVE_RD_EXPENSE")
            additions.append(expense*pct/100)
            dates.append(end.isoformat())
            prior = end.year
        for i in range(life,len(additions)):
            previous = additions[i-life:i]
            opening_num = sum(v*(j+1) for j,v in enumerate(previous))
            closing_num = sum(v*(j+1) for j,v in enumerate(additions[i-life+1:i+1]))
            amort_num = sum(previous)
            if closing_num != opening_num + additions[i]*life - amort_num:
                raise ValueError("RD_COHORT_ROLLFORWARD")
            output.append(dict(period_end=dates[i], addition=str(additions[i]),
                opening_research_asset=str(opening_num/life),
                closing_research_asset=str(closing_num/life),
                amortization=str(amort_num/life),
                ebit_adjustment=str((additions[i]*life-amort_num)/life)))
    return dict(state="CONDITIONAL_RD_RECLASSIFICATION",life=life,eligible_pct=eligible_pct,
                years=output,source_verified=False,valuation_authorized=False)


def economic_profit_scenarios(balance_rows, operating_rows, rd_rows, *, issuer, industry, currency, as_of):
    """Extend the existing book-capital stress grid with research cohorts and EVA.

    Tax convention: preserve assumed tax on unadjusted EBIT; do not claim actual
    deductibility or book deferred-tax adjustments. NOPAT adjustment equals net
    research investment; its subtraction from NOPAT leaves the cash bridge
    invariant by construction. Average capital is used consistently for EVA
    and ROIC. All assumptions are uncalibrated, not forecasts.
    """
    book = operating_capital_scenarios(balance_rows,operating_rows,issuer=issuer,industry=industry,
                                       currency=currency,as_of=as_of)
    ops={row["period_end"]:row for row in operating_rows}
    capital_dates=set(ops)
    if not rd_rows or rd_rows[-1]["period_end"] != operating_rows[-1]["period_end"]:
        raise ValueError("RD_OPERATING_ENDPOINT_MISMATCH")
    output=[]
    with localcontext() as ctx:
        ctx.prec=50
        for life in (3,5):
            for pct in ("50","100"):
                cohorts=rd_cohorts(rd_rows,issuer=issuer,currency=currency,as_of=as_of,life=life,eligible_pct=pct)
                for scenario in book["scenarios"]:
                    capital={row["period_end"]:Decimal(row["invested_capital_proxy"]) for row in scenario["capital"]}
                    annual=[]
                    for row in cohorts["years"]:
                        end=row["period_end"]
                        if end not in capital_dates:
                            continue
                        opening=f"{_date(end).year-1}-12-31"
                        if opening not in capital:
                            continue
                        ebit=_money(ops[end]["operating_profit"])
                        delta=Decimal(row["ebit_adjustment"])
                        base_nopat=ebit*(1-Decimal(scenario["assumed_operating_tax_pct"])/100)
                        adjusted_nopat=base_nopat+delta
                        opening_capital=capital[opening]+Decimal(row["opening_research_asset"])
                        closing_capital=capital[end]+Decimal(row["closing_research_asset"])
                        average=(opening_capital+closing_capital)/2
                        base_average=(capital[opening]+capital[end])/2
                        annual.append(dict(**row,reported_ebit=str(ebit),adjusted_ebit=str(ebit+delta),
                            base_nopat=str(base_nopat),adjusted_nopat=str(adjusted_nopat),
                            average_adjusted_capital=str(average),base_roic_pct=str(base_nopat/base_average*100),
                            adjusted_roic_pct=str(adjusted_nopat/average*100),
                            eva_by_wacc_pct={str(w):str(adjusted_nopat-average*w/100) for w in (8,10,12)},
                            cash_reclassification_effect="0"))
                    if not annual:
                        raise ValueError("NO_MATCHED_RESEARCH_AND_CAPITAL_PERIOD")
                    output.append(dict(life=life,eligible_pct=pct,
                        operating_cash_pct_of_sales=scenario["operating_cash_pct_of_sales"],
                        assumed_operating_tax_pct=scenario["assumed_operating_tax_pct"],years=annual))
    return dict(state="CONDITIONAL_ECONOMIC_PROFIT_STRESS_ONLY",unit="MILLION_MAJOR",currency=currency,
                scenarios=output,actual_research_asset=None,actual_wacc=None,actual_eva=None,
                normalized_roiic=None,sustainable_growth_pct=None,fair_value=None,
                source_verified=False,valuation_authorized=False,decision_authorized=False,order_authorized=False,
                blockers=book["blockers"]+["RD_ELIGIBILITY_AND_USEFUL_LIFE_UNCALIBRATED",
                    "EMBEDDED_AMORTIZATION_AND_DEPRECIATION_UNRECONCILED","RD_TAX_TREATMENT_UNVERIFIED",
                    "WACC_UNCALIBRATED","CYCLE_AND_STRUCTURAL_NORMALIZATION"])


def long_horizon_capital_diagnostics(balance_rows, operating_rows, *, issuer, industry, currency, as_of):
    """Descriptive book-capital windows; no assertion that a window spans a cycle.

    Pooled ROIC is sum NOPAT / sum annual average capital, distinct from
    unweighted mean/median. Endpoint ROIIC and block-smoothed change ratios
    are separate and may diverge substantially; neither forecasts marginal ROIC.
    """
    book=operating_capital_scenarios(balance_rows,operating_rows,issuer=issuer,industry=industry,
                                    currency=currency,as_of=as_of)
    out=[]
    with localcontext() as ctx:
        ctx.prec=50
        for s in book["scenarios"]:
            tax=Decimal(s["assumed_operating_tax_pct"])
            capital=[Decimal(x["invested_capital_proxy"]) for x in s["capital"]]
            dates=[x["period_end"] for x in s["capital"]]
            nopat=[_money(x["operating_profit"])*(1-tax/100) for x in operating_rows]
            annual=[dict(period_end=dates[i],nopat=nopat[i],
                         average_capital=(capital[i-1]+capital[i])/2)
                    for i in range(1,len(capital))]
            windows={}
            for n in (3,5,7,10):
                if len(annual)<n:
                    windows[str(n)]=dict(state="INSUFFICIENT_HISTORY",available_years=len(annual),
                                         required_years=n,pooled_roic_pct=None)
                    continue
                sample=annual[-n:]
                ratios=[x["nopat"]/x["average_capital"]*100 for x in sample]
                windows[str(n)]=dict(state="DESCRIPTIVE_WINDOW_ONLY",
                    start=sample[0]["period_end"],end=sample[-1]["period_end"],
                    pooled_roic_pct=str(sum(x["nopat"] for x in sample)/sum(x["average_capital"] for x in sample)*100),
                    mean_roic_pct=str(mean(ratios)),median_roic_pct=str(median(ratios)),
                    cycle_coverage_verified=False)
            endpoint={}
            for n in (1,3,5,7,10):
                if len(annual)<n+1:
                    endpoint[str(n)]=dict(state="INSUFFICIENT_HISTORY",roiic_pct=None)
                    continue
                earlier, later=len(capital)-1-n,len(capital)-1
                dc=capital[later]-capital[earlier]
                endpoint[str(n)]=dict(start=dates[earlier],end=dates[later],
                    delta_capital=str(dc),delta_nopat=str(nopat[later]-nopat[earlier]),
                    state="CONDITIONAL_ENDPOINT_RATIO" if dc>0 else "NONPOSITIVE_CAPITAL_CHANGE",
                    roiic_pct=str((nopat[later]-nopat[earlier])/dc*100) if dc>0 else None)
            smooth=dict(state="INSUFFICIENT_NONOVERLAPPING_HISTORY",ratio_pct=None)
            if len(annual)>=6:
                first,last=annual[-6:-3],annual[-3:]
                dc=mean(x["average_capital"] for x in last)-mean(x["average_capital"] for x in first)
                dn=mean(x["nopat"] for x in last)-mean(x["nopat"] for x in first)
                smooth=dict(state="DESCRIPTIVE_BLOCK_CHANGE_ONLY" if dc>0 else "NONPOSITIVE_CAPITAL_CHANGE",
                    first=[first[0]["period_end"],first[-1]["period_end"]],
                    last=[last[0]["period_end"],last[-1]["period_end"]],
                    delta_mean_capital=str(dc),delta_mean_nopat=str(dn),
                    ratio_pct=str(dn/dc*100) if dc>0 else None)
            out.append(dict(operating_cash_pct_of_sales=s["operating_cash_pct_of_sales"],
                            assumed_operating_tax_pct=s["assumed_operating_tax_pct"],
                            annual_roic=s["ratios"]["annual_roic"],windows=windows,
                            endpoint_roiic=endpoint,nonoverlapping_three_year_blocks=smooth))
    return dict(state="DESCRIPTIVE_LONG_HORIZON_REFERENCE_ONLY",scenarios=out,
                full_cycle_verified=False, normalized_roic=None, normalized_roiic=None,
                sustainable_growth_pct=None, fair_value=None, valuation_authorized=False,
                decision_authorized=False, order_authorized=False,
                blockers=book["blockers"]+["FULL_CYCLE_AND_SEGMENT_COMPARABILITY_NOT_ESTABLISHED",
                    "CAPITAL_CHANGE_NOT_RECONCILED_TO_NET_REINVESTMENT"])
