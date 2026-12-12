"""Scenario execution-plan validation in the canonical committee gate.
No broker orders, canonical Founder decisions or policy activation.
"""
import hashlib,hmac,json,re
from decimal import Decimal,localcontext,Context
from pathlib import Path
from .ic_reference import sha,clock,req,POLICY
def n(x):
    req(isinstance(x,str) and re.fullmatch(r"\d{1,20}(\.\d{1,12})?",x),"EXACT_DECIMAL")
    return Decimal(x)
def policy():
    raw=(Path(__file__).resolve().parents[2]/"governance/ips/QT_IPS_V0_2.reference.json").read_bytes()
    req(hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()=="0edc8f5d7686bd0e1d97bb503547907a84fd5369","POLICY_HASH")
    p=json.loads(raw);req(not p["policy"]["runtime_activation_authorized"] and not p["execution"]["live_order_enabled"],"POLICY_SCOPE");return p
def validate(plan,risk,snapshot):
    """All tranches reserved together; no pending sell relief.
    Stress inputs are explicit scenario assumptions, not verified actual risk.
    """
    with localcontext(Context(prec=60)):
        p=policy();base=risk["base_opinion"];ex=risk["gross_exposure"]
        order=plan["execution"]
        req(set(order)=={"asset","currency","tranches","unit_limit","max_fee_krw","fx_adverse_bps","liquidity_units_per_day","max_exit_days","aggregate_headroom_bps","stress_evidence_sha"},"EXECUTION_FIELDS")
        asset=order["asset"];req(asset==base["candidate"]["asset_id"],"ASSET_BINDING")
        stress=snapshot["execution_inputs"]
        req(set(stress)=={"asset","currency","unit_limit","fx_adverse_bps","liquidity_units_per_day","max_exit_days","aggregate_headroom_bps","stress_evidence_sha"} and all(order[k]==stress[k] for k in stress),"STRESS_INPUT_BINDING")
        req(re.fullmatch(r"[a-f0-9]{64}",order["stress_evidence_sha"]),"STRESS_EVIDENCE")
        rows=[x for x in snapshot["holdings"]+snapshot["orders"] if x["asset"]==asset]
        req(rows,"CLASSIFICATION_MISSING");row=rows[0];cat=row["category"]
        req(cat in ("normal","speculative"),"CORE_QUALIFICATION_REQUIRED")
        c=p["position"][cat];nav=n(snapshot["nav_krw"]);req(nav>0,"NAV")
        gross=Decimal(ex["asset_gross_bps"][asset]);currency=order["currency"]
        req(currency in ("KRW","USD"),"CURRENCY")
        fx=n(snapshot["fx_usd_krw"]) if currency=="USD" else Decimal(1)
        if currency=="USD":req(clock(snapshot["fx_as_of"])==clock(snapshot["as_of"]) and fx>0,"FX_MISSING")
        adverse=order["fx_adverse_bps"];req(type(adverse) is int and 0<=adverse<=10000 and (currency=="USD" or adverse==0),"FX_STRESS")
        unit=n(order["unit_limit"])*fx;req(unit>0,"UNIT")
        fee=n(order["max_fee_krw"]);tr=order["tranches"]
        req(isinstance(tr,list) and 1<=len(tr)<=3,"TRANCHES")
        ids=set();qty=0;known={x["order_id"] for x in snapshot["orders"]}
        for x in tr:
            req(set(x)=={"id","units"} and isinstance(x["id"],str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",x["id"]) and x["id"] not in ids|known and type(x["units"]) is int and 0<x["units"]<=1000000,"DUPLICATE_OR_INVALID_TRANCHE")
            ids.add(x["id"]);qty+=x["units"]
        cost=qty*unit;stress_cost=cost*(1+Decimal(adverse)/10000)+fee
        # Enforce candidate split percentages on whole units using largest-remainder allocation.
        pct=next(x["percent"] for x in p["entry_tranches"] if cost>=x["min_krw"] and (x["max_exclusive_krw"] is None or cost<x["max_exclusive_krw"]))
        exact=[Decimal(qty)*v/100 for v in pct];lots=[int(v) for v in exact]
        for i in sorted(range(len(lots)),key=lambda i:(-(exact[i]-lots[i]),i))[:qty-sum(lots)]:lots[i]+=1
        req([x["units"] for x in tr]==[v for v in lots if v],"TRANCHE_POLICY")
        proposed=stress_cost*10000/nav
        base_limit=Decimal(str(base["limits"]["risk_position_ceiling_pct"]))*100
        loss=max(Decimal(c["stress_floor_bps"]),-Decimal(str(base["candidate"]["worst_case_return_pct"]))*100)
        # Worst joint local/FX loss for long USD exposure, with explicit adverse FX.
        loss=loss+Decimal(adverse)*(1-loss/10000)
        req((gross+proposed)*loss/10000<=c["case_loss_budget_bps"],"CASE_LOSS_BUDGET")
        req(gross+proposed<=c["category_cap_bps"] and proposed<=base_limit,"CONDITIONAL_LIMIT")
        head=order["aggregate_headroom_bps"];req(type(head) is int and 0<=head<=10000 and proposed<=head,"AGGREGATE_HEADROOM")
        req(stress_cost<=Decimal(ex["cash_after_pending_krw"]),"CASH_LIMIT")
        for q in row["lookthrough"]:
            for dim,names in (("issuer",[q["issuer"]]),("sector",[q["sector"]]),("theme",q["themes"])):
                for name in names:
                    req(Decimal(ex["exposures_bps"][dim][name])+proposed*q["weight_bps"]/10000<=p["exposure_bps"][dim],"LOOKTHROUGH_LIMIT")
        if cat=="speculative":req(Decimal(ex["bucket_bps"]["speculative_total"])+proposed<=p["exposure_bps"]["speculative_total"],"SPECULATIVE_LIMIT")
        if row["kind"]=="ETF":req(Decimal(ex["bucket_bps"]["broad_diversified_etf"])+proposed<=p["exposure_bps"]["broad_diversified_etf"],"ETF_LIMIT")
        liquidity=n(order["liquidity_units_per_day"]);days=n(order["max_exit_days"]);req(liquidity>0 and days>0,"LIQUIDITY_MISSING")
        req((gross*nav/10000/unit+qty)/liquidity<=days and days<=Decimal(str(base["policy"]["max_exit_days"])),"LIQUIDITY_LIMIT")
        return {"quantity":qty,"notional_krw":str(cost),"reserved_krw":str(stress_cost),"loss_bps":str((gross+proposed)*loss/10000),"plan_sha":sha(plan),"order_authorized":False}
def fixture_approval(plan,*,issued_at,expires_at,key):
    req(plan["environment"]=="SCENARIO" and isinstance(key,bytes) and len(key)>=32,"FIXTURE_ONLY")
    req(clock(issued_at)<clock(expires_at)<=clock(plan["expires_at"]),"APPROVAL_EXPIRY")
    obj={"schema":"QT_FIXTURE_APPROVAL_V1","actor":"FIXTURE_NOT_FOUNDER","plan_sha":sha(plan),"issued_at":issued_at,"expires_at":expires_at,"environment":"SCENARIO","order_authorized":False}
    return {**obj,"mac":hmac.new(key,sha(obj).encode(),hashlib.sha256).hexdigest()}
def verify_approval(kernel,cid,plan,approval,*,now,key):
    from .governed_review import artifact_version,is_governed,check
    req(is_governed(kernel,cid) and kernel.get_case(cid)["status"]=="COMMITTEE","CASE_STATE")
    req(set(approval)=={"schema","actor","plan_sha","issued_at","expires_at","environment","order_authorized","mac"},"APPROVAL_FIELDS")
    req(approval["schema"]=="QT_FIXTURE_APPROVAL_V1" and approval["actor"]=="FIXTURE_NOT_FOUNDER" and approval["environment"]=="SCENARIO" and approval["order_authorized"] is False,"FIXTURE_ONLY")
    req(clock(approval["issued_at"])<=clock(now)<clock(approval["expires_at"])<=clock(plan["expires_at"]),"APPROVAL_EXPIRED")
    req(approval["plan_sha"]==sha(plan) and plan["artifact_sha"]==artifact_version(kernel,cid),"APPROVAL_PLAN_CHANGED")
    req(hmac.compare_digest(approval["mac"],fixture_approval(plan,issued_at=approval["issued_at"],expires_at=approval["expires_at"],key=key)["mac"]),"APPROVAL_SIGNATURE")
    with kernel.conn:
        kernel.conn.execute("BEGIN IMMEDIATE")
        req(kernel.get_case(cid)["status"]=="COMMITTEE","CASE_STATE")
        rows=kernel.conn.execute("SELECT payload FROM ledger_events WHERE aggregate_id=? AND event_type='GOVERNED_COMMITTEE_CHECKED' ORDER BY ledger_id DESC LIMIT 1",(cid,)).fetchone()
        req(rows and json.loads(rows[0])["plan_sha"]==sha(plan),"COMMITTEE_PLAN_CHANGED")
        check(kernel,cid,plan,now,record=False)
        digest=sha(approval)
        prior=kernel.conn.execute("SELECT 1 FROM ledger_events WHERE aggregate_id=? AND event_type='FIXTURE_APPROVAL_VALIDATED' AND json_extract(payload,'$.approval_sha')=?",(cid,digest)).fetchone()
        if not prior:kernel._ledger("Case",cid,"FIXTURE_APPROVAL_VALIDATED",{"approval_sha":digest,"plan_sha":sha(plan),"order_authorized":False})
    return {"state":"SCENARIO_APPROVAL_VALIDATED","duplicate":bool(prior),"actual_founder_approval":False,"order_authorized":False}
