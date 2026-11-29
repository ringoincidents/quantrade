"""Use existing gross exposure and independent RiskOpinion on durable scenario
snapshots. No actual account/IPS activation; missing fill/FX/liquidity blocks.
"""
from dataclasses import asdict,replace
from decimal import Decimal,Context,localcontext
import json
from datetime import datetime
from portfolio_projection import require,number
import ips_diagnostic as ips
from quantrade.institutional.ic_reference import POLICY,clock
from quantrade.institutional.governed_review import is_governed
from quantrade.capabilities.risk_opinion import create_risk_opinion
def remaining_orders(snapshot):
    """Reconcile explicit cumulative partial fills to the same snapshot.
    Inputs are scenario facts, not broker evidence. No pending SELL credit.
    """
    require(snapshot["environment"]=="SCENARIO" and snapshot["fill_coverage_complete"] is True,"FILL_COVERAGE")
    at=clock(snapshot["as_of"]);rows=snapshot["orders"];require(isinstance(rows,list),"ORDER_LIST")
    fills=snapshot["reconciled_fills"];require(isinstance(fills,dict),"FILL_COVERAGE")
    seen=set();out=[]
    with localcontext(Context(prec=80)):
        for r in rows:
            ident=r["order_id"];require(isinstance(ident,str) and ident and ident not in seen,"DUPLICATE_ORDER");seen.add(ident)
            require(r["state"] in ("OPEN","PARTIAL","FILLED") and r["side"] in ("BUY","SELL"),"ORDER_STATE")
            require(clock(r["as_of"])==at,"ORDER_SNAPSHOT_MISMATCH")
            qty=number(r["quantity"],nonnegative=True);filled=number(r["filled_quantity"],nonnegative=True)
            require(qty>0 and 0<=filled<=qty and filled==number(fills[ident],nonnegative=True),"FILL_NOT_RECONCILED")
            require((r["state"]=="OPEN" and filled==0) or (r["state"]=="PARTIAL" and 0<filled<qty) or (r["state"]=="FILLED" and filled==qty),"FILL_STATE")
            remain=qty-filled
            if not remain:continue
            c=r["currency"];require(c in ("KRW","USD"),"CURRENCY")
            if c=="USD":
                require(clock(snapshot["fx_as_of"])==at,"FX_AS_OF")
                fx=number(snapshot["fx_usd_krw"],nonnegative=True);require(fx>0,"FX_MISSING")
            else:fx=Decimal(1)
            price=number(r["limit_price"],nonnegative=True);fee=number(r["remaining_max_fee"],nonnegative=True)
            require(price>0,"PRICE")
            out.append({**r,"state":"OPEN_VERIFIED","remaining_notional_krw":str(remain*price*fx),"max_cost_krw":str(fee*fx)})
        require(set(fills)==seen,"UNMATCHED_FILL")
    return out
def record(kernel,case_id,snapshot_id,request,*,expires_at):
    require(is_governed(kernel,case_id),"SCENARIO_CASE_REQUIRED")
    row=kernel.conn.execute("SELECT * FROM portfolio_snapshots WHERE case_id=? AND snapshot_id=?",(case_id,snapshot_id)).fetchone()
    require(row is not None,"SNAPSHOT_REQUIRED")
    snap=json.loads(row["snapshot"])
    require(snap.get("environment")=="SCENARIO" and request.state.snapshot_id==snapshot_id and request.portfolio_assessment.case_id==case_id,"SNAPSHOT_OR_CASE_BINDING")
    require(clock(snap["as_of"])==clock(row["as_of"])==clock(request.state.as_of)<clock(expires_at),"SNAPSHOT_TIME")
    reasons=[]
    try:
        exposure=ips.aggregate_exposure(snap,remaining_orders(snap),environment="SCENARIO")
        if exposure["state"]!="SCENARIO_EXPOSURE_COMPUTED":raise ValueError("EXPOSURE_BLOCKED")
    except (ValueError,TypeError,KeyError,ArithmeticError):
        exposure={"state":"BLOCKED","reason":"FILL_FX_OR_EXPOSURE_INCOMPLETE"}
    if exposure["state"]=="BLOCKED":
        status="REQUIRE_MORE_INFORMATION";reasons.append(exposure["reason"]);base=None
    else:
        # Risk engine consumes gross candidate weight including pending buys.
        gross=Decimal(exposure["asset_gross_bps"].get(request.candidate.asset_id,"0"))/100
        try:
            require(gross<=100,"GROSS_EXPOSURE")
            base=asdict(create_risk_opinion(replace(request,state=replace(request.state,current_asset_weight_pct=float(gross)))))
            status=base["status"];reasons.extend(base["reasons"])
            if exposure["breaches"]:status="VETO";reasons.append("GROSS_EXPOSURE_LIMIT")
        except (ValueError,TypeError,KeyError,ArithmeticError):
            base=None;status="REQUIRE_MORE_INFORMATION";reasons.append("RISK_INPUT_INVALID")
    result={"schema":"quantrade_risk_opinion_v1","case_id":case_id,"environment":"SCENARIO","snapshot_id":snapshot_id,
            "status":status,"reasons":reasons,"expires_at":expires_at,"gross_exposure":exposure,"base_opinion":base,
            "independent_review_verified":False,"policy_activated":False,"order_authorized":False}
    return kernel.add_risk_assessment(case_id,snapshot_id,result,POLICY)
