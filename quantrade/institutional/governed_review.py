"""Governed reference cases in the existing kernel, not actual IPS activation.

Admission, hearing, risk and reviewer evidence are consumed by the ordinary
Committee entry method. A scenario can reach Committee, never Founder authority,
decision plan or execution. Existing legacy experiments retain their scope.
"""
import json
from datetime import date,datetime
from .ic_reference import ReferenceQueue,sha,clock,req,POLICY
from .review_capacity import ReviewCapacity
from quantrade.workbench.session_calendar import annual_reference
SOURCE="QT_GOVERNED_SCENARIO"
def intake(kernel,*,issuer,thesis,event_id,priority,market,session_id,now,environment):
    req(environment=="SCENARIO","POLICY_NOT_ACTIVE")
    day=date.fromisoformat(session_id);at=clock(now)
    session=annual_reference(market,day)
    req(session["state"]=="SCHEDULED","SCHEDULE_UNVERIFIED")
    req(clock(session["open_at"])<=at,"SESSION_NOT_STARTED")
    q=ReferenceQueue(kernel)
    v=q.intake(issuer=issuer,thesis=thesis,event_id=event_id,priority=priority,market=market,session_id=session_id,now=now,environment=environment)
    fp=v["fingerprint"]
    if v.get("original_state",v["state"])!="ADMITTED":return {**v,"case_id":None}
    # Stable event ID: interruption after queue commit does not consume another slot.
    ident="GOV-"+fp
    existing=kernel.conn.execute("SELECT case_id FROM cases WHERE trigger_event_id=?",(ident,)).fetchone()
    if existing:return {**v,"case_id":existing[0]}
    try:
        result=kernel.ingest_event("MATERIAL_REVIEW_REQUIRED",SOURCE,issuer,{"fingerprint":fp,"environment":"SCENARIO","policy_sha":POLICY},event_id=ident)
    except __import__("sqlite3").IntegrityError:
        existing=kernel.conn.execute("SELECT case_id FROM cases WHERE trigger_event_id=?",(ident,)).fetchone()
        if not existing:raise
        result={"case_id":existing[0]}
    return {**v,"case_id":result["case_id"]}
def is_governed(kernel,cid):
    row=kernel.conn.execute("SELECT e.source FROM cases c JOIN events e ON e.event_id=c.trigger_event_id WHERE c.case_id=?",(cid,)).fetchone()
    return bool(row and row[0]==SOURCE)
def artifact_version(kernel,cid):
    # Bind complete durable rows, not just the most recent identifier.
    tables=("evidence","portfolio_snapshots","risk_assessments","institutional_positions","challenges")
    data={table:[dict(x) for x in kernel.conn.execute(f"SELECT * FROM {table} WHERE case_id=? ORDER BY rowid",(cid,))] for table in tables}
    return sha(data)
def check(kernel,cid,plan,now,*,record=True):
    """Called within the same write transaction as the canonical transition."""
    k=kernel;db=k.conn;at=clock(now)
    req(isinstance(plan,dict) and set(plan)=={"case_id","environment","policy_sha","artifact_sha","risk_assessment_id","review_level","expires_at","plan_version","execution"},"PLAN_REQUIRED")
    req(plan["case_id"]==cid and plan["environment"]=="SCENARIO" and plan["policy_sha"]==POLICY,"PLAN_SCOPE")
    req(type(plan["review_level"]) is int and plan["review_level"] in (2,3) and isinstance(plan["plan_version"],str) and bool(plan["plan_version"]),"REVIEW_LEVEL")
    req(at<clock(plan["expires_at"]),"PLAN_EXPIRED")
    req(plan["artifact_sha"]==artifact_version(k,cid),"ARTIFACT_VERSION_CHANGED")
    event=db.execute("SELECT e.payload,c.version FROM cases c JOIN events e ON e.event_id=c.trigger_event_id WHERE c.case_id=?",(cid,)).fetchone()
    payload=json.loads(event[0]);fp=payload["fingerprint"]
    req(payload["policy_sha"]==POLICY and payload["environment"]=="SCENARIO","EVENT_SCOPE")
    q=db.execute("SELECT * FROM ic_reference_intake WHERE fingerprint=?",(fp,)).fetchone()
    req(q is not None and q["state"]=="ADMITTED","ADMISSION_REQUIRED")
    session=annual_reference(q["market"],date.fromisoformat(q["session_id"]))
    # This reference path permits only the declared session, not future invented coverage.
    req(session["state"]=="SCHEDULED" and clock(session["open_at"])<=at<clock(session["close_at"]),"SESSION_EXPIRED_OR_UNKNOWN")
    req(clock(plan["expires_at"])<=clock(session["close_at"]),"PLAN_EXPIRY_OUTSIDE_SESSION")
    ready=k.committee_readiness(cid)
    req(ready["ready"] and not ready["unresolved_challenge_ids"],"ARTIFACT_OR_CHALLENGE_BLOCK")
    req(ready["artifacts"]["risk_assessment_id"]==plan["risk_assessment_id"],"RISK_VERSION")
    risk=db.execute("SELECT * FROM risk_assessments WHERE assessment_id=?",(plan["risk_assessment_id"],)).fetchone()
    result=json.loads(risk["result"])
    req(risk["policy_version"]==POLICY and result["schema"]=="quantrade_risk_opinion_v1" and result["status"] in ("PASS","PASS_WITH_LIMITS"),"RISK_CLEARANCE_REQUIRED")
    req(result.get("environment")=="SCENARIO" and result.get("snapshot_id")==risk["snapshot_id"] and at<clock(result["expires_at"]),"RISK_SCOPE_OR_EXPIRY")
    exposure=result.get("gross_exposure") or {}; base=result.get("base_opinion") or {}
    req(exposure.get("state")=="SCENARIO_EXPOSURE_COMPUTED" and exposure.get("breaches")==[] and base.get("status")==result["status"] and base.get("case_id")==cid and base.get("state",{}).get("snapshot_id")==risk["snapshot_id"] and base.get("authority",{}).get("execution_authorized") is False and result.get("policy_activated") is False and result.get("order_authorized") is False,"COMPUTED_RISK_REQUIRED")
    k._assert_no_risk_veto(cid)
    from .governed_plan import validate
    snapshot=db.execute("SELECT snapshot FROM portfolio_snapshots WHERE snapshot_id=? AND case_id=?",(risk["snapshot_id"],cid)).fetchone()
    req(snapshot is not None,"SNAPSHOT_REQUIRED")
    limits=validate(plan,result,json.loads(snapshot[0]))
    v=sha(plan)
    h=db.execute("SELECT evidence_sha,at FROM ic_reference_hearing WHERE fingerprint=? ORDER BY number DESC LIMIT 1",(fp,)).fetchone()
    req(h is not None and h[0]==v and clock(h[1])<=at,"HEARING_VERSION")
    review=ReviewCapacity(k,initialize=False).check(case_id=cid,version_sha=v,level=plan["review_level"],now=now,environment="SCENARIO",scope="risk")
    req(review["state"]=="SCENARIO_REVIEW_COVERAGE","REVIEW_UNAVAILABLE")
    if record:k._ledger("Case",cid,"GOVERNED_COMMITTEE_CHECKED",{"case_version":event["version"],"plan":plan,"plan_sha":v,"execution_limits":limits,"reference_only":True,"independent_review_verified":False,"order_authorized":False})
    return ready
