"""Conditional equity DCF using a reviewed, constant pro-rata class contract."""
from decimal import Decimal

from normalized_earnings import _date, _money, _ref, _shares
from owner_cash import cash_range
from quantrade.capabilities.cash_flow_valuation import CashFlowDCFInput, CashFlowDCFScenario, evaluate_cash_flow_dcf

SCENARIOS = ("conservative", "base", "optimistic")


def holding_period_return(terms, forecast, *, as_of):
    """Gross scenario return in quote currency, distributions held as cash."""
    if (forecast["basis"] != "SPLIT_ADJUSTED_PER_SHARE_GROSS_DISTRIBUTIONS_NO_REINVESTMENT" or
            forecast["kind"] != "FORECAST" or forecast["currency"] != terms["currency"] or
            forecast["issuer"] != terms["issuer"] or not
            _date(forecast["available_date"]) < _date(as_of) < _date(forecast["end_date"])):
        raise ValueError("HOLDING_PERIOD_CONTEXT")
    by_class = {}
    for share in terms["classes"]:
        name = share["class_id"]
        if share["quote_date"] != forecast["start_date"] or _date(forecast["available_date"]) > _date(share["quote_date"]):
            raise ValueError("FORECAST_ORIGIN")
        price = _money(share["quote"])
        if name in by_class or price <= 0:
            raise ValueError("DUPLICATE_CLASS_OR_PRICE")
        total, probability = Decimal(0), Decimal(0)
        rows = forecast["classes"][name]
        if set(rows) != set(SCENARIOS):
            raise ValueError("RETURN_SCENARIOS")
        for key in SCENARIOS:
            row = rows[key]
            _ref(row["assumption_ref"])
            p, exit_price, dividends = (_money(row[k]) for k in
                                       ("probability", "exit_price", "cash_distributions"))
            if not 0 <= p <= 1 or min(exit_price, dividends) < 0:
                raise ValueError("INVALID_RETURN_INPUT")
            probability += p
            total += p * ((exit_price + dividends) / price - 1) * 100
        if probability != 1:
            raise ValueError("RETURN_PROBABILITIES")
        by_class[name] = str(total)
    if set(by_class) != set(forecast["classes"]):
        raise ValueError("RETURN_CLASS_COVERAGE")
    return {"start_date": forecast["start_date"], "end_date": forecast["end_date"],
            "gross_unannualized_pct_by_class": by_class}


def equity_scenarios(case, *, as_of):
    result = {"state": "BLOCKED", "reasons": [], "enterprise_value": None,
              "equity_value_range": None, "classes": None, "scenarios": None,
              "holding_period_expected_total_return_pct": None, "independent_review": False,
              "valuation_authorized": False, "decision_authorized": False, "order_authorized": False}
    try:
        scope = case["scope"]
        if scope != "SYNTHETIC_ONLY":
            raise ValueError("INDEPENDENT_SOURCE_AND_ASSUMPTION_VALIDATION_REQUIRED")
        issuer, currency = _ref(case["issuer"]), case["currency"]
        cash = cash_range(case["cash_bridge"], issuer=issuer, currency=currency, as_of=as_of)
        if cash["state"] != "CONDITIONAL_FCFE_RANGE":
            raise ValueError(cash["reason"] or cash["state"])
        terms = case["class_terms"]
        if terms["model"] != "CONSTANT_ENTITLEMENT_TO_ALL_FUTURE_EQUITY_CASH_AND_RESIDUAL":
            raise ValueError("UNSUPPORTED_DISTRIBUTION_OR_LIQUIDATION_WATERFALL")
        if (terms["issuer"] != issuer or terms["currency"] != currency or not
                _date(case["cash_bridge"]["period_end"]) <= _date(terms["reference_date"]) <=
                _date(terms["available_date"]) < _date(as_of)):
            raise ValueError("CLASS_TERMS_CONTEXT")
        _ref(terms["rights_and_actions_ref"])
        if terms["share_basis"] != "CURRENT_OUTSTANDING_EX_TREASURY_AFTER_ACTION_REVIEW":
            raise ValueError("CLASS_SHARE_BASIS")
        rows = case["scenarios"]
        if set(rows) != set(SCENARIOS) or not terms["classes"]:
            raise ValueError("INCOMPLETE_SCENARIO_OR_CLASS_SET")
        lo, hi = map(Decimal, cash["fcfe_after_growth"])
        capacity = Decimal(cash["supported_growth_pct"])
        classes, weights = {}, Decimal(0)
        quote_dates = {_date(share["quote_date"]) for share in terms["classes"]}
        if len(quote_dates) != 1:
            raise ValueError("MIXED_CLASS_QUOTE_SESSIONS")
        quote_date = next(iter(quote_dates))
        if not _date(terms["available_date"]) <= quote_date < _date(as_of):
            raise ValueError("CLASS_TERMS_AFTER_QUOTE")
        for share in terms["classes"]:
            name = _ref(share["class_id"])
            pct, count = _money(share["economic_fraction"]), _shares(share["outstanding"])
            price = _money(share["quote"])
            if (price <= 0 or not 0 < pct <= 1 or name in classes or
                    not _date(terms["reference_date"]) <= _date(share["quote_date"]) < _date(as_of)):
                raise ValueError("CLASS_PRICE_WEIGHT_OR_DATE")
            _ref(share["quote_ref"])
            weights += pct
            classes[name] = {}
            for label in SCENARIOS:
                row = rows[label]
                _ref(row["assumption_ref"])
                if not _date(case["cash_bridge"]["available_date"]) <= _date(row["available_date"]) <= quote_date:
                    raise ValueError("SCENARIO_AVAILABILITY")
                anchor = _money(row["parent_fcfe_anchor"])
                g, t, k = (_money(row[key]) for key in ("explicit_growth_pct", "terminal_growth_pct", "cost_of_equity_pct"))
                if (not 0 < lo <= anchor <= hi or not -100 < g <= capacity or
                        not -100 < t <= capacity or not 0 < k <= 100 or k <= t):
                    raise ValueError("CASH_ANCHOR_GROWTH_OR_DISCOUNT_UNSUPPORTED")
                years = row["years"]
                if type(years) is not int or not 1 <= years <= 30:
                    raise ValueError("PROJECTION_HORIZON")
                scenario = CashFlowDCFScenario(label, label, 1, 1, float(g), float(t), float(k),
                                               years, (row["assumption_ref"],))
                request = CashFlowDCFInput(issuer, name, as_of, float(price), currency,
                                           float(anchor * pct / count), 0, (scenario,))
                artifact = evaluate_cash_flow_dcf(request)
                value = Decimal(str(artifact.scenarios[0]["fair_value"]))
                if not value.is_finite() or value <= 0:
                    raise ValueError("DCF_OUTPUT_PRECISION")
                classes[name][label] = dict(intrinsic_per_share=str(value),
                                            intrinsic_upside_pct=str((value / price - 1) * 100),
                                            margin_of_safety_pct=str((1 - price / value) * 100))
        if weights != 1:
            raise ValueError("UNALLOCATED_EQUITY")
        totals = {key: sum(Decimal(classes[s["class_id"]][key]["intrinsic_per_share"]) * s["outstanding"]
                           for s in terms["classes"]) for key in SCENARIOS}
        if not totals["conservative"] <= totals["base"] <= totals["optimistic"]:
            raise ValueError("SCENARIO_ORDER")
        period_return = None
        if case.get("holding_period_forecast") is not None:
            period_return = holding_period_return(terms, case["holding_period_forecast"], as_of=as_of)
        result.update(state="SYNTHETIC_CONDITIONAL_SCENARIOS", classes=classes,
                      holding_period_expected_total_return_pct=period_return,
                      equity_value_range=[str(min(totals.values())), str(max(totals.values()))],
                      scenarios={k: str(v) for k,v in totals.items()})
    except (KeyError, TypeError, ValueError, ArithmeticError) as e:
        result["reasons"].append(str(e))
    return result
