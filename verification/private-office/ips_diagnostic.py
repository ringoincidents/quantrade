"""Inactive IPS v0.2 policy diagnostics. Never grants canonical investment authority.

Exact Founder-approved reference copied from #174; implementation/activation is
not authorized. Outputs are hypothetical limits, never a risk clearance.
"""
from decimal import Decimal, Context, localcontext
import hashlib
import json
from pathlib import Path

POLICY_BLOB="0edc8f5d7686bd0e1d97bb503547907a84fd5369"
HERE=Path(__file__).resolve().parent
REF=(HERE.parents[1]/"governance/ips/QT_IPS_V0_2.reference.json"
     if HERE.name=="private-office" and HERE.parent.name=="verification"
     else HERE/"QT_IPS_V0_2.reference.json")

def require(ok,reason):
    if not ok:raise ValueError(reason)

def load():
    raw=REF.read_bytes()
    git_hash=hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\x00"+raw).hexdigest()
    require(git_hash==POLICY_BLOB,"POLICY_REFERENCE_CHANGED")
    p=json.loads(raw)
    require(p["policy"]["decision_id"]=="QT-DEC-20261129-01" and p["policy"]["reference_only"] is True
            and p["policy"]["runtime_activation_authorized"] is False,"POLICY_SCOPE")
    require(p["execution"]["live_order_enabled"] is False and p["ai_budget"]["enabled"] is False
            and p["ai_budget"]["authorized_monthly_usd_cents"]==0,"AUTHORITY_SCOPE")
    require(sum(p["allocation_bps"].values())==10000,"ALLOCATION_SUM")
    return p

def bps(x, *, low=0, high=10000):
    require(type(x) is int and low<=x<=high,"BPS_INVALID")
    return x

def drawdown_stage(drawdown_bps):
    bps(drawdown_bps)
    levels=load()["drawdown_bps"]
    stage=next((k.upper() for k in ("emergency","special_review","defensive","caution","watch")
                if drawdown_bps>=levels[k]),"NORMAL")
    return {"stage":stage,"drawdown_bps":drawdown_bps,"mode":"INACTIVE_REFERENCE",
            "risk_clearance":False,"automatic_liquidation":False,"automatic_recovery":False,
            "order_authorized":False}

def stress_bucket_returns(returns_bps):
    """Policy target allocation only, not a measured portfolio or current drawdown."""
    p=load()
    weights=p["allocation_bps"]
    require(isinstance(returns_bps,dict) and set(returns_bps)==set(weights),"STRESS_INPUTS_REQUIRED")
    with localcontext(Context(prec=50)):
        result=sum(Decimal(w)*bps(returns_bps[k],low=-10000,high=100000)/10000 for k,w in weights.items())
    return {"mode":"HYPOTHETICAL_TARGET_ALLOCATION","portfolio_return_bps":str(result),
            "hypothetical_loss_bps":str(max(Decimal(0),-result)),
            "comparable_stage":drawdown_stage(int(min(10000,max(Decimal(0),-result))))["stage"],
            "actual_portfolio":False,"measured_drawdown":False,"risk_clearance":False,
            "order_authorized":False}

def ceiling(category,*,stress_loss_bps,existing_pending_bps,case_risk_consumed_bps,
            headrooms_bps,core_qualified=False,lookthrough_verified=False,risk_veto=False):
    """Test arithmetic of the approved reference, not a complete risk model.
    Every headroom is explicitly supplied; no invented aggregate risk capacity.
    """
    p=load()
    out={"mode":"INACTIVE_REFERENCE","additional_ceiling_bps":None,"risk_clearance":False,
         "target_weight":None,"order_authorized":False}
    if risk_veto is True:return {**out,"state":"BLOCKED","reason":"RISK_VETO"}
    if category not in p["position"] or category not in ("core","normal","speculative"):
        return {**out,"state":"BLOCKED","reason":"CATEGORY_UNKNOWN"}
    if not lookthrough_verified or (category=="core" and not core_qualified):
        return {**out,"state":"BLOCKED","reason":"EXPOSURE_OR_CORE_UNVERIFIED"}
    needed={"issuer","sector","theme","cash_after_costs","aggregate_risk","liquidity"}
    if category=="speculative":needed.add("speculative_total")
    if not isinstance(headrooms_bps,dict) or set(headrooms_bps)!=needed:
        return {**out,"state":"BLOCKED","reason":"HEADROOM_MISSING"}
    try:
        c=p["position"][category]
        stress=max(bps(stress_loss_bps),c["stress_floor_bps"])
        existing=bps(existing_pending_bps)
        consumed=bps(case_risk_consumed_bps)
        headrooms=[bps(v) for v in headrooms_bps.values()]
    except ValueError:return {**out,"state":"BLOCKED","reason":"MATERIAL_INPUT_INVALID"}
    with localcontext(Context(prec=50)):
        risk_capacity=max(Decimal(0),Decimal(c["case_loss_budget_bps"])-max(Decimal(consumed),Decimal(existing)*stress/10000))
        case_limit=risk_capacity*10000/stress
        category_limit=max(0,c["category_cap_bps"]-existing)
        bound=int(min(case_limit,category_limit,*headrooms))
    return {**out,"state":"ARITHMETIC_ONLY","additional_ceiling_bps":bound,"stress_bps":stress}

def lot_ceiling(category,*,nav_krw,unit_cost_krw,minimum_lot,requested_units,**kwargs):
    """Diagnostic exact KRW per whole lot, includes already pending exposure."""
    from portfolio_projection import number
    result=ceiling(category,**kwargs)
    result["maximum_units"]=None;result["requested_fits"]=False
    if result["state"]!="ARITHMETIC_ONLY":return result
    try:
        nav=number(nav_krw,nonnegative=True);cost=number(unit_cost_krw,nonnegative=True)
        require(nav>0 and cost>0,"MATERIAL_INPUT_INVALID")
        require(type(minimum_lot) is int and minimum_lot>0 and type(requested_units) is int and requested_units>0,"LOT_INVALID")
    except ValueError:return {**result,"state":"BLOCKED","reason":"LOT_OR_NAV_INVALID"}
    with localcontext(Context(prec=80)):
        cap=nav*Decimal(result["additional_ceiling_bps"])/10000
        units=int(cap//(cost*minimum_lot))*minimum_lot
    return {**result,"maximum_units":units,"requested_fits":requested_units%minimum_lot==0 and requested_units<=units,"additional_ceiling_krw":str(cap)}

def drawdown_from_marks(performance):
    """Flow-neutral drawdown from existing reconciled mark engine, no auto action."""
    from decimal import Decimal
    require(performance.get("schema")=="performance-boundary-v1","PERFORMANCE_CONTRACT")
    current=Decimal(performance["current_drawdown_fraction"])
    require(current.is_finite() and -1<=current<=0,"DRAWDOWN_RANGE")
    result=drawdown_stage(int(-current*10000))
    return {**result,"basis":"FLOW_ADJUSTED_SAMPLED_WEALTH","independent_reconciliation":False}


def aggregate_exposure(snapshot,orders,*,environment):
    """Gross long-only reference exposure. Pending sells NEVER create capacity.
    ETF wrappers count once in allocation; constituents count in look-through.
    No guessed aggregate stress/correlation model or real risk clearance.
    """
    from portfolio_projection import number
    out={"state":"BLOCKED","mode":"INACTIVE_REFERENCE","risk_clearance":False,"order_authorized":False}
    if environment!="SCENARIO":return {**out,"reason":"SCENARIO_ONLY"}
    p=load();limits=p["exposure_bps"]
    try:
        nav=number(snapshot["nav_krw"],nonnegative=True);cash=number(snapshot["cash_krw"],nonnegative=True)
        require(nav>0 and isinstance(orders,list),"NAV_OR_ORDERS")
        require(snapshot["pending_complete"] is True and snapshot["holdings_complete"] is True,"COVERAGE")
        values={k:{} for k in ("issuer","sector","theme")}
        totals={"broad_diversified_etf":Decimal(0),"speculative_total":Decimal(0)}
        positions={};metadata={};pending_cost=Decimal(0);seen=set()
        def apply(row,value):
            asset=row["asset"];kind=row["kind"];cat=row["category"];parts=row["lookthrough"]
            require(isinstance(asset,str) and asset and kind in ("DIRECT","ETF") and cat in ("core","normal","speculative"),"CLASSIFICATION")
            require(row["leveraged_inverse"] is False,"LEVERAGED_OR_UNKNOWN")
            require(isinstance(parts,list) and 0<len(parts)<=1000,"LOOKTHROUGH")
            identity=tuple(sorted((part["issuer"],part["sector"],tuple(sorted(part["themes"])),part["weight_bps"]) for part in parts))
            info=(kind,cat,identity)
            require(asset not in metadata or metadata[asset]==info,"ASSET_MAPPING_CONFLICT")
            metadata[asset]=info
            require(sum(bps(q["weight_bps"]) for q in parts)==10000,"LOOKTHROUGH_COVERAGE")
            require(len({q["issuer"] for q in parts})==len(parts),"LOOKTHROUGH_DUPLICATE")
            if kind=="DIRECT":require(len(parts)==1,"DIRECT_MAPPING")
            if kind=="ETF":
                require(row.get("broad_diversified") is True,"ETF_CLASSIFICATION_UNVERIFIED")
                totals["broad_diversified_etf"]+=value
            if cat=="speculative":totals["speculative_total"]+=value
            positions[asset]=positions.get(asset,Decimal(0))+value
            for q in parts:
                v=value*Decimal(q["weight_bps"])/10000
                require(isinstance(q["themes"],list) and len(q["themes"])==len(set(q["themes"])),"THEMES")
                for k,names in (("issuer",[q["issuer"]]),("sector",[q["sector"]]),("theme",q["themes"])):
                    for name in names:
                        require(isinstance(name,str) and bool(name),"EXPOSURE_ID")
                        values[k][name]=values[k].get(name,Decimal(0))+v
        with localcontext(Context(prec=80)):
            holdings=snapshot["holdings"];require(isinstance(holdings,list),"HOLDINGS")
            held=Decimal(0)
            for row in holdings:
                require(row["asset"] not in seen,"DUPLICATE_HOLDING");seen.add(row["asset"])
                v=number(row["value_krw"],nonnegative=True);held+=v;apply(row,v)
            require(cash+held==nav,"NAV_MISMATCH")
            seen=set()
            for row in orders:
                require(isinstance(row["order_id"],str) and row["order_id"] and row["order_id"] not in seen,"DUPLICATE_ORDER");seen.add(row["order_id"])
                require(row["state"]=="OPEN_VERIFIED" and row["side"] in ("BUY","SELL"),"ORDER_UNKNOWN")
                if row["side"]=="SELL":continue
                v=number(row["remaining_notional_krw"],nonnegative=True);cost=number(row["max_cost_krw"],nonnegative=True)
                require(v>0,"ORDER_VALUE");pending_cost+=v+cost;apply(row,v)
            require(pending_cost<=cash,"CASH_RESERVATION")
            exposures={k:{n:str(v*10000/nav) for n,v in sorted(vs.items())} for k,vs in values.items()}
            breach=[f"{k}:{n}" for k,vs in values.items() for n,v in vs.items() if v*10000>nav*limits[k]]
            breach.extend(k for k,v in totals.items() if v*10000>nav*limits[k])
            return {**out,"state":"SCENARIO_EXPOSURE_COMPUTED","reason":None,"breaches":sorted(breach),
                    "exposures_bps":exposures,"asset_gross_bps":{k:str(v*10000/nav) for k,v in positions.items()},
                    "cash_after_pending_krw":str(cash-pending_cost),"pending_reserved_krw":str(pending_cost),
                    "bucket_bps":{k:str(v*10000/nav) for k,v in totals.items()},
                    "aggregate_stress_verified":False}
    except (KeyError,TypeError,ValueError,ArithmeticError):return {**out,"reason":"INCOMPLETE_OR_INVALID_EXPOSURE_INPUT"}
