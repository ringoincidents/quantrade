"""Predeclared policy-weight reference benchmark. Scenario only, never live comparison."""
from decimal import Decimal,Context,localcontext
from datetime import datetime
import hashlib,json
from portfolio_projection import require,number,text
import ips_diagnostic as ips
ENVIRONMENTS={"LIVE","MANUAL","PAPER","BACKTEST","SCENARIO"}
def instant(s):
    v=datetime.fromisoformat(s)
    require(v.utcoffset() is not None,"TIMESTAMP_REQUIRED");return v
def fingerprint(plan):
    return hashlib.sha256(json.dumps(plan,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def compare(plan,periods,portfolio,*,expected_plan_sha):
    out={"state":"BLOCKED","reason":"BENCHMARK_NOT_APPROVED","actual_benchmark":False,"decision_authorized":False}
    # The canonical primary benchmark has no approved specification today.
    if not isinstance(plan,dict) or plan.get("environment")!="SCENARIO":return out
    require(fingerprint(plan)==expected_plan_sha,"BENCHMARK_PLAN_CHANGED")
    require(plan["policy_sha"]==ips.POLICY_BLOB and plan["base_currency"]=="KRW","POLICY_MISMATCH")
    require(plan["rebalance"]=="EACH_DECLARED_PERIOD_START","UNSUPPORTED_REBALANCE")
    weights=ips.load()["allocation_bps"];sleeves=plan["sleeves"]
    require(isinstance(sleeves,list) and bool(sleeves),"SLEEVES_REQUIRED")
    totals={k:0 for k in weights};ids=set()
    for x in sleeves:
        text(x["index"],120);text(x["market"],40)
        require(x["sleeve"] in totals and x["currency"] in ("KRW","USD") and x["hedge"] in ("NONE","FULL_RETURN_ALREADY_HEDGED_KRW"),"SLEEVE_SCOPE")
        require(type(x["weight_bps"]) is int and 0<x["weight_bps"]<=10000 and x["id"] not in ids,"WEIGHT_OR_ID")
        if x["hedge"]=="FULL_RETURN_ALREADY_HEDGED_KRW":require(x["currency"]=="KRW","HEDGED_SERIES_MUST_BE_KRW")
        totals[x["sleeve"]]+=x["weight_bps"];ids.add(x["id"])
    require(totals==weights,"POLICY_SLEEVE_WEIGHTS")
    require(portfolio.get("environment")=="SCENARIO","CROSS_ENVIRONMENT")
    require(len(periods)>0 and len(periods)==len(portfolio["periods"]),"PERIOD_COVERAGE")
    with localcontext(Context(prec=80)):
        wealth=Decimal(1);actual=Decimal(1);prev=None;detail=[]
        for r,p in zip(periods,portfolio["periods"]):
            start,end=instant(r["start"]),instant(r["end"])
            require(start<end and (prev is None or start==prev) and instant(plan["registered_at"])<start,"PLAN_OR_PERIOD_TIME")
            require(r["environment"]=="SCENARIO" and p["start"]==r["start"] and p["end"]==r["end"],"CROSS_ENVIRONMENT_OR_PERIOD")
            require(set(r["total_returns"])==ids,"INDEX_COVERAGE")
            period=Decimal(0)
            for x in sleeves:
                q=r["total_returns"][x["id"]]
                require(q["index"]==x["index"] and q["currency"]==x["currency"] and q["kind"]=="TOTAL_RETURN","SERIES_MISMATCH")
                ret=number(q["return_fraction"]);require(ret>=-1,"INVALID_RETURN")
                fx=Decimal(0)
                if x["currency"]=="USD":
                    require(x["hedge"]=="NONE","HEDGE_UNVERIFIED")
                    fx=number(r["usd_krw_return_fraction"]);require(fx>-1,"INVALID_FX")
                converted=(1+ret)*(1+fx)-1
                period+=converted*Decimal(x["weight_bps"])/10000
            pr=number(p["return_fraction"]);require(pr>=-1,"INVALID_PORTFOLIO_RETURN")
            wealth*=1+period;actual*=1+pr;prev=end
            detail.append({"end":r["end"],"benchmark_return_fraction":str(period),"portfolio_return_fraction":str(pr)})
        return {"state":"SCENARIO_COMPUTED","plan_sha":expected_plan_sha,"actual_benchmark":False,
                "benchmark_return_fraction":str(wealth-1),"portfolio_return_fraction":str(actual-1),
                "arithmetic_excess_fraction":str(actual-wealth),"periods":detail,"decision_authorized":False}
def economic_result(pnl,costs,*,environment):
    require(environment in ENVIRONMENTS,"ENVIRONMENT")
    if costs is None:return {"state":"COST_COVERAGE_UNKNOWN","economic_pnl":None}
    seen=set();ops=Decimal(0);rd=Decimal(0)
    for c in costs:
        require(c["environment"]==environment and c["currency"]=="KRW" and c["id"] not in seen,"CROSS_ENVIRONMENT_OR_DUPLICATE")
        seen.add(c["id"]);v=number(c["amount"],nonnegative=True)
        require(type(c["included_in_nav"]) is bool and c["category"] in ("OPERATING","RD") and c["basis"] in ("CASH_PAID","ALLOCATED","NONCASH_ESTIMATE"),"COST_CLASSIFICATION")
        if not c["included_in_nav"]:
            if c["category"]=="RD":rd+=v
            else:ops+=v
    return {"state":"INPUTS_COMPUTED","environment":environment,"operating_net":str(number(pnl)-ops),
            "rd_inclusive_net":str(number(pnl)-ops-rd),"independently_reconciled":False}
