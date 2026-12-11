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
