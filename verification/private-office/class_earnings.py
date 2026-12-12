"""Reconcile filed, class-specific IAS 33 schedules. No implied class rights."""
from decimal import Decimal, ROUND_HALF_UP, localcontext

from normalized_earnings import _date, _money, _ref, _shares


def count(value):
    if type(value) is not int or not 0 <= value < 10**15:
        raise ValueError("INVALID_SHARE_COUNT")
    return value


def period_shares(opening_issued, opening_treasury, events):
    """Period share-count movements. Retiring treasury changes both counts equally."""
    issued, treasury = count(opening_issued), count(opening_treasury)
    if treasury > issued:
        raise ValueError("TREASURY_EXCEEDS_ISSUED")
    seen = set()
    directions = {"ISSUE": (1, 0), "CANCEL_OUTSTANDING": (-1, 0),
                  "BUYBACK": (0, 1), "RELEASE_TREASURY": (0, -1),
                  "RETIRE_TREASURY": (-1, -1)}
    for event in events:
        key = _ref(event["event_ref"])
        if key in seen or event["kind"] not in directions:
            raise ValueError("DUPLICATE_OR_UNKNOWN_MOVEMENT")
        seen.add(key)
        di, dt = directions[event["kind"]]
        shares = int(_shares(event["shares"]))
        issued, treasury = issued + di * shares, treasury + dt * shares
        if not 0 <= treasury <= issued:
            raise ValueError("INCONSISTENT_SHARE_MOVEMENT")
    return {"issued": issued, "treasury": treasury, "outstanding": issued - treasury}


def weighted_shares(start, end_exclusive, intervals):
    """Day-weighted outstanding shares with evidenced retrospective split factors."""
    cursor, end = _date(start), _date(end_exclusive)
    total_days = (end - cursor).days
    weighted = Decimal(0)
    if total_days <= 0:
        raise ValueError("INVALID_PERIOD")
    for row in intervals:
        _ref(row["source_ref"])
        until = _date(row["end_exclusive"])
        if _date(row["start"]) != cursor or not cursor < until <= end:
            raise ValueError("INCOMPLETE_OR_OVERLAPPING_INTERVAL")
        factor = _shares(row["restatement_numerator"]) / _shares(row["restatement_denominator"])
        weighted += count(row["outstanding_ex_treasury"]) * factor * (until - cursor).days
        cursor = until
    if cursor != end:
        raise ValueError("INCOMPLETE_INTERVALS")
    return weighted / total_days


def reconcile_eps(row, *, issuer, currency, as_of):
    """Source amounts and EPS are separate units; adjustments are signed."""
    if (row["issuer"] != issuer or row["currency"] != currency or
            row["scope"] != "CONSOLIDATED_PARENT" or
            row["amount_unit"] not in {"MAJOR", "MILLION_MAJOR"} or
            row["eps_unit"] != "MAJOR_PER_SHARE" or row["share_unit"] != "SHARES"):
        raise ValueError("ISSUER_CURRENCY_SCOPE_OR_UNIT")
    if not _date(row["period_end"]) < _date(row["available_date"]) < _date(as_of):
        raise ValueError("FILING_NOT_AVAILABLE")
    _ref(row["filing_ref"])
    _ref(row["dilution_review_ref"])
    digits = row["eps_decimal_places"]
    if type(digits) is not int or not 0 <= digits <= 6:
        raise ValueError("EPS_PRECISION")
    unit = Decimal(1 if row["amount_unit"] == "MAJOR" else 1_000_000)
    precision = Decimal(1).scaleb(-digits)
    classes = {}
    sums = {"basic": Decimal(0), "diluted": Decimal(0)}
    with localcontext() as ctx:
        ctx.prec = 50
        for item in row["classes"]:
            name = _ref(item["class_id"])
            if name in classes:
                raise ValueError("DUPLICATE_CLASS")
            basic = _shares(item["weighted_average_basic_shares"])
            diluted = _shares(item["weighted_average_diluted_shares"])
            if diluted != basic + count(item["incremental_dilutive_shares"]):
                raise ValueError("DILUTION_BRIDGE")
            values = {}
            for basis, shares in (("basic", basic), ("diluted", diluted)):
                profit = _money(item[basis + "_allocated_profit"])
                sums[basis] += profit
                calculated = (profit * unit / shares).quantize(precision, rounding=ROUND_HALF_UP)
                if calculated != _money(item[basis + "_reported_eps"]):
                    raise ValueError("FILED_EPS_MISMATCH")
                values[basis + "_eps"] = str(calculated)
            classes[name] = values
        profit = _money(row["parent_profit"])
        if (not classes or sums["basic"] != profit or
                sums["diluted"] != profit + _money(row["dilutive_parent_income_adjustment"])):
            raise ValueError("CLASS_PROFIT_RECONCILIATION")
    return {"state": "RECONCILED_AT_REPORTED_PRECISION", "classes": classes,
            "filing_ref": row["filing_ref"], "period_end": row["period_end"]}


def continuing_eps_dilution(income, weighted_shares_basic, instruments):
    """IAS 33 incremental test for a single common class, using continuing operations.

    Incremental earnings are after-tax parent amounts. Incremental weighted shares
    must already reflect contingent vesting or treasury-stock proceeds where applicable.
    """
    earnings, denominator = _money(income), _shares(weighted_shares_basic)
    ranked = []
    seen = set()
    for item in instruments:
        ref = _ref(item["instrument_ref"])
        if ref in seen or item["basis"] != "AFTER_TAX_CONTINUING_OPERATIONS":
            raise ValueError("DUPLICATE_OR_INCOMPATIBLE_INSTRUMENT")
        seen.add(ref)
        change = _money(item["income_change"])
        shares = _shares(item["incremental_weighted_shares"])
        ranked.append((change / shares, ref, change, shares))
    included, excluded = [], []
    for _, ref, change, shares in sorted(ranked):
        if change * denominator < earnings * shares:
            included.append(ref)
            earnings += change
            denominator += shares
        else:
            excluded.append(ref)
    return {"included": included, "excluded": excluded, "diluted_income": str(earnings),
            "diluted_weighted_shares": int(denominator)}
