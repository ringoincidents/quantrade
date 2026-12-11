"""QT-VALUATION-INPUT-04: deterministic, offline research arithmetic only."""
from datetime import date
from decimal import Decimal, localcontext
from statistics import median
import re


def _money(value):
    # Exact KRW decimal strings, no binary float, implicit unit, or NaN.
    if not isinstance(value, str) or not re.fullmatch(r'-?(0|[1-9][0-9]{0,29})(\.[0-9]{1,6})?', value):
        raise ValueError('EXACT_KRW_REQUIRED')
    return Decimal(value)


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', value):
        raise ValueError('ISO_DATE_REQUIRED')
    return date.fromisoformat(value)


def _ref(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValueError('EVIDENCE_REFERENCE_REQUIRED')
    return value


def _shares(value):
    if type(value) is not int or not 0 < value < 10**15:
        raise ValueError('POSITIVE_SHARE_COUNT_REQUIRED')
    return Decimal(value)


def _allocate(total, common, preferred, priority):
    # Restricted illustrative participating rights: fixed extra priority per
    # preferred share, then equal residual. No loss/shortfall waterfall guess.
    extra = preferred * priority
    if priority < 0 or (extra > 0 and total < extra):
        raise ValueError('UNSUPPORTED_PRIORITY_WATERFALL')
    common_per_share = (total - extra) / (common + preferred)
    return {'common': str(common_per_share),
            'preferred': str(common_per_share + priority)}


def adjusted_profit(profit, adjustments, review_ref):
    if not isinstance(adjustments, (list, tuple)) or len(adjustments) > 100:
        raise ValueError('ADJUSTMENTS_REQUIRED')
    _ref(review_ref)  # even an explicit empty review
    ids = set()
    for item in adjustments:
        key = _ref(item['item_id'])
        if key in ids:
            raise ValueError('DUPLICATE_ADJUSTMENT')
        ids.add(key)
        _ref(item['source_ref'])
        if item['basis'] != 'AFTER_TAX_PARENT_ATTRIBUTED':
            raise ValueError('ADJUSTMENT_BASIS')
        profit -= _money(item['signed_effect_krw'])
    return profit


def normalize(*, asset_id, as_of, annual_rows, share_reference, rights):
    """Five consecutive calendar-year parent-attributed observations.

    References are supplied by the caller, NOT independently verified here.
    Normalized earnings are historical median, not cycle forecast or IAS 33 EPS.
    Owner cash flow requires a separate, explicit parent cash attribution bridge.
    All output is reference-only; no fair value, safety margin or order authority.
    """
    if asset_id != 'KRX:005930':
        raise ValueError('PILOT_SCOPE')
    cutoff = _date(as_of)
    if not isinstance(annual_rows, (list, tuple)) or len(annual_rows) != 5:
        raise ValueError('FIVE_ANNUAL_OBSERVATIONS_REQUIRED')
    with localcontext() as ctx:
        ctx.prec = 50
        earnings, cash, years, receipts = [], [], [], set()
        history = []
        for row in annual_rows:
            end = _date(row['period_end'])
            available = _date(row['available_date'])
            receipt = _ref(row['filing_ref'])
            if (row['asset_id'] != asset_id or row['currency'] != 'KRW'
                    or row['basis'] != 'PARENT_CONSOLIDATED_ANNUAL'
                    or (end.month, end.day) != (12, 31)
                    or not end < available < cutoff or receipt in receipts):
                raise ValueError('ANNUAL_PROVENANCE_OR_POINT_IN_TIME')
            receipts.add(receipt)
            years.append(end.year)
            profit = _money(row['parent_profit_krw'])
            profit = adjusted_profit(profit, row['after_tax_parent_nonrecurring_items'],
                                     row['adjustment_review_ref'])
            earnings.append(profit)
            bridge = row.get('owner_cash_bridge')
            owner = None
            if bridge is not None:
                _ref(bridge['source_ref'])
                if bridge['basis'] != 'PARENT_OWNER_CASH_BEFORE_DISTRIBUTIONS':
                    raise ValueError('CASH_BRIDGE_BASIS')
                cfo = _money(bridge['consolidated_cfo_krw'])
                tangible = _money(bridge['maintenance_tangible_capex_krw'])
                intangible = _money(bridge['maintenance_intangible_capex_krw'])
                if min(tangible, intangible) < 0:
                    raise ValueError('NEGATIVE_MAINTENANCE_CAPEX')
                # Signed deduction reconciles consolidated cash to parent owners;
                # signed nonrecurring effect removes cash effects, not P&L items.
                owner = (cfo - tangible - intangible
                         - _money(bridge['nonparent_net_cash_krw'])
                         - _money(bridge['nonrecurring_cash_effect_krw']))
                cash.append(owner)
            history.append({'year': end.year, 'filing_ref': receipt,
                            'adjusted_parent_profit_krw': str(profit),
                            'owner_cash_proxy_krw': None if owner is None else str(owner)})
        if years != list(range(years[0], years[0] + 5)):
            raise ValueError('ANNUAL_HISTORY_NOT_CONSECUTIVE_ASCENDING')
        normalized = median(earnings)
        cash_anchor = median(cash) if len(cash) == 5 else None
        result = {'schema': 'QT-NORMALIZED-EARNINGS-REFERENCE-v1',
                  'asset_id': asset_id, 'as_of': as_of, 'currency': 'KRW',
                  'state': 'RESEARCH_ARITHMETIC_ONLY', 'history': history,
                  'normalized_parent_earnings_krw': str(normalized),
                  'normalized_owner_cash_proxy_krw': None if cash_anchor is None else str(cash_anchor),
                  'normalized_earnings_per_reference_share': None,
                  'owner_cash_per_reference_share': None,
                  'reported_eps': None, 'fair_value': None, 'safety_margin': None,
                  'cycle_coverage_verified': False, 'source_verified': False,
                  'independent_review': False, 'valuation_authorized': False,
                  'decision_authorized': False, 'order_authorized': False,
                  'blockers': ['SOURCE_AND_CYCLE_VALIDATION', 'CURRENT_CORPORATE_ACTIONS',
                               'REPORTED_EPS_WEIGHTED_AVERAGE_AND_DILUTION', 'INDEPENDENT_REVIEW']}
        if cash_anchor is None:
            result['blockers'].append('INCOMPLETE_OWNER_CASH_BRIDGE')
        if share_reference is None or rights is None:
            result['blockers'].append('CLASS_RIGHTS_OR_SHARE_REFERENCE_MISSING')
            return result
        _ref(share_reference['source_ref'])
        _ref(rights['source_ref'])
        share_date = _date(share_reference['date'])
        rights_date = _date(rights['effective_date'])
        share_available = _date(share_reference['available_date'])
        rights_available = _date(rights['available_date'])
        if (share_reference['asset_id'] != asset_id or rights['asset_id'] != asset_id
                or share_reference['basis'] != 'OUTSTANDING_EXCLUDING_TREASURY'
                or not rights_date <= share_date <= share_available < cutoff
                or not rights_date <= rights_available < cutoff
                or share_date < _date(annual_rows[-1]['period_end'])):
            raise ValueError('SHARE_OR_RIGHTS_PROVENANCE')
        if rights['model'] != 'PARTICIPATING_EQUAL_RESIDUAL_FIXED_EXTRA':
            result['blockers'].append('UNSUPPORTED_CLASS_RIGHTS')
            return result
        common = _shares(share_reference['common'])
        preferred = _shares(share_reference['preferred'])
        priority = _money(rights['extra_annual_krw_per_preferred_share'])
        result['share_reference_date'] = share_reference['date']
        result['share_source_ref'] = share_reference['source_ref']
        result['rights_source_ref'] = rights['source_ref']
        try:
            result['normalized_earnings_per_reference_share'] = _allocate(normalized, common, preferred, priority)
            if cash_anchor is not None:
                result['owner_cash_per_reference_share'] = _allocate(cash_anchor, common, preferred, priority)
        except ValueError:
            result['blockers'].append('UNSUPPORTED_PRIORITY_WATERFALL')
        return result
