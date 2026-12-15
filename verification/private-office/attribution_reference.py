"""Preregistered candidate return attribution, not actual investment performance."""
from decimal import Decimal,Context,localcontext
from portfolio_projection import require,number
from benchmark_reference import fingerprint,instant
COMPONENTS=("market","allocation","selection","fx","dividends","execution","trade_tax","operating")
def link(plan,rows,*,expected_sha):
    out={"state":"BLOCKED","actual_attribution":False,"decision_authorized":False}
    if plan.get("environment")!="SCENARIO":return out
    require(fingerprint(plan)==expected_sha and plan["method"]=="PRIOR_WEALTH_ADDITIVE_V1" and plan["dividends"]=="EXCLUDED_FROM_OTHER_COMPONENTS" and plan["base_currency"]=="KRW","PLAN")
    require(isinstance(rows,list) and rows,"PERIODS")
    with localcontext(Context(prec=80)):
        total={k:Decimal(0) for k in (*COMPONENTS,"residual")};strategies={};wealth=Decimal(1);prev=None
        for row in rows:
            a,b=instant(row["start"]),instant(row["end"])
            require(instant(plan["registered_at"])<a<b and (prev is None or a==prev) and row["environment"]=="SCENARIO","PERIOD")
            r=number(row["return_fraction"]);require(r>=-1,"RETURN")
            require(set(row["components"])==set(COMPONENTS),"COMPONENT_COVERAGE")
            values={k:number(v) for k,v in row["components"].items()}
            values["residual"]=r-sum(values.values())
            for k,v in values.items():total[k]+=wealth*v
            # Independent descriptive partition, not added again to factor effects.
            ss=row["strategy_contributions"];require(isinstance(ss,dict) and ss and "UNATTRIBUTED" not in ss,"STRATEGY_COVERAGE")
            amounts={k:number(v) for k,v in ss.items()}
            amounts["UNATTRIBUTED"]=r-sum(amounts.values())
            for k,v in amounts.items():strategies[k]=strategies.get(k,Decimal(0))+wealth*v
            wealth*=1+r;prev=b
        require(sum(total.values())==wealth-1 and sum(strategies.values())==wealth-1,"RECONCILIATION")
        return {**out,"state":"SCENARIO_COMPUTED","total_return":str(wealth-1),"factor_contributions":{k:str(v) for k,v in total.items()},"strategy_contributions":{k:str(v) for k,v in strategies.items()},"method":plan["method"]}
def replacement(old,new,costs):
    out={"state":"DEFER","automatic_trade":False,"policy_threshold_active":False}
    try:
        require(old["environment"]==new["environment"]=="SCENARIO" and old["currency"]==new["currency"] and old["currency"] in ("USD","KRW") and old["horizon_days"]==new["horizon_days"]==365 and old["as_of"]==new["as_of"],"COMPARABILITY")
        instant(old["as_of"])
        lo,hi=number(new["lower_return"]),number(old["upper_return"])
        require(lo>=-1 and hi>=-1 and number(old["lower_return"])<=hi and number(new["upper_return"])>=lo,"BOUNDS")
        require(isinstance(costs,dict) and set(costs)=={"commission","spread_slippage","fx","incremental_tax","other_execution"},"COST_COVERAGE")
        drag=sum(number(v,nonnegative=True) for v in costs.values())
        net=lo-hi-drag
        return {**out,"state":"RESEARCH_CANDIDATE" if net>=Decimal("0.05") else "DEFER","conservative_net_advantage":str(net),"reason":"RESEARCH_THRESHOLD_ONLY"}
    except (ValueError,KeyError,TypeError,ArithmeticError):return {**out,"reason":"MISSING_OR_INCOMPARABLE_COST_RETURN"}
