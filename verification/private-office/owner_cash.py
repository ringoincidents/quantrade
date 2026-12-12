"""Annual parent cash sensitivity before distributions, one declared currency."""
from decimal import Decimal, localcontext

from normalized_earnings import _date, _money, _ref


def cash_range(bridge, *, issuer, currency, as_of):
    """All line items are incremental to the stated CFO perimeter, in full units."""
    try:
        if (bridge["issuer"] != issuer or bridge["currency"] != currency or
                currency not in {"KRW", "USD"} or bridge["unit"] != "MAJOR" or
                bridge["basis"] != "CONSOLIDATED_CFO_AFTER_CASH_INTEREST_AND_TAX" or
                not _date(bridge["period_end"]) < _date(bridge["available_date"]) < _date(as_of)):
            raise ValueError("CASH_SCOPE_UNIT_OR_DATE")
        _ref(bridge["nonoverlap_review_ref"])
        if bridge["sbc_policy"] != "CASH_EQUIVALENT_COST_NO_SECOND_SHARE_CHARGE":
            raise ValueError("STOCK_COMPENSATION_BASIS")

        def amount(key, *, nonnegative=False):
            item = bridge["lines"][key]
            _ref(item["source_ref"])
            value = _money(item["value"])
            if nonnegative and value < 0:
                raise ValueError("NEGATIVE_" + key.upper())
            return value

        with localcontext() as ctx:
            ctx.prec = 50
            cash = (amount("cfo") + amount("actual_working_capital_use") - amount("normal_working_capital_use")
                    - amount("nonparent_cash") - amount("nonrecurring_cash_effect_ex_wc")
                    - amount("lease_and_finance_cost_outside_cfo", nonnegative=True)
                    - amount("sbc_cash_equivalent_outside_cfo", nonnegative=True))
            low, high = cash, cash
            for asset in ("tangible", "intangible"):
                floor = amount("maintenance_" + asset + "_low", nonnegative=True)
                ceiling = amount("maintenance_" + asset + "_high", nonnegative=True)
                if floor > ceiling:
                    raise ValueError("INVERTED_MAINTENANCE_RANGE")
                low -= ceiling
                high -= floor
            result = {"state": "OWNER_CASH_RANGE_ONLY", "before_growth": [str(low), str(high)],
                      "fcfe_after_growth": None, "supported_growth_pct": None, "reason": None}
            try:
                # Expansion capex and incremental growth WC are outside maintenance
                # and steady-state WC. Borrowing here is tied exclusively to growth.
                growth = amount("growth_reinvestment", nonnegative=True)
                debt = amount("growth_net_borrowing")
                profit = amount("normalized_parent_income")
                roe = amount("incremental_equity_return_pct", nonnegative=True)
                if debt > growth or profit <= 0:
                    raise ValueError("GROWTH_FINANCING_OR_EARNINGS_BASIS")
                equity_funding = growth - debt
                # Debt repayment is a cash use but does not finance new capital.
                retained_for_growth = growth - max(debt, Decimal(0))
                result.update(state="CONDITIONAL_FCFE_RANGE",
                              fcfe_after_growth=[str(low-equity_funding), str(high-equity_funding)],
                              supported_growth_pct=str(retained_for_growth / profit * roe))
            except (KeyError, TypeError, ValueError) as e:
                result["reason"] = str(e)
            return result
    except (KeyError, TypeError, ValueError) as e:
        return {"state": "BLOCKED", "reason": str(e), "before_growth": None,
                "fcfe_after_growth": None, "supported_growth_pct": None}


def capex_diagnostics(rows, *, issuer, currency, as_of):
    """Historical consolidated diagnostics, never accepted owner-cash inputs.

    Depreciation excluding right-of-use assets and amortization are accounting
    proxies, not measured maintenance requirements. 80/100/120% is an
    uncalibrated stress grid, not confidence bounds. Residual is signed:
    cash purchases below the proxy are not forced to zero or called growth.
    """
    from statistics import median
    if not isinstance(rows, (list, tuple)) or not 3 <= len(rows) <= 20:
        raise ValueError("CAPEX_HISTORY_REQUIRED")
    cutoff = _date(as_of)
    out, previous = [], None
    with localcontext() as ctx:
        ctx.prec = 50
        for row in rows:
            end, known = _date(row["period_end"]), _date(row["available_date"])
            if (row["issuer"] != issuer or row["currency"] != currency
                    or currency != "KRW" or row["unit"] != "MILLION_MAJOR"
                    or row["basis"] != "CONSOLIDATED_AS_REPORTED"
                    or (end.month, end.day) != (12, 31) or not end < known < cutoff
                    or (previous is not None and end.year != previous + 1)):
                raise ValueError("CAPEX_HISTORY_SCOPE_DATE_OR_UNIT")
            previous = end.year
            _ref(row["source_ref"])
            pages = row["printed_pages"]
            if not isinstance(pages, list) or len(pages) != 3 or any(type(p) is not int or p <= 0 for p in pages):
                raise ValueError("CAPEX_SOURCE_LOCATOR")
            cfo, ppe, intangible, dep, rou, amort = (
                _money(row[k]) for k in ("cfo", "ppe_cash_purchase", "intangible_cash_purchase",
                                        "ppe_depreciation_including_rou", "rou_depreciation",
                                        "intangible_amortization"))
            if min(ppe, intangible, dep, rou, amort) < 0 or rou > dep:
                raise ValueError("CAPEX_SIGN_OR_ROU_PARITY")
            tangible_proxy = dep - rou
            total = ppe + intangible
            stress = []
            for multiplier in (Decimal("0.8"), Decimal("1"), Decimal("1.2")):
                tangible = tangible_proxy * multiplier
                intellectual = amort * multiplier
                maintenance = tangible + intellectual
                stress.append({"multiplier": str(multiplier),
                               "maintenance_proxy": str(maintenance),
                               "ppe_residual_not_verified_growth": str(ppe - tangible),
                               "intangible_residual_not_verified_growth": str(intangible - intellectual),
                               "total_residual_not_verified_growth": str(total - maintenance),
                               "cash_after_proxy_before_other_adjustments": str(cfo - maintenance)})
            out.append({"year": end.year, "source_ref": row["source_ref"], "printed_pages": pages,
                        "cfo": str(cfo), "gross_cash_capex": str(total),
                        "cash_after_gross_capex": str(cfo - total),
                        "owned_ppe_depreciation_proxy": str(tangible_proxy),
                        "amortization_proxy": str(amort), "stress": stress})
        return {"schema": "QT-CAPEX-DIAGNOSTICS-v1", "state": "REFERENCE_STRESS_ONLY",
                "unit": "MILLION_MAJOR", "currency": currency, "as_of": as_of,
                "years": out, "median_cash_after_gross_capex": str(median(Decimal(x["cash_after_gross_capex"]) for x in out)),
                "median_cash_after_proxy_by_multiplier": {
                    str(m): str(median(Decimal(x["stress"][i]["cash_after_proxy_before_other_adjustments"]) for x in out))
                    for i, m in enumerate((Decimal("0.8"), Decimal("1"), Decimal("1.2")))},
                "maintenance_verified": False, "growth_capex_verified": False,
                "owner_cash_flow": None, "fcfe": None, "fair_value": None,
                "valuation_authorized": False, "decision_authorized": False, "order_authorized": False,
                "blockers": ["UNCALIBRATED_REPLACEMENT_COST_AND_TECHNOLOGY_OBSOLESCENCE",
                             "NO_PROJECT_LEVEL_MAINTENANCE_GROWTH_SPLIT",
                             "NO_NORMALIZED_WORKING_CAPITAL_NCI_LEASE_SBC_BRIDGE",
                             "INDEPENDENT_SOURCE_AND_ASSUMPTION_REVIEW"]}
