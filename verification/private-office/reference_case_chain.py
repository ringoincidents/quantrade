"""Bounded actual reference research chain; no trade or independent opinion.

Consumes the existing hash-checked daily archive inputs. All detailed outputs
stay in the private report. This is not a new work queue, strategy activation,
recommendation, capital allocation or a synthetic vote.
"""
from decimal import Decimal
import hashlib,json,math

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def build(report,market_facts):
    if report["decision_authorized"] is not False or report["order_authorized"] is not False:
        raise ValueError("CASE_AUTHORITY")
    positions=report["positions"]
    held={}
    for p in positions:
        v=Decimal(p["value"])
        if not v.is_finite() or v<0 or p["currency"] not in ("USD","KRW"):raise ValueError("CASE_POSITION")
        if v==0:continue
        asset=("KRX:" if p["currency"]=="KRW" else "US:")+p["symbol"]
        held[asset]=held.get(asset,Decimal(0))+v
    # All eligible same-session US reference sample rows, not a market-wide screen.
    benchmark=market_facts.get("MARKET:US",{})
    session=benchmark.get("spy_session")
    eligible=[]
    for asset,f in sorted(market_facts.items()):
        if not asset.startswith("US:") or not session or f.get("session")!=session:continue
        values=[f.get(k) for k in ("relative_spy20_pct","relative_spy60_pct","rsi14","annualized_volatility20_pct","distance_from_60bar_peak_pct")]
        if any(type(x) not in (int,float) or not math.isfinite(x) for x in values):continue
        eligible.append({"asset":asset,"session":session,"held":asset in held,
            "relative_spy20_pct":values[0],"relative_spy60_pct":values[1],"rsi14":values[2],
            "annualized_volatility20_pct":values[3],"distance_from_60bar_peak_pct":values[4],
            "above_sma200":f.get("above_sma200")})
    eligible.sort(key=lambda r:(-r["relative_spy20_pct"],r["asset"]))
    # Research priority only, not expected return or advice. Keep all sample rows.
    cases=[]
    for row in eligible:
        stages=[]
        def stage(owner,receiver,state,facts,missing):
            node={"owner":owner,"receiver":receiver,"state":state,"facts":facts,"missing":missing,
                  "predecessor_sha256":stages[-1]["sha256"] if stages else None,
                  "independent_review":False,"handoff_accepted":False,"decision_authorized":False,"order_authorized":False}
            stages.append({**node,"sha256":digest(node)})
        stage("DATA","TECH","REFERENCE_ONLY",{"session":session,"market_sha256":report["market_sha256"]},["CLOSE_PARITY","FULL_UNIVERSE"])
        stage("TECH","STR","REFERENCE_ONLY",row,["POINT_IN_TIME_UNIVERSE","VALIDATED_STRATEGY","SECTOR_FLOWS"])
        stage("STR","FUND","REFERENCE_ONLY",{"research_priority":"RELATIVE_STRENGTH_SAMPLE_ONLY"},["OOS_NET_PERFORMANCE"])
        stage("FUND","CTR","BLOCKED",{},["CURRENT_NORMALIZED_FILINGS","FAIR_VALUE","SAFETY_MARGIN"])
        flags=[]
        if row["relative_spy60_pct"]<0:flags.append("NEGATIVE_60BAR_RELATIVE_RETURN")
        if row["above_sma200"] is False:flags.append("BELOW_SMA200")
        if row["rsi14"]>=70:flags.append("RSI_GE_70")
        stage("CTR","PORT","REFERENCE_ONLY",{"mechanical_challenge_flags":flags},["INDEPENDENT_REVIEW","BEAR_CASE","VALUATION"])
        stage("PORT","RISK","BLOCKED",{"baseline":"NO_CHANGE","already_held":row["held"]},["RECONCILED_NAV_CASH","FUNDED_ALTERNATIVES","FEES"])
        stage("RISK","IC","BLOCKED",{},["EXACT_PLAN","INDEPENDENT_RISK","ACTUAL_NAV_DRAWDOWN"])
        stage("IC","HQ","BLOCKED",{"disposition":"DEFER_INSUFFICIENT_EVIDENCE"},["INDEPENDENT_ACCEPTANCE","AUTHORIZED_QUORUM"])
        cases.append({"asset":row["asset"],"stages":stages,"terminal_sha256":stages[-1]["sha256"]})
    return {"schema":"QT-REFERENCE-CASE-CHAIN-v1","broker_sha256":report["broker_sha256"],"market_sha256":report["market_sha256"],
        "scope":"DATED_US_PROVIDER_SAMPLE_NOT_FULL_UNIVERSE","sample_count":len(eligible),"held_count":len(held),"cases":cases,
        "independent_acceptance_count":0,"decision_authorized":False,"order_authorized":False}

def verify(chain):
    if chain["decision_authorized"] is not False or chain["order_authorized"] is not False or chain["independent_acceptance_count"]!=0:
        raise ValueError("CHAIN_AUTHORITY")
    for case in chain["cases"]:
        prev=None
        for node in case["stages"]:
            raw={k:v for k,v in node.items() if k!="sha256"}
            if node["predecessor_sha256"]!=prev or digest(raw)!=node["sha256"]:raise ValueError("CHAIN_DIGEST")
            if any(node[k] is not False for k in ("independent_review","handoff_accepted","decision_authorized","order_authorized")):raise ValueError("STAGE_AUTHORITY")
            prev=node["sha256"]
        if prev!=case["terminal_sha256"]:raise ValueError("CHAIN_TERMINAL")
    return True
