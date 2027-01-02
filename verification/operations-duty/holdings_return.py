"""Attach observed Holdings stages to existing audit defect event chain.
Fixture only. A remote status string is not acceptance or effectiveness.
"""
import json
import defect_reference as d
import duty as core
from quantrade.institutional.holdings_hq_projection import outcome
def record(db,ident,feed,projection,*,proposal_id,at,environment,canonical=None):
    d.require(environment=="SCENARIO","ACTUAL_AUTHORITY_NOT_CONNECTED")
    v=outcome(feed,projection,proposal_id=proposal_id)
    d.require(v["state"]=="OUTCOME_CONTRACT_CHECKED","OUTCOME_UNVERIFIED")
    p=next(x for x in feed["proposals"] if x["proposal_id"]==proposal_id)
    remote=next(x for x in projection["proposals"] if x["external_proposal_id"]==proposal_id)
    # Canonical in-process fixture witness comes from actual Holdings objects,
    # never solely the HTTP receipt or private outcome projection.
    state="HQ_PROPOSAL_RECEIPT_REPORTED"
    work=[]
    if remote["initiative_id"]:state="INITIATIVE_REPORTED"
    if canonical is not None:
        d.require(canonical["receipt_id"]==v["receipt_id"] and canonical["lab_proposal_id"]==v["lab_proposal_id"] and canonical["initiative_id"]==remote["initiative_id"],"CANONICAL_BINDING")
        work=canonical["work"]
        d.require(isinstance(work,list) and len(work)==v["work_count"] and len({x["mission_id"] for x in work})==len(work),"WORK_SET")
        d.require({x["mission_id"] for x in work}=={x["mission_id"] for x in remote["work"]},"MISSION_BINDING")
        for x in work:
            d.require(set(x)=={"mission_id","owner","work_ids","artifact_ids","reviewed","completed"} and isinstance(x["owner"],str) and x["owner"] and type(x["reviewed"]) is bool and type(x["completed"]) is bool,"WORK_WITNESS")
            d.require(not x["completed"] or (x["work_ids"] and x["artifact_ids"]),"COMPLETION_EVIDENCE")
        if work and all(x["work_ids"] for x in work):state="ASSIGNED_WORK_WITNESSED_SCENARIO"
        if state=="ASSIGNED_WORK_WITNESSED_SCENARIO" and all(x["artifact_ids"] for x in work):state="ARTIFACTS_WITNESSED_SCENARIO"
        if remote["outcome"]=="INITIATIVE_COMPLETED" and work and all(x["completed"] and x["reviewed"] and x["artifact_ids"] for x in work):
            state="CANONICAL_WORK_COMPLETED_SCENARIO"
    event={"proposal_id":proposal_id,"receipt_id":v["receipt_id"],"proposal_sha":core.digest(p),"outcome_sha":v["outcome_sha"],"state":state,"work_witness_sha":core.digest(work),"effectiveness_verified":False,"actual_work_accepted":False}
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT scope,state FROM audit_defect_reference WHERE id=?",(ident,)).fetchone()
        d.require(row and row[1]!="CLOSED_SCENARIO" and row[0]==p["evidence"]["incident_scope"],"DEFECT_BINDING")
        found=db.execute("SELECT body FROM audit_defect_events WHERE id=? AND event='DISCOVERED' ORDER BY seq LIMIT 1",(ident,)).fetchone()
        d.require(found and json.loads(found[0])["data"]["evidence_sha"]==p["evidence"]["evidence_sha"],"DEFECT_EVIDENCE")
        for old in db.execute("SELECT body,digest FROM audit_defect_events WHERE id=? AND event='HOLDINGS_OUTCOME_REFERENCE' ORDER BY seq",(ident,)):
            b=json.loads(old[0]);d.require(core.digest(b)==old[1],"EVENT_INTEGRITY")
            if b["data"]==event:return event
        d.add(db,ident,"HOLDINGS_OUTCOME_REFERENCE",at,event)
    return event
