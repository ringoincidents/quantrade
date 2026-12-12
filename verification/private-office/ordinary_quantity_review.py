"""Read-only comparison across observed accounts, by native currency and security."""
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal, localcontext
import re

from manual_accounting import CCY, ZERO, fmt
from ordinary_order_read import OPEN, CLOSED, KST
from portfolio_projection import Blocked, number, require


def clock(value):
    stamp = datetime.fromisoformat(value)
    require(stamp.utcoffset() is not None, "TIMEZONE_REQUIRED")
    return stamp


def interval_fill(order, opening_start, opening_end, closing_start, closing_end, observed):
    """A single filled_at cannot split a cumulative fill across either snapshot."""
    placed = clock(order["ordered_at"])
    filled_at = clock(order["filled_at"]) if order["filled_at"] is not None else None
    require(placed <= observed and (filled_at is None or placed <= filled_at <= observed),
            "ORDER_TIME_INVALID")
    if placed > closing_end or (filled_at is not None and filled_at < opening_start):
        return ZERO, None
    if order["filled_quantity"] is None:
        return ZERO, "FILLED_QUANTITY_MISSING"
    filled = number(Decimal(order["filled_quantity"]), nonnegative=True)
    quantity = order["quantity"]
    if quantity is not None:
        quantity = number(Decimal(quantity), nonnegative=True)
        if (filled > quantity or (order["status"] == "FILLED" and quantity != filled) or
                (order["status"] == "PARTIAL_FILLED" and filled == quantity)):
            return ZERO, "INCONSISTENT_FILL"
    if filled == 0:
        if order["status"] in ("FILLED", "PARTIAL_FILLED") or filled_at is not None:
            return ZERO, "INCONSISTENT_FILL"
        return ZERO, None
    if order["status"] in ("PENDING", "REJECTED", "REPLACED", "REPLACE_REJECTED"):
        return ZERO, "FILL_OR_REPLACEMENT_AMBIGUOUS"
    if filled_at is None:
        return ZERO, "FILL_TIME_MISSING"
    if placed <= opening_end or filled_at >= closing_start:
        return ZERO, "CUMULATIVE_FILL_AT_BOUNDARY"
    return filled if order["side"] == "BUY" else -filled, None


def unique_orders(packet, expected_indices):
    accounts = packet["accounts"]
    indices = [a["snapshot_account_index"] for a in accounts]
    require(sorted(indices) == expected_indices, "ORDER_ACCOUNT_SCOPE")
    require(packet["ordinary_open_scope_complete"] is True and packet["closed_window_complete"] is True,
            "ORDER_QUERY_INCOMPLETE")
    unique = {}
    duplicates = 0
    for account in accounts:
        for group, statuses in (("OPEN", OPEN), ("CLOSED", CLOSED)):
            page = account[group]
            require(page["state"] == "COMPLETE_QUERY", "ORDER_QUERY_INCOMPLETE")
            for row in page["orders"]:
                ident = row["order_sha256"]
                require(isinstance(ident, str) and re.fullmatch("[0-9a-f]{64}", ident), "ORDER_ID")
                require(row["status"] in statuses and row["currency"] in CCY and
                        row["side"] in ("BUY", "SELL"), "ORDER_SCOPE")
                key = (account["snapshot_account_index"], ident)
                if key in unique:
                    require(unique[key] == row, "CONFLICTING_ORDER_OBSERVATIONS")
                    duplicates += 1
                else:
                    unique[key] = row
    return unique.values(), duplicates


def quantity_review(previous, current, movement, packet, as_of):
    result = {"state": "BLOCKED", "reason": None, "positions": [], "currencies": {},
              "account_scope_reconciled": False, "cash_reconciled": False, "nav_reconciled": False,
              "realized_pnl": None, "total_return": None, "decision_authorized": False,
              "order_authorized": False, "scope": "OBSERVED_ACCOUNT_AGGREGATE_ORDINARY_ORDERS",
              "limitations": ["CLOSED_QUERY_BY_ORDER_DATE", "CONDITIONAL_ORDERS_UNVERIFIED",
                              "ACCOUNT_TRANSFERS_AND_CORPORATE_ACTIONS_UNVERIFIED",
                              "CASH_FLOWS_FEES_AND_TAX_UNRECONCILED"]}
    if previous is None or packet is None:
        result["reason"] = "OPENING_SNAPSHOT_MISSING" if previous is None else "ORDER_ARCHIVE_MISSING"
        return result
    try:
        a, b = (clock(previous[k]) for k in ("started_at", "finished_at"))
        c, d = (clock(current[k]) for k in ("started_at", "finished_at"))
        observed = clock(packet["observed_at"])
        require(as_of.utcoffset() is not None and a <= b < c <= d <= observed <= as_of,
                "OBSERVATION_WINDOW_INVALID")
        require(previous["source"] == current["source"] == "TOSS_REST" and
                packet["schema"] == "QT-ORDINARY-ORDER-OBSERVATION-v1", "SOURCE_MISMATCH")
        require(clock(movement["previous_as_of"]) == b and clock(movement["current_as_of"]) == d,
                "INVENTORY_WINDOW_MISMATCH")
        require(packet["closed_window_basis"] == "orderedAt KST" and
                date.fromisoformat(packet["closed_from"]) <= b.astimezone(KST).date() and
                d.astimezone(KST).date() <= date.fromisoformat(packet["closed_to"]) <= observed.astimezone(KST).date(),
                "ORDER_WINDOW_INCOMPLETE")
        indices = list(range(1, len(current["accounts"])+1))
        require(indices and all(sorted(a["snapshot_account_index"] for a in snap["accounts"]) == indices
                                for snap in (previous, current)), "HOLDINGS_ACCOUNT_SCOPE")
        orders, duplicates = unique_orders(packet, indices)
        statuses = Counter()
        issues = defaultdict(set)
        buys = defaultdict(lambda: ZERO)
        sells = defaultdict(lambda: ZERO)
        with localcontext() as context:
            context.prec = 80
            deltas = {(p["currency"], p["symbol"]): Decimal(p["quantity_change"])
                      for p in movement["positions"]}
            for row in orders:
                key = row["currency"], row["symbol"]
                statuses[row["status"]] += 1
                qty, reason = interval_fill(row, a, b, c, d, observed)
                if reason:
                    issues[key].add(reason)
                if qty > 0:
                    buys[key] += qty
                elif qty < 0:
                    sells[key] -= qty
            positions = []
            for key in sorted(deltas.keys() | buys.keys() | sells.keys() | issues.keys()):
                net = buys[key] - sells[key]
                residual = deltas.get(key, ZERO) - net
                state = "OBSERVED_QUANTITY_MATCH"
                if issues[key]:
                    state = "BLOCKED_FILL_EVIDENCE"
                elif residual:
                    state = "BLOCKED_UNEXPLAINED_QUANTITY"
                positions.append({"currency": key[0], "symbol": key[1], "state": state,
                                  "quantity_change": fmt(deltas.get(key, ZERO)), "timed_net_fill": fmt(net),
                                  "buy_fill_quantity": fmt(buys[key]), "sell_fill_quantity": fmt(sells[key]),
                                  "unexplained_quantity": fmt(residual), "blockers": sorted(issues[key])})
    except Blocked as exc:
        result["reason"] = str(exc)
        return result
    except (KeyError, ValueError, ArithmeticError, TypeError):
        result["reason"] = "INVALID_OR_MISSING_INPUT"
        return result
    currencies = {ccy: dict(Counter(p["state"] for p in positions if p["currency"] == ccy)) for ccy in CCY}
    result.update(positions=positions, currencies=currencies, order_status_counts_at_observation=dict(statuses),
                  duplicate_rows_excluded=duplicates, orders_observed_at=packet["observed_at"])
    if not positions:
        result["reason"] = "NO_POSITIONS_OR_INTERVAL_FILLS"
    elif any(p["state"] != "OBSERVED_QUANTITY_MATCH" for p in positions):
        result["reason"] = "UNRESOLVED_POSITION_COMPARISON"
    else:
        result["state"] = "QUANTITY_REFERENCE_ONLY"
    return result
