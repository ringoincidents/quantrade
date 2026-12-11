"""Actual signed reference coverage, not canonical verified evidence or authority."""
from decimal import Decimal
from daily_routing import owner_map, REQUIREMENTS, DENIED
from quantrade.capabilities.research_preflight import DependencyCheck, ResearchPreflightInput, evaluate_research_preflight
from datetime import datetime, timezone

def valuation_inputs(report,quote,quote_session):
    """Reverse DCF research hurdle, not an estimate of observed cash flow or value.
    Reuse the canonical DCF arithmetic on one unit of hypothetical cash flow.
    No probability forecast, capital authority, or safety-margin recommendation.
    """
    from dataclasses import asdict
    from datetime import date
    from zoneinfo import ZoneInfo
    from quantrade.capabilities.cash_flow_valuation import CashFlowDCFInput,CashFlowDCFScenario,evaluate_cash_flow_dcf
    from quantrade.capabilities.valuation_method_applicability import DomainCheck,ValuationMethodApplicabilityInput,evaluate_method_applicability
    import math,re
    if report.get("asset_id")!="KRX:005930" or report.get("state")!="REPORT_READY":raise ValueError("VALUATION_SCOPE")
    receipt=report.get("filing_ref")
    if not isinstance(receipt,str) or not re.fullmatch(r"[0-9]{14}",receipt):raise ValueError("VALUATION_RECEIPT")
    published=datetime.fromisoformat(report["publication_date_eod"])
    if published.utcoffset() is None:raise ValueError("VALUATION_PUBLICATION")
    # DART publication is conservative end-of-day; same-day quote cannot
    # prove it was available at market close.
    valid_quote=bool(isinstance(quote,dict) and quote.get("asset_id")==report["asset_id"] and quote.get("currency")=="KRW"
        and type(quote.get("close")) in (int,float) and math.isfinite(quote["close"]) and quote["close"]>0
        and quote_session and date.fromisoformat(quote_session)>published.astimezone(ZoneInfo("Asia/Seoul")).date())
    gate=evaluate_method_applicability(ValuationMethodApplicabilityInput(
        case_id="REFERENCE-"+receipt,method_id="OWNER_CASH_FLOW_DCF",
        semantic_status="MISSING",semantic_artifact_ref="DART:"+receipt,
        domain_checks=(DomainCheck("dated_quote",valid_quote,"DATED_PRICE_AFTER_PUBLICATION_MISSING"),
            DomainCheck("owner_cash_flow_per_share",False,"NORMALIZED_OWNER_CASH_FLOW_PER_SHARE_MISSING"),
            DomainCheck("share_class_and_actions",False,"SHARE_CLASS_AND_CORPORATE_ACTION_PARITY_MISSING"),
            DomainCheck("assumption_validation",False,"INDEPENDENT_ASSUMPTION_VALIDATION_MISSING"))))
    result={"schema":"QT-REVERSE-DCF-REFERENCE-v1","state":"BLOCKED_ACTUAL_VALUATION",
        "filing_ref":receipt,"quote_session":quote_session if valid_quote else None,
        "quote_krw":quote["close"] if valid_quote else None,"method_gate":asdict(gate),
        "owner_cash_flow_per_share":None,"fair_value":None,"safety_margin":None,
        "sensitivity_assumptions":"ILLUSTRATIVE_GRID_NOT_CALIBRATED","rows":[],
        "independent_review":False,"valuation_authorized":False,"decision_authorized":False,"order_authorized":False}
    if not valid_quote:return result
    # Each grid point is standalone arithmetic, not a probability-weighted
    # scenario. Solve P = CF * DCF(1). A 20% illustrative margin condition
    # P <= 0.8*V needs a larger anchor; no claim it is achievable.
    price=float(quote["close"])
    for discount in (8,10,12):
        for terminal in (0,2,3):
            scenario=CashFlowDCFScenario("UNIT","Unit anchor only",1.0,1.0,0.0,float(terminal),float(discount),5,("ILLUSTRATIVE_GRID",))
            artifact=evaluate_cash_flow_dcf(CashFlowDCFInput("REFERENCE-"+receipt,report["asset_id"],quote_session,price,"KRW",1.0,0.0,(scenario,)))
            multiplier=artifact.scenarios[0]["fair_value"]
            result["rows"].append({"discount_rate_pct":discount,"terminal_growth_pct":terminal,"explicit_growth_pct":0,"explicit_years":5,
                "required_cash_flow_per_share_for_price":round(price/multiplier,6),
                "required_cash_flow_per_share_for_20pct_margin":round(price/(.8*multiplier),6)})
    return result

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
    short_rows={}
    if r.get("price_partial_reference") is not None:
        from price_packet import validate_short
        try:short_rows=validate_short(r["price_partial_reference"],p)["rows"]
        except (ValueError,TypeError,KeyError,OverflowError,AttributeError):pass
    bench=rows.get("MASSIVE_SPY",{})
    bf=bench.get("features") if bench.get("state")=="OBSERVED_FEATURES" else None
    if bf:
        add("MARKET","US",["index_returns","trend","volatility"],"SPY ETF proxy, split-adjusted provider bars, not total return index")
        facts.setdefault("MARKET:US",{}).update({"spy_session":bench.get("last",sessions["US"]),"spy_above_sma200":bf["close"]>bf["sma200"],
            "spy_return20_pct":100*bf["return20"],"spy_return60_pct":100*bf["return60"],"spy_volatility20_pct":100*bf["volatility20"]})
    elif "MASSIVE_SPY" in short_rows:
        bench=short_rows["MASSIVE_SPY"];bf=bench["features"]
        add("MARKET","US",["index_returns","volatility"],"SPY short-window scheduled reference only; long trend blocked")
        facts.setdefault("MARKET:US",{}).update({"spy_session":bench["last"],"spy_return20_pct":100*bf["return20"],
            "spy_return60_pct":100*bf["return60"],"spy_volatility20_pct":100*bf["volatility20"],
            "spy_long_window_blocker":bench["long_blocker"],"spy_reference_scope":"SHORT_WINDOW_ONLY"})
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
        if "owner_attribution_reference" in r:
            from research_link import validate_owner_attribution
            o=validate_owner_attribution(r["owner_attribution_reference"],r["filing_ref"],r["period"],r["publication_date_eod"],r["metrics"])
            v={k:Decimal(x) for k,x in o["metrics"].items()}
            facts["KRX:005930"]["owner_attribution_reference"]={**o,
                "parent_profit_to_year_end_parent_equity_pct":str((v["parent_profit"]/v["parent_equity"]*100).quantize(Decimal(".01"))),
                "parent_profit_share_pct":str((v["parent_profit"]/v["net_income"]*100).quantize(Decimal(".01"))) if v["net_income"]>0 else None,
                "book_value_per_share":None,"owner_cash_flow_per_share":None,"fair_value":None,
                "normalization_verified":False,"independent_review":False}
        if "share_count_reference" in r:
            from research_link import validate_share_count
            sc=validate_share_count(r["share_count_reference"],r["filing_ref"],r["period"],r["publication_date_eod"])
            counts=sc["classes"]
            facts["KRX:005930"]["share_count_reference"]={**sc,
                "common_treasury_pct_of_issued":str((Decimal(counts["COMMON"]["treasury"])/counts["COMMON"]["issued"]*100).quantize(Decimal(".01"))),
                "preferred_treasury_pct_of_issued":str((Decimal(counts["PREFERRED"]["treasury"])/counts["PREFERRED"]["issued"]*100).quantize(Decimal(".01"))),
                "common_eps":None,"preferred_eps":None,"common_book_value_per_share":None,"owner_cash_flow_per_share":None,
                "missing":["WEIGHTED_AVERAGE_CLASS_SHARES","CLASS_EARNINGS_ALLOCATION","CURRENT_CORPORATE_ACTIONS","NORMALIZED_OWNER_CASH_FLOW"],
                "independent_review":False}
        if "comparative_reference" in r:
            from research_link import validate_comparative
            c=validate_comparative(r["comparative_reference"],r["filing_ref"],r["period"],r["publication_date_eod"],current_assets=m["assets"])
            prior={k:Decimal(v) for k,v in c["metrics"].items()}
            def growth(k):return str(((m[k]/prior[k]-1)*100).quantize(Decimal(".01"))) if prior[k]>0 else None
            def transition(k):return "LOSS_TO_PROFIT" if prior[k]<0<m[k] else "PROFIT_TO_LOSS" if m[k]<0<prior[k] else "NO_SIGN_CROSSING"
            margin_now=m["operating_income"]/m["revenue"]*100
            margin_prior=prior["operating_income"]/prior["revenue"]*100
            facts["KRX:005930"]["operating_cycle_inputs"]={**c,"revenue_growth_pct":growth("revenue"),"operating_income_growth_pct":growth("operating_income"),"net_income_growth_pct":growth("net_income"),"operating_margin_change_pp":str((margin_now-margin_prior).quantize(Decimal(".01"))),"operating_income_transition":transition("operating_income"),"net_income_transition":transition("net_income"),"cycle_state":"INSUFFICIENT_HISTORY","sector_cycle":None,"growth_revisions_verified":False}
            if "inventory_metrics" in c:
                inv={k:Decimal(v) for k,v in c["inventory_metrics"].items()}
                current,previous=inv["current_year_end"],inv["prior_year_end"]
                inv_growth=(current/previous-1)*100 if previous>0 else None
                sales_growth=(m["revenue"]/prior["revenue"]-1)*100
                def pct(x):return str(x.quantize(Decimal(".01"))) if x is not None else None
                facts["KRX:005930"]["operating_cycle_inputs"]["inventory_diagnostics"]={"inventory_growth_pct":pct(inv_growth),"inventory_minus_sales_growth_pp":pct(inv_growth-sales_growth) if inv_growth is not None else None,"year_end_inventory_to_annual_revenue_pct":pct(current/m["revenue"]*100),"prior_year_end_inventory_to_annual_revenue_pct":pct(previous/prior["revenue"]*100),"inventory_days":None,"sector_inventory_verified":False,"cycle_turning_point":None}
        if quote:facts["KRX:005930"].update({"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]})
        if r.get("publication_date_eod") and r.get("filing_ref"):
            facts["KRX:005930"]["valuation_reference"]=valuation_inputs(r,quote,sessions.get("KRX"))
    elif quote:facts["KRX:005930"]={"quote_session":sessions["KRX"],"observed_close_krw":quote["close"],"daily_change_pct":quote["change_pct"]}
    for symbol in ("AAPL","IBM"):
        row=rows.get("MASSIVE_"+symbol,{})
        asset="US:"+symbol
        if row.get("state")!="OBSERVED_FEATURES":
            if "MASSIVE_"+symbol not in short_rows:continue
            row=short_rows["MASSIVE_"+symbol];f=row["features"]
            add("ISSUER",asset,["quote"],"Short-window split-adjusted reference; long and full chart inputs blocked")
            facts[asset]={"session":row["last"],"observed_adjusted_close_usd":f["close"],
                "return20_pct":100*f["return20"],"return60_pct":100*f["return60"],
                "annualized_volatility20_pct":100*f["volatility20"],"distance_from_60bar_peak_pct":100*f["drawdown60"],
                "reference_scope":"SHORT_WINDOW_ONLY","long_window_blocker":row["long_blocker"]}
            if bf and row["last"]==bench.get("last"):
                add("ISSUER",asset,["relative_strength"],"Matched-session short SPY price returns; parity pending")
                facts[asset].update({"relative_spy20_pct":100*((1+f["return20"])/(1+bf["return20"])-1),
                    "relative_spy60_pct":100*((1+f["return60"])/(1+bf["return60"])-1)})
            continue
        f=row["features"]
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
    fund["publication_date_eod"]="2026-03-10T23:59:59+09:00"
    fund["comparative_reference"]={"basis":"CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","metric_unit":"KRW_TRILLION","filing_ref":fund["filing_ref"],"period":fund["period"],"prior_period":"2024-12-31","available_at":fund["publication_date_eod"],"metrics":{"revenue":"125.000","operating_income":"10.000","net_income":"-5.000"},"historical_pit_verified":False,"industry_cycle_verified":False,"valuation_authorized":False}
    v=assessment(fund,held_issuers=["KRX:005930"])
    op=v["facts"]["KRX:005930"]["operating_cycle_inputs"]
    assert op["revenue_growth_pct"]=="20.00" and op["operating_income_growth_pct"]=="200.00"
    assert op["net_income_growth_pct"] is None and op["net_income_transition"]=="LOSS_TO_PROFIT"
    assert op["operating_margin_change_pp"]=="12.00" and op["cycle_state"]=="INSUFFICIENT_HISTORY"
    assert v["reference_cells"]==4 and v["verified_daily_cells"]==0
    q={"asset_id":"KRX:005930","currency":"KRW","close":100.0}
    val=valuation_inputs(fund,q,"2026-12-04")
    assert len(val["rows"])==9 and val["fair_value"] is None and val["safety_margin"] is None
    assert val["method_gate"]["status"]=="NOT_APPLICABLE" and not val["valuation_authorized"]
    flat=next(x for x in val["rows"] if x["discount_rate_pct"]==10 and x["terminal_growth_pct"]==0)
    assert abs(flat["required_cash_flow_per_share_for_price"]-10)<1e-5
    assert abs(flat["required_cash_flow_per_share_for_20pct_margin"]-12.5)<1e-5
    assert valuation_inputs(fund,q,"2026-03-10")["rows"]==[]
    assert valuation_inputs(fund,{**q,"asset_id":"KRX:000660"},"2026-12-04")["rows"]==[]
    assert valuation_inputs(fund,None,None)["rows"]==[]
    fund["comparative_reference"]["inventory_metrics"]={"current_year_end":"20.000","prior_year_end":"25.000"}
    d=assessment(fund)["facts"]["KRX:005930"]["operating_cycle_inputs"]["inventory_diagnostics"]
    assert d["inventory_growth_pct"]=="-20.00" and d["inventory_minus_sales_growth_pp"]=="-40.00"
    assert d["year_end_inventory_to_annual_revenue_pct"]=="13.33" and d["prior_year_end_inventory_to_annual_revenue_pct"]=="20.00"
    assert d["inventory_days"] is None and d["cycle_turning_point"] is None
    fund["comparative_reference"]["inventory_metrics"]["prior_year_end"]="0.000"
    assert assessment(fund)["facts"]["KRX:005930"]["operating_cycle_inputs"]["inventory_diagnostics"]["inventory_growth_pct"] is None
    from price_packet import pack,pack_short,LABELS
    from datetime import date,timedelta
    from quantrade.workbench.session_calendar import ANNUAL_US_CLOSED
    at=datetime(2026,12,7,10,30,tzinfo=timezone.utc)
    core=pack({k:{"state":"VALIDATION_BLOCKED"} for k in LABELS},at)
    dates=[date(2026,12,4)-timedelta(days=i) for i in range(100)]
    first=[d for d in dates if d.weekday()<5 and d not in ANNUAL_US_CLOSED][60].isoformat()
    sf={"close":100.0,"return20":.1,"return60":.2,"volatility20":.3,"drawdown60":-.1}
    sr={"state":"OBSERVED_SHORT_FEATURES","bars":61,"first":first,"last":"2026-12-04","features":sf,"long_blocker":"LONG_SESSION_COVERAGE"}
    ext=pack_short({"MASSIVE_SPY":sr,"MASSIVE_AAPL":{**sr,"features":{**sf,"return20":.21}}},core)
    result=assessment({"price_reference":core,"price_partial_reference":ext})
    assert result["reference_cells"]==4 and result["verified_daily_cells"]==0
    assert abs(result["facts"]["US:AAPL"]["relative_spy20_pct"]-10)<1e-9
    assert "above_sma200" not in result["facts"]["US:AAPL"] and "spy_above_sma200" not in result["facts"]["MARKET:US"]
    assert not result["decision_authorized"] and not result["order_authorized"]
    assert all(c["state"]=="BLOCKED" for c in result["cells"] if c["slot"] in {"trend","ma_geometry","chart_daily","momentum"})
    assert assessment({"price_reference":core,"price_partial_reference":{**ext,"captured_at":"invalid"}})["reference_cells"]==0
    print("QT_REFERENCE_ASSESSMENT_OFFLINE_PASS",flush=True)
if __name__=="__main__":selftest()
