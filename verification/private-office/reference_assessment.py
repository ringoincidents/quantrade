"""Actual signed reference coverage, not canonical verified evidence or authority."""
from decimal import Decimal
from daily_routing import owner_map, REQUIREMENTS, DENIED
from quantrade.capabilities.research_preflight import DependencyCheck, ResearchPreflightInput, evaluate_research_preflight
from datetime import datetime, timezone

def assessment(r, *, held_issuers=None):
    routes=owner_map()
    subjects={"MARKET":("KRX","US"),"ISSUER":("KRX:005930","US:AAPL","US:IBM"),"PORTFOLIO":("PORTFOLIO",)}
    if held_issuers is not None:
        import re
        if not isinstance(held_issuers,(list,tuple)) or len(held_issuers)>10000:
            raise ValueError("HOLDING_SCOPE")
        if any(not isinstance(x,str) or not re.fullmatch(r"(KRX|US):[^\x00-\x1f]{1,40}",x) for x in held_issuers):
            raise ValueError("HOLDING_SCOPE")
        subjects["ISSUER"]=tuple(sorted(set(held_issuers)))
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
        facts.setdefault("MARKET:US",{}).update({"spy_session":bench.get("last",sessions["US"]),"spy_above_sma200":bf["close"]>bf["sma200"],
            "spy_return20_pct":100*bf["return20"],"spy_return60_pct":100*bf["return60"],"spy_volatility20_pct":100*bf["volatility20"]})
    if fund:
        m={k:Decimal(v) for k,v in r["metrics"].items()}
        facts["KRX:005930"]={"period":r["period"],"operating_margin_pct":r["ratios"]["operating_margin_pct"],"net_margin_pct":r["ratios"]["net_margin_pct"],"liabilities_to_equity_pct":r["ratios"]["liabilities_to_equity_pct"],
            "net_income_to_year_end_equity_pct":float(m["net_income"]/m["equity"]*100)}
        if "cash_flow_reference" in r:
            from research_link import validate_cash_flow
            cash=validate_cash_flow(r["cash_flow_reference"],r["filing_ref"],r["period"])
            c={k:Decimal(v) for k,v in cash["metrics"].items()}
            facts["KRX:005930"]["cash_flow_reference"]={**cash,"cash_after_tangible_capex_krw_trillion":str(c["operating_cash_flow"]-c["ppe_cash_purchase"]),"operating_cash_flow_margin_pct":str((c["operating_cash_flow"]/m["revenue"]*100).quantize(Decimal("0.01"))),"valuation_ready":False}
            add("ISSUER","KRX:005930",["cash_flow"],"DART same annual filing CFO and tangible capex only; not full FCF or owner earnings")
        if quote:facts["KRX:005930"].update({"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]})
    elif quote:facts["KRX:005930"]={"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]}
    for symbol in ("AAPL","IBM"):
        row=rows.get("MASSIVE_"+symbol,{})
        if row.get("state")!="OBSERVED_FEATURES":continue
        asset="US:"+symbol;f=row["features"]
        add("ISSUER",asset,["quote","chart_daily","ma_geometry","momentum","volume_liquidity"],"Massive split-adjusted provider daily bars; reference only")
        facts[asset]={"session":row.get("last",sessions["US"]),"observed_adjusted_close_usd":f["close"],
            "above_sma200":f["close"]>f["sma200"],"sma200_slope5_pct":100*f["sma200_slope5"],
            "return20_pct":100*f["return20"],"return60_pct":100*f["return60"],
            "annualized_volatility20_pct":100*f["volatility20"],"distance_from_60bar_peak_pct":100*f["drawdown60"],
            "rsi14":f["rsi14"],"volume_ratio20":f["volume_ratio20"]}
        if bf and row.get("last",sessions["US"])==bench.get("last",sessions["US"]):
            add("ISSUER",asset,["relative_strength"],"Same-session SPY relative price returns; corporate action parity pending")
            facts[asset].update({"relative_spy20_pct":100*((1+f["return20"])/(1+bf["return20"])-1),"relative_spy60_pct":100*((1+f["return60"])/(1+bf["return60"])-1)})
    cells=[]
    for (scope,slot),owner in sorted(routes.items()):
        for subject in subjects[scope]:
            source=evidence.get((scope,subject,slot))
            cells.append({"scope":scope,"subject":subject,"slot":slot,"owner":owner,
                          "state":"REFERENCE_ONLY" if source else "BLOCKED","source":source})
    departments={}
    at=datetime.now(timezone.utc).isoformat()
    for owner,deps in REQUIREMENTS.items():
        checks=tuple(DependencyCheck(d,"DAILY_INPUT",True,"ACCESS_DENIED" if d in DENIED else "MISSING",
            "Not accepted as verified daily input; reference observations cannot promote authority",
            "https://github.com/ringoincidents/quantrade/issues/142",at) for d in deps)
        preflight=evaluate_research_preflight(ResearchPreflightInput("DAILY-"+owner,checks))
        departments[owner]={"state":preflight.status,"execute_allowed":preflight.execute_allowed,
            "reference_cells":sum(x["owner"]==owner and x["state"]=="REFERENCE_ONLY" for x in cells),
            "required_cells":sum(x["owner"]==owner for x in cells),
            "blockers":[x["dependency_id"] for x in preflight.blockers]}
    return {"schema":"QT-REFERENCE-ASSESSMENT-v1","scope_verified":False,"status":"BLOCKED_LIVE_DECISION",
            "slot_types":len(routes),"scope_kind":"ACTUAL_HOLDINGS_OBSERVED" if held_issuers is not None else "FIXED_REFERENCE_SAMPLE","issuer_count":len(subjects["ISSUER"]),"required_cells":len(cells),"reference_cells":sum(x["state"]=="REFERENCE_ONLY" for x in cells),
            "verified_daily_cells":0,"facts":facts,"cells":cells,"departments":departments,"decision_authorized":False,"order_authorized":False}
def selftest():
    x=assessment({})
    assert x["slot_types"]==58 and x["required_cells"]==125 and x["reference_cells"]==0
    assert x["verified_daily_cells"]==0 and not x["decision_authorized"]
    assert len(x["departments"])==10 and all(not d["execute_allowed"] for d in x["departments"].values())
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
    r["price_reference"]["rows"]["MASSIVE_AAPL"]["last"]="2026-12-03"
    stale=assessment(r)
    assert stale["facts"]["US:AAPL"]["session"]=="2026-12-03"
    assert "relative_spy20_pct" not in stale["facts"]["US:AAPL"]
    r["price_reference"]["macro"]["DGS2"]["date"]="2026-12-02"
    assert "yield_10y_2y_bp" not in assessment(r)["facts"]["MARKET:US"]
    fund={"state":"REPORT_READY","asset_id":"KRX:005930","period":"2025-12-31","filing_ref":"20260310002820",
          "metrics":{"assets":"300","liabilities":"100","equity":"200","revenue":"150","operating_income":"30","net_income":"15"},
          "ratios":{"operating_margin_pct":"20","net_margin_pct":"10","liabilities_to_equity_pct":"50"},
          "cash_flow_reference":{"basis":"CFS_ANNUAL_EXACT_CFO_PPE_ONLY","metric_unit":"KRW_TRILLION","filing_ref":"20260310002820","period":"2025-12-31","metrics":{"operating_cash_flow":"50.000","ppe_cash_purchase":"20.000"},"full_fcf_verified":False,"owner_cash_flow_verified":False,"valuation_authorized":False}}
    v=assessment(fund,held_issuers=["KRX:005930"])
    assert v["facts"]["KRX:005930"]["cash_flow_reference"]["cash_after_tangible_capex_krw_trillion"]=="30.000"
    assert v["reference_cells"]==4 and v["verified_daily_cells"]==0
    assert not v["facts"]["KRX:005930"]["cash_flow_reference"]["valuation_ready"]
    assert assessment(fund,held_issuers=["US:AAPL"])["reference_cells"]==0
    print("QT_REFERENCE_ASSESSMENT_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
