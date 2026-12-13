"""Bounded actual reference research chain; no trade or independent opinion.

Consumes the existing hash-checked daily archive inputs. All detailed outputs
stay in the private report. This is not a new work queue, strategy activation,
recommendation, capital allocation or a synthetic vote.
"""
from decimal import Decimal,localcontext,Context
import hashlib,json,math

def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()

def compare_candidate(candidate,eligible,held):
    """Dated observed comparison, never a future-return or capital proposal.
    Compare only actual positive-value held securities with same-session
    reference observations. Missing observations remain explicit.
    """
    by={r["asset"]:r for r in eligible if r["held"]}
    same_venue=sorted(a for a in held if a.startswith("US:") and a!=candidate["asset"])
    rows=[]
    for asset in same_venue:
        other=by.get(asset)
        if other is None:
            rows.append({"asset":asset,"state":"MISSING_COMPARABLE_REFERENCE"})
            continue
        d20=candidate["relative_spy20_pct"]-other["relative_spy20_pct"]
        d60=candidate["relative_spy60_pct"]-other["relative_spy60_pct"]
        vol=candidate["annualized_volatility20_pct"]-other["annualized_volatility20_pct"]
        dd=candidate["distance_from_60bar_peak_pct"]-other["distance_from_60bar_peak_pct"]
        rows.append({"asset":asset,"state":"OBSERVED_COMPARISON_ONLY",
            "relative_return20_spread_pp":round(d20,6),"relative_return60_spread_pp":round(d60,6),
            "annualized_volatility20_spread_pp":round(vol,6),"distance_from_peak60_spread_pp":round(dd,6),
            "observed_dominance":d20>=0 and d60>=0 and vol<=0 and dd>=0 and (d20>0 or d60>0 or vol<0 or dd>0)})
    return {"basis":"SAME_SESSION_SPY_RELATIVE_PRICE_REFERENCE",
        "session":candidate["session"],"baseline":"NO_CHANGE",
        "candidate_is_held":candidate["held"],"same_venue_held_comparisons":rows,
        "other_venue_held_count":sum(a.startswith("KRX:") for a in held),
        "comparable_count":sum(r["state"]=="OBSERVED_COMPARISON_ONLY" for r in rows),
        "expected_net_replacement_advantage_pct":None,"cash_alternative_return_pct":None,
        "proposed_sale":None,"proposed_purchase":None,"target_weight":None,
        "state":"BLOCKED_EXPECTED_RETURN_AND_CAPITAL_CONTEXT",
        "missing":["ACCEPTED_FORWARD_RETURN_SCENARIOS","COMPARABLE_HORIZON","EXECUTION_COSTS_AND_TAX","RECONCILED_CASH_NAV","INDEPENDENT_RISK_REVIEW","APPROVED_POLICY"],
        "decision_authorized":False,"order_authorized":False}

def readiness_summary(chain):
    """HQ projection of the existing reference path, not a second work queue.
    Count missing dependencies per case/owner and expose next blocked stage.
    These are producer-reported dependencies, not independently accepted work.
    """
    from collections import Counter
    blockers=Counter()
    states=Counter()
    first_blocked=Counter()
    cases_with_blockers=0
    for case in chain["cases"]+chain["held_cases"]:
        seen=set()
        first=None
        for n in case["stages"]:
            states[n["state"]]+=1
            if n["state"]=="BLOCKED" and first is None:first=n["owner"]
            seen.update((n["owner"],reason) for reason in n["missing"])
        blockers.update(seen)
        if seen:cases_with_blockers+=1
        if first is not None:first_blocked[first]+=1
    return {"state":"REFERENCE_ONLY_NOT_ACCEPTED","case_count":len(chain["cases"])+len(chain["held_cases"]),
        "cases_with_missing_dependencies":cases_with_blockers,
        "stage_states":dict(sorted(states.items())),
        "first_blocked_stage_counts":dict(sorted(first_blocked.items())),
        "dependency_counts":[{"owner":owner,"dependency":reason,"affected_cases":count}
            for (owner,reason),count in sorted(blockers.items(),key=lambda item:(-item[1],item[0]))],
        "independent_acceptance_count":0,"decision_authorized":False,"order_authorized":False}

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
    def stage(owner,receiver,state,facts,missing):
        node={"owner":owner,"receiver":receiver,"state":state,"facts":facts,"missing":missing,
              "predecessor_sha256":stages[-1]["sha256"] if stages else None,
              "independent_review":False,"handoff_accepted":False,"decision_authorized":False,"order_authorized":False}
        stages.append({**node,"sha256":digest(node)})
    cases=[]
    for row in eligible:
        stages=[]
        stage("DATA","TECH","REFERENCE_ONLY",{"session":session,"market_sha256":report["market_sha256"]},["CLOSE_PARITY","FULL_UNIVERSE"])
        stage("TECH","STR","REFERENCE_ONLY",row,["POINT_IN_TIME_UNIVERSE","VALIDATED_STRATEGY","SECTOR_FLOWS"])
        stage("STR","FUND","REFERENCE_ONLY",{"research_priority":"RELATIVE_STRENGTH_SAMPLE_ONLY"},["OOS_NET_PERFORMANCE"])
        stage("FUND","CTR","BLOCKED",{},["CURRENT_NORMALIZED_FILINGS","FAIR_VALUE","SAFETY_MARGIN"])
        flags=[]
        if row["relative_spy60_pct"]<0:flags.append("NEGATIVE_60BAR_RELATIVE_RETURN")
        if row["above_sma200"] is False:flags.append("BELOW_SMA200")
        if row["rsi14"]>=70:flags.append("RSI_GE_70")
        stage("CTR","PORT","REFERENCE_ONLY",{"mechanical_challenge_flags":flags},["INDEPENDENT_REVIEW","BEAR_CASE","VALUATION"])
        comparison=compare_candidate(row,eligible,held)
        stage("PORT","RISK","BLOCKED",{"baseline":"NO_CHANGE","already_held":row["held"],"opportunity_comparison":comparison},comparison["missing"])
        stage("RISK","IC","BLOCKED",{},["EXACT_PLAN","INDEPENDENT_RISK","ACTUAL_NAV_DRAWDOWN"])
        stage("IC","HQ","BLOCKED",{"disposition":"DEFER_INSUFFICIENT_EVIDENCE"},["INDEPENDENT_ACCEPTANCE","AUTHORIZED_QUORUM"])
        cases.append({"asset":row["asset"],"stages":stages,"terminal_sha256":stages[-1]["sha256"]})
    # Separate existing-portfolio review, available even when external price
    # history is missing. Exact native security exposure, no FX/NAV mixing.
    held_cases=[]
    tech=report.get("departmental_outputs",{}).get("TECH",{}).get("facts",{}).get("held_chart_reference",{})
    charts={("KRX:" if r["currency"]=="KRW" else "US:")+r["symbol"]:r for r in tech.get("rows",[])}
    extensions=report.get("read_extensions",{})
    orders=report.get("departmental_outputs",{}).get("EXEC",{}).get("facts",{})
    with localcontext(Context(prec=50)):
        totals={currency:sum((v for k,v in held.items() if k.startswith(venue+":")),Decimal(0))
                for currency,venue in (("KRW","KRX"),("USD","US"))}
        for asset,value in sorted(held.items()):
            currency="KRW" if asset.startswith("KRX:") else "USD"
            share=value/totals[currency]
            stages=[]
            chart=charts.get(asset,{}).get("frames",{})
            stage("DATA","TECH" if chart else "PORT","REFERENCE_ONLY",{"broker_sha256":report["broker_sha256"],"asset":asset,"currency":currency,
                  "observed_security_value":str(value)},["CASH","ACCOUNT_SCOPE_RECONCILIATION"])
            if chart:
                # Exact symbol match and hash-bound extension already checked
                # by the local archive adapter. Never imply finality or a signal.
                stage("TECH","PORT","REFERENCE_ONLY",{"frames":chart,
                      "candle_sha256":extensions.get("candles",{}).get("sha256"),
                      "finality_verified":False},["FINALITY","VALIDATED_STRATEGY","MULTIFRAME_COVERAGE"])
            stage("PORT","RISK","REFERENCE_ONLY",{"native_securities_share":str(share),"baseline":"NO_CHANGE"},["FX_NAV","ALTERNATIVES","COSTS"])
            risk={"hypothetical_down20_native":str(-value*Decimal(".20"))}
            if "orders" in extensions:
                risk["ordinary_order_scope_reference"]={k:orders.get(k) for k in ("ordinary_open_query_complete","closed_window_query_complete","conditional_orders_verified")}
                risk["order_sha256"]=extensions["orders"]["sha256"]
            stage("RISK","CTR","REFERENCE_ONLY",risk,["INDEPENDENT_RISK","ACTUAL_DRAWDOWN","LIQUIDITY","RECONCILED_CASH_AND_CONDITIONAL_ORDERS"])
            stage("CTR","IC","REFERENCE_ONLY",{"mechanical_challenge_flags":["SECURITIES_ONLY_NOT_NAV","NO_VALIDATED_FAIR_VALUE"]},["INDEPENDENT_REVIEW","EXACT_CASE"])
            stage("IC","HQ","BLOCKED",{"disposition":"DEFER_INSUFFICIENT_EVIDENCE"},["INDEPENDENT_ACCEPTANCE","AUTHORIZED_QUORUM"])
            held_cases.append({"asset":asset,"stages":stages,"terminal_sha256":stages[-1]["sha256"]})
    result={"schema":"QT-REFERENCE-CASE-CHAIN-v1","broker_sha256":report["broker_sha256"],"market_sha256":report["market_sha256"],
        "scope":"DATED_US_PROVIDER_SAMPLE_NOT_FULL_UNIVERSE","sample_count":len(eligible),"held_count":len(held),"cases":cases,"held_cases":held_cases,
        "independent_acceptance_count":0,"decision_authorized":False,"order_authorized":False}
    result["hq_readiness"]=readiness_summary(result)
    return result

def verify(chain):
    if chain["decision_authorized"] is not False or chain["order_authorized"] is not False or chain["independent_acceptance_count"]!=0:
        raise ValueError("CHAIN_AUTHORITY")
    if chain["sample_count"]!=len(chain["cases"]) or chain["held_count"]!=len(chain["held_cases"]):raise ValueError("CHAIN_SCOPE")
    for group,paths in (("cases",(("DATA","TECH","STR","FUND","CTR","PORT","RISK","IC"),)),("held_cases",(("DATA","PORT","RISK","CTR","IC"),("DATA","TECH","PORT","RISK","CTR","IC")))):
      assets=set()
      for case in chain[group]:
        asset=case["asset"]
        if not isinstance(asset,str) or not asset.startswith(("US:","KRX:")) or asset in assets:raise ValueError("CHAIN_ASSET_SCOPE")
        assets.add(asset)
        stages=case["stages"]
        if tuple(n["owner"] for n in stages) not in paths:raise ValueError("CHAIN_STAGE_PATH")
        source=stages[0]["facts"]
        if group=="cases":
            if not asset.startswith("US:") or stages[1]["facts"]["asset"]!=asset or source["market_sha256"]!=chain["market_sha256"] or source["session"]!=stages[1]["facts"]["session"]:raise ValueError("CHAIN_SOURCE_BINDING")
        elif source["asset"]!=asset or source["broker_sha256"]!=chain["broker_sha256"]:raise ValueError("CHAIN_SOURCE_BINDING")
        prev=None
        for i,node in enumerate(stages):
            receiver=stages[i+1]["owner"] if i+1<len(stages) else "HQ"
            if node["receiver"]!=receiver or node["state"] not in ("REFERENCE_ONLY","BLOCKED") or not isinstance(node["missing"],list) or any(not isinstance(x,str) or not x for x in node["missing"]):raise ValueError("CHAIN_STAGE_CONTRACT")
            raw={k:v for k,v in node.items() if k!="sha256"}
            if node["predecessor_sha256"]!=prev or digest(raw)!=node["sha256"]:raise ValueError("CHAIN_DIGEST")
            if any(node[k] is not False for k in ("independent_review","handoff_accepted","decision_authorized","order_authorized")):raise ValueError("STAGE_AUTHORITY")
            prev=node["sha256"]
        if prev!=case["terminal_sha256"]:raise ValueError("CHAIN_TERMINAL")
    if "hq_readiness" in chain and chain["hq_readiness"]!=readiness_summary(chain):raise ValueError("CHAIN_HQ_READINESS")
    return True

def reconcile_held_coverage(report,c):
    tech=report['departmental_outputs']['TECH']
    # Reconcile observed reference cells to the exact held universe.
    # Do not promote any to VERIFIED or count incomplete minute sessions.
    by={("KRX:" if r["currency"]=="KRW" else "US:")+r["symbol"]:r for r in c["rows"]}
    cells=report["coverage_cells"]
    for cell in cells:
        if cell["scope"]!="ISSUER" or cell["state"]!="BLOCKED":continue
        frames=by.get(cell["subject"],{}).get("frames",{})
        d=frames.get("daily",{});m=frames.get("minute",{})
        r=d.get("research_features") or {}
        slot=cell["slot"]
        valid=(slot=="chart_daily" and bool(d.get("bars")) or
               slot=="chart_minute" and bool(m.get("bars")) or
               slot=="ma_geometry" and r.get("ma_width") is not None or
               slot=="momentum" and d.get("rsi14") is not None or
               slot=="volume_liquidity" and d.get("volume_ratio20") is not None)
        if valid:
            cell["state"]="REFERENCE_ONLY"
            cell["source"]="Toss held provider observation; finality, completeness and parity pending"
    report["coverage"]["reference_cells"]=sum(x["state"]=="REFERENCE_ONLY" for x in cells)
    for owner,entry in report["department_preflight"].items():
        entry["reference_cells"]=sum(x["owner"]==owner and x["state"]=="REFERENCE_ONLY" for x in cells)
    tech["facts"]["coverage"]={"reference":sum(x["owner"]=="TECH" and x["state"]=="REFERENCE_ONLY" for x in cells),
        "required":sum(x["owner"]=="TECH" for x in cells),
        "missing":[{"subject":x["subject"],"slot":x["slot"]} for x in cells if x["owner"]=="TECH" and x["state"]!="REFERENCE_ONLY"]}
    return report

def refresh_held_cases(report):
    """Attach real same-snapshot extensions to existing held cases without
    losing externally researched sample cases or accepting any handoff."""
    chain=report["reference_case_chain"]
    verify(chain)
    updated=build(report,{})
    if any(chain[k]!=updated[k] for k in ("broker_sha256","market_sha256","held_count")):
        raise ValueError("CASE_SOURCE_CHANGED")
    result={**chain,"held_cases":updated["held_cases"]}
    result["hq_readiness"]=readiness_summary(result)
    verify(result)
    report["reference_case_chain"]=result
    return result
