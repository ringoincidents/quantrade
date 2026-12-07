"""Actual signed reference coverage, not canonical verified evidence or authority."""
from decimal import Decimal
SLOTS = {
 "MARKET": "index_returns breadth trend volatility rates_curve credit_liquidity fx economic_releases event_calendar sector_relative_strength sector_operating_cycle sector_flows positioning_sentiment cross_market_risk opportunity_universe".split(),
 "ISSUER": "quote filings_and_events business_competition industry_cycle valuation_range safety_margin profitability growth_revisions cash_flow balance_sheet capital_allocation chart_minute chart_daily chart_weekly chart_monthly chart_yearly ma_geometry momentum relative_strength volume_liquidity investor_flows catalysts bear_case bull_base_bear invalidation entry_exit_alternatives".split(),
 "PORTFOLIO": "reconciled_nav free_cash_open_orders fx_exposure allocation lookthrough_concentration correlation stress_losses drawdown risk_limits costs_tax_lots no_action_comparison replacement_advantage funding_and_sizing risk_veto review_and_availability research_validity decision_expiry".split(),
}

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


def assessment(r):
    routes=owner_map()
    subjects={"MARKET":("KRX","US"),"ISSUER":("KRX:005930","US:AAPL","US:IBM"),"PORTFOLIO":("PORTFOLIO",)}
    evidence={}
    p=r.get("price_reference") or {}
    sessions=p.get("sessions",{})
    rows=p.get("rows",{})
    def add(scope,subject,slots,source):
        for slot in slots:evidence[scope,subject,slot]=source
    if all(rows.get(k,{}).get("state")=="OBSERVED_BREADTH" for k in ("KRX_KOSPI","KRX_KOSDAQ")):
        add("MARKET","KRX",["breadth"],"KRX provider rows; universe not certified")
    kr=rows.get("KRX_KOSPI",{})
    quote=kr.get("target_quote") if kr.get("state")=="OBSERVED_BREADTH" else None
    if quote:add("ISSUER","KRX:005930",["quote"],"KRX "+sessions["KRX"]+" observed close; parity pending")
    fund=r.get("state")=="REPORT_READY" and r.get("asset_id")=="KRX:005930"
    if fund:add("ISSUER","KRX:005930",["filings_and_events","profitability","balance_sheet"],"DART "+r["period"]+" annual reference; not current event coverage")
    facts={}
    macro=p.get("macro",{})
    m2,m10,fx=(macro.get(k,{}) for k in ("DGS2","DGS10","DEXKOUS"))
    if m2.get("state")==m10.get("state")=="OBSERVED" and m2["date"]==m10["date"]:
        add("MARKET","US",["rates_curve"],"FRED DGS2/DGS10 same observation date; not vintage verified")
        facts["MARKET:US"]={"yield_date":m2["date"],"ust2y_pct":m2["value"],"ust10y_pct":m10["value"],"yield_10y_2y_bp":100*(m10["value"]-m2["value"])}
    if fx.get("state")=="OBSERVED":
        for venue in ("US","KRX"):
            add("MARKET",venue,["fx"],"FRED DEXKOUS dated reference; not account conversion rate")
            facts.setdefault("MARKET:"+venue,{}).update({"fx_date":fx["date"],"krw_per_usd":fx["value"]})
    bench=rows.get("MASSIVE_SPY",{})
    bf=bench.get("features") if bench.get("state")=="OBSERVED_FEATURES" else None
    if bf:
        add("MARKET","US",["index_returns","trend","volatility"],"SPY ETF proxy, split-adjusted provider bars, not total return index")
        facts.setdefault("MARKET:US",{}).update({"spy_session":sessions["US"],"spy_above_sma200":bf["close"]>bf["sma200"],
            "spy_return20_pct":100*bf["return20"],"spy_return60_pct":100*bf["return60"],"spy_volatility20_pct":100*bf["volatility20"]})
    if fund:
        m={k:Decimal(v) for k,v in r["metrics"].items()}
        facts["KRX:005930"]={"period":r["period"],"operating_margin_pct":r["ratios"]["operating_margin_pct"],"net_margin_pct":r["ratios"]["net_margin_pct"],"liabilities_to_equity_pct":r["ratios"]["liabilities_to_equity_pct"],
            "net_income_to_year_end_equity_pct":float(m["net_income"]/m["equity"]*100)}
        if quote:facts["KRX:005930"].update({"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]})
    elif quote:facts["KRX:005930"]={"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]}
    for symbol in ("AAPL","IBM"):
        row=rows.get("MASSIVE_"+symbol,{})
        if row.get("state")!="OBSERVED_FEATURES":continue
        asset="US:"+symbol;f=row["features"]
        add("ISSUER",asset,["quote","chart_daily","ma_geometry","momentum","volume_liquidity"],"Massive split-adjusted provider daily bars; reference only")
        facts[asset]={"session":sessions["US"],"observed_adjusted_close_usd":f["close"],
            "above_sma200":f["close"]>f["sma200"],"sma200_slope5_pct":100*f["sma200_slope5"],
            "return20_pct":100*f["return20"],"return60_pct":100*f["return60"],
            "annualized_volatility20_pct":100*f["volatility20"],"distance_from_60bar_peak_pct":100*f["drawdown60"],
            "rsi14":f["rsi14"],"volume_ratio20":f["volume_ratio20"]}
        if bf:
            add("ISSUER",asset,["relative_strength"],"Same-session SPY relative price returns; corporate action parity pending")
            facts[asset].update({"relative_spy20_pct":100*((1+f["return20"])/(1+bf["return20"])-1),"relative_spy60_pct":100*((1+f["return60"])/(1+bf["return60"])-1)})
    cells=[]
    for (scope,slot),owner in sorted(routes.items()):
        for subject in subjects[scope]:
            source=evidence.get((scope,subject,slot))
            cells.append({"scope":scope,"subject":subject,"slot":slot,"owner":owner,
                          "state":"REFERENCE_ONLY" if source else "BLOCKED","source":source})
    return {"schema":"QT-REFERENCE-ASSESSMENT-v1","scope_verified":False,"status":"BLOCKED_LIVE_DECISION",
            "slot_types":len(routes),"required_cells":len(cells),"reference_cells":len(evidence),
            "verified_daily_cells":0,"facts":facts,"cells":cells,"decision_authorized":False,"order_authorized":False}
def selftest():
    x=assessment({})
    assert x["slot_types"]==58 and x["required_cells"]==125 and x["reference_cells"]==0
    assert x["verified_daily_cells"]==0 and not x["decision_authorized"]
    f=dict(close=100,sma200=90,sma200_slope5=.01,return20=.1,return60=.2,volatility20=.3,drawdown60=-.1,rsi14=50,volume_ratio20=1)
    r={"price_reference":{"sessions":{"KRX":"2026-12-04","US":"2026-12-04"},
       "rows":{"MASSIVE_SPY":{"state":"OBSERVED_FEATURES","features":f},
               "MASSIVE_AAPL":{"state":"OBSERVED_FEATURES","features":dict(f,return20=.21)}},
       "macro":{"DGS2":{"state":"OBSERVED","date":"2026-12-03","value":4.0},
                "DGS10":{"state":"OBSERVED","date":"2026-12-03","value":4.5},
                "DEXKOUS":{"state":"OBSERVED","date":"2026-12-03","value":1400}}}}
    a=assessment(r)
    assert abs(a["facts"]["US:AAPL"]["relative_spy20_pct"]-10)<1e-9
    assert a["facts"]["MARKET:US"]["yield_10y_2y_bp"]==50
    assert a["reference_cells"]==12 and a["verified_daily_cells"]==0
    r["price_reference"]["macro"]["DGS2"]["date"]="2026-12-02"
    assert "yield_10y_2y_bp" not in assessment(r)["facts"]["MARKET:US"]
    print("QT_REFERENCE_ASSESSMENT_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
