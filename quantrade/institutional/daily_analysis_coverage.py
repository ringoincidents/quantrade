"""Daily coverage audit of existing Case evidence. Scenario only; no authority."""
import hashlib
import json
from datetime import datetime,date

SLOTS = {
 "MARKET": "index_returns breadth trend volatility rates_curve credit_liquidity fx economic_releases event_calendar sector_relative_strength sector_operating_cycle sector_flows positioning_sentiment cross_market_risk opportunity_universe".split(),
 "ISSUER": "quote filings_and_events business_competition industry_cycle valuation_range safety_margin profitability growth_revisions cash_flow balance_sheet capital_allocation chart_minute chart_daily chart_weekly chart_monthly chart_yearly ma_geometry momentum relative_strength volume_liquidity investor_flows catalysts bear_case bull_base_bear invalidation entry_exit_alternatives".split(),
 "PORTFOLIO": "reconciled_nav free_cash_open_orders fx_exposure allocation lookthrough_concentration correlation stress_losses drawdown risk_limits costs_tax_lots no_action_comparison replacement_advantage funding_and_sizing risk_veto review_and_availability research_validity decision_expiry".split(),
}

def clock(s):
    if not isinstance(s,str): raise ValueError("timestamp required")
    t=datetime.fromisoformat(s.replace("Z","+00:00"))
    if t.utcoffset() is None: raise ValueError("timezone required")
    return t

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()).hexdigest()

def audit_daily_case(conn, case_id, *, market_sessions, issuers, portfolio_session, as_of):
    """Trusted runtime supplies scope/session; declarations are NOT source verification.
    No model-facing tool, no live gate. Ordinary Case evidence is not modified.
    """
    at=clock(as_of)
    if not case_id or not isinstance(market_sessions,dict) or not market_sessions or not isinstance(issuers,dict):
        raise ValueError("scope required")
    scopes={("MARKET",s):t for s,t in market_sessions.items()}
    for s,v in issuers.items():
        if v not in market_sessions: raise ValueError("issuer venue missing")
        scopes["ISSUER",s]=market_sessions[v]
    scopes["PORTFOLIO","PORTFOLIO"]=portfolio_session
    if any(not isinstance(s,str) or not s.strip() or date.fromisoformat(t).isoformat()!=t for (_,s),t in scopes.items()):
        raise ValueError("invalid scope/session")
    expected={(a,b,c):t for (a,b),t in scopes.items() for c in SLOTS[a]}
    found={k:[] for k in expected}
    malformed=[]
    rows=conn.execute("SELECT evidence_id,source,observed_at,fact,provenance,created_at FROM evidence WHERE case_id=? ORDER BY evidence_id",(case_id,)).fetchall()
    for eid,source,observed,fact,provenance,created in rows:
        try:
            tag=json.loads(provenance).get("daily_coverage")
            if tag is None: continue
            key=tag["scope"],tag["subject"],tag["slot"]
            if key not in expected: raise ValueError("unexpected scope")
            obs,avail,expiry,captured=map(clock,(observed,tag["available_at"],tag["expires_at"],created))
            value=json.loads(fact)["value"]
            def present(v):
                if v is None: return False
                if isinstance(v,str): return bool(v.strip()) and v.strip().upper() not in {"UNKNOWN","N/A","STALE","BLOCKED","MISSING","UNVERIFIED"}
                if isinstance(v,(list,dict)): return bool(v) and all(present(x) for x in (v.values() if isinstance(v,dict) else v))
                return isinstance(v,(int,float,bool))
            digest(value)
            status="DECLARED_CURRENT"
            if (not source or not isinstance(tag.get("method_version"),str) or not tag["method_version"].strip() or tag.get("environment")!="SCENARIO" or not present(value) or not obs<=avail<=captured<=at or expiry<=avail):
                status="INVALID"
            elif expiry<=at or tag.get("review_session")!=expected[key]:
                status="STALE"
            found[key].append({"id":eid,"status":status,"sha256":digest([eid,source,observed,fact,provenance,created])})
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            malformed.append(eid)
    cells=[]
    for key in sorted(expected):
        entries=found[key]
        status="MISSING" if not entries else "CONFLICT" if len(entries)!=1 else entries[0]["status"]
        cells.append({"scope":key[0],"subject":key[1],"slot":key[2],"review_session":expected[key],"status":status,"evidence":entries})
    n=sum(c["status"]=="DECLARED_CURRENT" for c in cells)
    result={"schema":"QT-DAILY-COVERAGE-v0.1","case_id":case_id,"as_of":as_of,"environment":"SCENARIO","cells":cells,"required":len(cells),"declared_current":n,"malformed_evidence_ids":sorted(malformed),"status":"DECLARED_COVERAGE_COMPLETE" if n==len(cells) and not malformed else "INCOMPLETE","source_authenticity_verified":False,"scope_completeness_verified":False,"analysis_quality_verified":False,"independent_review_verified":False,"order_authorized":False,"policy_activated":False}
    return {**result,"report_sha256":digest(result)}
