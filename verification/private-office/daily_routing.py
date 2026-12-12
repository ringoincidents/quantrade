"""Canonical daily ownership and required-input registry."""
from quantrade.institutional.daily_analysis_coverage import SLOTS

# Each slot has exactly one accountable owner; these are routing assignments,
# not proof the corresponding department has delivered an analysis.
GROUPS = {
    "MARKET": {
        "MACRO": "rates_curve credit_liquidity fx economic_releases event_calendar cross_market_risk",
        "TECH": "index_returns breadth trend volatility sector_relative_strength sector_flows positioning_sentiment",
        "FUND": "sector_operating_cycle",
        "STR": "opportunity_universe",
    },
    "ISSUER": {
        "DATA": "quote filings_and_events",
        "FUND": "business_competition industry_cycle valuation_range safety_margin profitability growth_revisions cash_flow balance_sheet capital_allocation bull_base_bear catalysts",
        "TECH": "chart_minute chart_daily chart_weekly chart_monthly chart_yearly ma_geometry momentum relative_strength volume_liquidity investor_flows",
        "CTR": "bear_case invalidation",
        "STR": "entry_exit_alternatives",
    },
    "PORTFOLIO": {
        "PORT": "reconciled_nav free_cash_open_orders fx_exposure allocation lookthrough_concentration costs_tax_lots no_action_comparison replacement_advantage funding_and_sizing",
        "RISK": "correlation stress_losses drawdown risk_limits risk_veto",
        "IC": "review_and_availability decision_expiry",
        "R&D": "research_validity",
    },
}
def owner_map():
    out={}
    for scope,groups in GROUPS.items():
        for owner,fields in groups.items():
            for slot in fields.split():
                key=scope,slot
                if key in out: raise ValueError("DUPLICATE_ROUTE")
                out[key]=owner
    if set(out)!={(scope,slot) for scope,slots in SLOTS.items() for slot in slots}:
        raise ValueError("ROUTE_COVERAGE")
    return out

# Source gates are deliberately conservative. No caller can set them true
# by supplying a successful fixture or by changing a reference status.
REQUIREMENTS={
    "DATA": ("rights_and_provider_access","scope_and_sessions","price_and_filings"),
    "MACRO": ("macro_current_vintages","scope_and_sessions"),
    "TECH": ("rights_and_provider_access","scope_and_sessions","price_and_actions","flow_history"),
    "FUND": ("current_normalized_filings","industry_history","valuation_assumptions"),
    "CTR": ("current_case_evidence","independent_review"),
    "STR": ("validated_research","current_case_evidence","universe_coverage"),
    "PORT": ("reconciled_portfolio","current_case_evidence","accepted_fx"),
    "RISK": ("reconciled_portfolio","risk_history","policy_activation","independent_review"),
    "IC": ("independent_review","policy_activation","founder_availability"),
    "R&D": ("validated_research",),
}
DENIED={"rights_and_provider_access","policy_activation"}
F08="https://github.com/ringoincidents/quantrade/issues/142"

