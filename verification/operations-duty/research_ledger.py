"""Bounded SCENARIO research trial records on existing research admission contract.
An interrupted reservation consumes budget; never silently retry or adopt.
"""
import json,sqlite3
from datetime import datetime,timedelta
import research_admission as admission
import duty as core
from zoneinfo import ZoneInfo
SCHEMA="""CREATE TABLE IF NOT EXISTS research_reference_plans(
 id TEXT PRIMARY KEY,sha TEXT UNIQUE NOT NULL,body TEXT NOT NULL,slot TEXT NOT NULL,
 deadline TEXT NOT NULL,state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_reference_trials(
 plan_id TEXT NOT NULL REFERENCES research_reference_plans(id),id TEXT NOT NULL,
 reserved_seconds INTEGER NOT NULL,state TEXT NOT NULL,elapsed INTEGER,
 evidence_sha TEXT,PRIMARY KEY(plan_id,id));
CREATE TABLE IF NOT EXISTS research_reference_derivatives(
 parent_id TEXT NOT NULL,question_sha TEXT NOT NULL,body TEXT NOT NULL,
 created_at TEXT NOT NULL,state TEXT NOT NULL,PRIMARY KEY(parent_id,question_sha));
CREATE TABLE IF NOT EXISTS research_reference_holdout_uses(
 holdout_ref TEXT PRIMARY KEY,plan_id TEXT NOT NULL,plan_sha TEXT NOT NULL,
 evaluator_sha TEXT NOT NULL,at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS research_reference_events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,plan_id TEXT NOT NULL,event TEXT NOT NULL,
 body TEXT NOT NULL,digest TEXT NOT NULL);
"""
def require(ok,code):admission.require(ok,code)
def stamp(s):
    d=datetime.fromisoformat(s);require(d.utcoffset() is not None,"TIME");return d
def init(db):db.executescript(SCHEMA)
def event(db,p,kind,data):
    body={"event":kind,"plan_id":p,"data":data}
    db.execute("INSERT INTO research_reference_events(plan_id,event,body,digest) VALUES(?,?,?,?)",(p,kind,core.canonical(body),core.digest(body)))
def register(db,ident,plan,slot,*,environment):
    require(environment=="SCENARIO","SCENARIO_ONLY")
    require(slot in ("core","general","small"),"SLOT");cap={"core":1,"general":2,"small":3}[slot]
    sha=admission.freeze(plan);at=stamp(plan["registered_at"])
    end=at+timedelta(days={"R0":1,"R1":3,"R2":14,"R3":30}[plan["level"]])
    if plan["level"]=="R0":
        local=at.astimezone(ZoneInfo("Asia/Seoul"));end=(local+timedelta(days=1)).replace(hour=0,minute=0,second=0,microsecond=0)
    with db:
        db.execute("BEGIN IMMEDIATE")
        require(db.execute("SELECT count(*) FROM research_reference_plans WHERE slot=? AND state='ACTIVE'",(slot,)).fetchone()[0]<cap,"SLOT_CAPACITY")
        db.execute("INSERT INTO research_reference_plans VALUES(?,?,?,?,?,'ACTIVE')",(ident,sha,core.canonical(plan),slot,end.isoformat()))
        event(db,ident,"REGISTERED",{"sha":sha,"deadline":end.isoformat()})
    return sha
def reserve(db,ident,trial,seconds,now):
    require(type(seconds) is int and seconds>0,"RESERVATION")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT sha,body,deadline,state FROM research_reference_plans WHERE id=?",(ident,)).fetchone()
        require(row and row[3]=="ACTIVE" and stamp(now)<stamp(row[2]),"PLAN_NOT_ACTIVE_OR_EXPIRED")
        plan=json.loads(row[1]);require(admission.freeze(plan)==row[0] and stamp(plan["registered_at"])<=stamp(now),"PLAN_INTEGRITY_OR_TIME")
        n,total=db.execute("SELECT count(*),coalesce(sum(reserved_seconds),0) FROM research_reference_trials WHERE plan_id=?",(ident,)).fetchone()
        require(n<plan["max_trials"] and total+seconds<=plan["max_seconds"],"BUDGET_EXHAUSTED")
        db.execute("INSERT INTO research_reference_trials VALUES(?,?,?,'RESERVED',NULL,NULL)",(ident,trial,seconds))
        event(db,ident,"TRIAL_RESERVED",{"trial":trial,"seconds":seconds})
def finish(db,ident,trial,state,elapsed,evidence_sha):
    import re
    require(state in ("FAILED","ABORTED","COMPLETED") and type(elapsed) is int and elapsed>=0 and isinstance(evidence_sha,str) and re.fullmatch(r"[a-f0-9]{64}",evidence_sha),"TRIAL_RESULT")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT reserved_seconds,state FROM research_reference_trials WHERE plan_id=? AND id=?",(ident,trial)).fetchone()
        require(row and row[1]=="RESERVED","TRIAL_NOT_RESERVED")
        # Preserve overrun as failure rather than losing the attempt.
        if elapsed>row[0]:state="FAILED"
        db.execute("UPDATE research_reference_trials SET state=?,elapsed=?,evidence_sha=? WHERE plan_id=? AND id=?",(state,elapsed,evidence_sha,ident,trial))
        event(db,ident,"TRIAL_FINISHED",{"trial":trial,"state":state,"elapsed":elapsed,"evidence_sha":evidence_sha})
        if elapsed>row[0]:db.execute("UPDATE research_reference_plans SET state='BLOCKED' WHERE id=?",(ident,))
def block(db,ident,reason):
    require(isinstance(reason,str) and 0<len(reason)<=120,"REASON")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("UPDATE research_reference_plans SET state='BLOCKED' WHERE id=? AND state='ACTIVE'",(ident,))
        require(row.rowcount==1,"PLAN_STATE")
        event(db,ident,"BLOCKED",{"reason":reason})
def status(db,ident):
    p=db.execute("SELECT sha,state,deadline FROM research_reference_plans WHERE id=?",(ident,)).fetchone()
    require(p is not None,"PLAN_MISSING")
    trials={s:n for s,n in db.execute("SELECT state,count(*) FROM research_reference_trials WHERE plan_id=? GROUP BY state",(ident,))}
    return {"state":p[1],"plan_sha":p[0],"deadline":p[2],"trial_states":trials,"unattended_authorized":False,"adopted":False}

def derive(db,ident,candidate,now):
    require(isinstance(candidate,dict) and set(candidate)=={"question","rationale","inputs","priority"},"DERIVATIVE_FIELDS")
    require(all(isinstance(candidate[k],str) and 0<len(candidate[k].strip())<=2000 for k in ("question","rationale","inputs")) and type(candidate["priority"]) is int and candidate["priority"] in range(4),"DERIVATIVE_VALUE")
    sha=core.digest({"question":" ".join(candidate["question"].split()).casefold()})
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT sha,body,deadline,state FROM research_reference_plans WHERE id=?",(ident,)).fetchone()
        require(row and row[3]=="ACTIVE" and stamp(now)<stamp(row[2]),"PLAN_NOT_ACTIVE_OR_EXPIRED")
        plan=json.loads(row[1]);require(admission.freeze(plan)==row[0] and stamp(plan["registered_at"])<=stamp(now),"PLAN_INTEGRITY_OR_TIME")
        old=db.execute("SELECT body FROM research_reference_derivatives WHERE parent_id=? AND question_sha=?",(ident,sha)).fetchone()
        if old:
            require(old[0]==core.canonical(candidate),"DERIVATIVE_CONFLICT");return sha
        require(db.execute("SELECT count(*) FROM research_reference_derivatives WHERE parent_id=?",(ident,)).fetchone()[0]<plan["max_derivatives"],"DERIVATIVE_LIMIT")
        db.execute("INSERT INTO research_reference_derivatives VALUES(?,?,?,?,'CANDIDATE')",(ident,sha,core.canonical(candidate),now))
        event(db,ident,"DERIVATIVE_CANDIDATE",{"question_sha":sha})
    return sha
def expire(db,now):
    at=stamp(now);expired=[]
    with db:
        db.execute("BEGIN IMMEDIATE")
        for ident,end in db.execute("SELECT id,deadline FROM research_reference_plans WHERE state='ACTIVE'").fetchall():
            if at>=stamp(end):
                db.execute("UPDATE research_reference_plans SET state='REVIEW_REQUIRED' WHERE id=?",(ident,))
                event(db,ident,"DEADLINE_REVIEW_REQUIRED",{"at":now});expired.append(ident)
    return expired
def reserve_holdout(db,ident,*,plan_sha,evaluator_sha,holdout_ref,now,environment):
    """Only reserve a synthetic single-use token. Does not read holdout or certify evaluator."""
    require(environment=="SCENARIO","REAL_EVALUATOR_AUTHORITY_UNAVAILABLE")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT sha,body,deadline,state FROM research_reference_plans WHERE id=?",(ident,)).fetchone()
        require(row and row[3]=="ACTIVE" and stamp(now)<stamp(row[2]),"PLAN_NOT_ACTIVE_OR_EXPIRED")
        plan=json.loads(row[1]);require(admission.freeze(plan)==row[0]==plan_sha and plan["evaluator_sha"]==evaluator_sha and plan["holdout_ref"]==holdout_ref,"FROZEN_PLAN_MISMATCH")
        require(stamp(plan["registered_at"])<=stamp(now),"PLAN_TIME")
        require(db.execute("SELECT count(*) FROM research_reference_trials WHERE plan_id=? AND state='COMPLETED'",(ident,)).fetchone()[0]>0,"NO_COMPLETED_TRIAL")
        require(db.execute("SELECT count(*) FROM research_reference_trials WHERE plan_id=? AND state='RESERVED'",(ident,)).fetchone()[0]==0,"TRIAL_UNSETTLED")
        db.execute("INSERT INTO research_reference_holdout_uses VALUES(?,?,?,?,?)",(holdout_ref,ident,plan_sha,evaluator_sha,now))
        db.execute("UPDATE research_reference_plans SET state='EVALUATOR_REVIEW_REQUIRED' WHERE id=?",(ident,))
        event(db,ident,"FIXTURE_HOLDOUT_RESERVED_ONCE",{"holdout_ref":holdout_ref,"evaluator_sha":evaluator_sha})
    return {"state":"SCENARIO_HOLDOUT_RESERVED","actual_access_authorized":False,"unattended_authorized":False}

def finalize_reference(db,ident,manifest,*,now,sample_count,complexity,evidence_sha,environment):
    """Existing admission evaluator consumes immutable trial/holdout reservations.
    No adoption or actual independent evaluation is inferred.
    """
    import re
    require(environment=="SCENARIO" and re.fullmatch(r"[0-9a-f]{64}",evidence_sha or ""),"REFERENCE_ONLY")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT sha,body,deadline,state FROM research_reference_plans WHERE id=?",(ident,)).fetchone()
        require(row and row[3]=="EVALUATOR_REVIEW_REQUIRED","HOLDOUT_RESERVATION_REQUIRED")
        plan=json.loads(row[1]);require(admission.freeze(plan)==row[0] and stamp(plan["registered_at"])<=stamp(now)<stamp(row[2]),"PLAN_CHANGED_OR_EXPIRED")
        hold=db.execute("SELECT plan_sha,evaluator_sha,at FROM research_reference_holdout_uses WHERE plan_id=?",(ident,)).fetchone()
        require(hold and hold[0]==row[0] and hold[1]==plan["evaluator_sha"]==admission.sha(manifest) and stamp(hold[2])<=stamp(now),"EVALUATOR_VERSION")
        require(type(sample_count) is int and sample_count>=0 and type(complexity) is int and complexity>=0,"MEASUREMENT")
        trials=[{"id":x[0],"state":x[1],"seconds":x[2]} for x in db.execute("SELECT id,state,elapsed FROM research_reference_trials WHERE plan_id=?",(ident,))]
        result=admission.evaluate(plan,row[0],trials,manifest,sample_count=sample_count,complexity=complexity)
        db.execute("UPDATE research_reference_plans SET state=? WHERE id=?",(result["state"],ident))
        event(db,ident,"REFERENCE_EVALUATION_RECORDED",{"evidence_sha":evidence_sha,"evaluator_sha":hold[1],"result":result})
    return result

def projection(db,now):
    """Only bounded scenario status, no hypotheses, hidden checks or holdout paths."""
    plans=[]
    for ident,sha,body,deadline,state in db.execute("SELECT id,sha,body,deadline,state FROM research_reference_plans ORDER BY id LIMIT 101"):
        import re
        require(len(plans)<100 and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",ident) and admission.freeze(json.loads(body))==sha,"RESEARCH_PROJECTION")
        require(stamp(json.loads(body)["registered_at"])<=stamp(now),"RESEARCH_TIME")
        trials={s:n for s,n in db.execute("SELECT state,count(*) FROM research_reference_trials WHERE plan_id=? GROUP BY state",(ident,))}
        derivatives=db.execute("SELECT count(*) FROM research_reference_derivatives WHERE parent_id=?",(ident,)).fetchone()[0]
        plans.append({"id":ident,"state":state,"deadline":deadline,"trials":trials,"derivative_count":derivatives,"adopted":False})
    return plans

def record_scenario_review(db, ident, trial, review):
    """Bind one simulated case to an already completed research trial.

    Single writer transaction, same event table. No adoption, holdout or execution.
    A duplicate requires the exact original plan, result, finish event and review.
    """
    import re
    from decimal import Decimal
    hashes = {"plan_sha", "episode_sha", "accounting_sha", "benchmark_sha", "learning_sha"}
    amounts = {"investment_pnl_krw", "net_flows_krw", "fees_usd", "net_return_fraction",
               "benchmark_return_fraction", "excess_fraction"}
    fields = hashes | amounts | {"environment", "case_id", "price_forecast_error_pp",
                                  "execution_authorized", "decision_authorized"}
    require(isinstance(review, dict) and set(review) == fields and review["environment"] == "SCENARIO"
            and review["case_id"] == trial and review["execution_authorized"] is False
            and review["decision_authorized"] is False, "REVIEW_SCOPE")
    require(all(isinstance(review[k], str) and re.fullmatch("[0-9a-f]{64}", review[k]) for k in hashes),
            "REVIEW_DIGEST")
    require(all(isinstance(review[k], str) and re.fullmatch(r"-?[0-9]{1,24}(\.[0-9]{1,24})?", review[k])
                for k in amounts) and type(review["price_forecast_error_pp"]) in (float,int), "REVIEW_AMOUNT")
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec = 80
        require(Decimal(review["fees_usd"]) >= 0 and
                Decimal(review["net_return_fraction"]) - Decimal(review["benchmark_return_fraction"])
                == Decimal(review["excess_fraction"]), "REVIEW_ARITHMETIC")
    digest = core.digest(review)
    data = {"trial":trial, "evidence_sha":digest, "review":review}
    kind = "SCENARIO_REVIEW"
    receipt = core.digest({"event":kind, "plan_id":ident, "data":data})
    with db:
        db.execute("BEGIN IMMEDIATE")
        plan = db.execute("SELECT body,sha FROM research_reference_plans WHERE id=?", (ident,)).fetchone()
        require(plan is not None, "REVIEW_PLAN_MISSING")
        frozen = json.loads(plan[0])
        require(frozen.get("case_id") == trial and admission.freeze(frozen) == plan[1] == review["plan_sha"],
                "REVIEW_PLAN_MISMATCH")
        row = db.execute("SELECT state,elapsed,evidence_sha FROM research_reference_trials "
                         "WHERE plan_id=? AND id=?", (ident,trial)).fetchone()
        require(row and row[0] == "COMPLETED" and row[2] == digest, "REVIEW_EVIDENCE_MISMATCH")
        finished = seen = False
        for name, body, recorded in db.execute("SELECT event,body,digest FROM research_reference_events "
                                              "WHERE plan_id=? ORDER BY seq", (ident,)):
            obj = json.loads(body)
            require(core.canonical(obj) == body and core.digest(obj) == recorded and obj["event"] == name
                    and obj["plan_id"] == ident, "REVIEW_LEDGER_INTEGRITY")
            item = obj["data"]
            if item.get("trial") != trial:
                continue
            if name == "TRIAL_FINISHED":
                require(not finished and item == dict(trial=trial, state="COMPLETED", elapsed=row[1],
                                                       evidence_sha=digest), "REVIEW_FINISH_MISMATCH")
                finished = True
            if name == kind:
                require(finished and not seen and recorded == receipt, "REVIEW_CONFLICT")
                seen = True
        require(finished, "REVIEW_FINISH_MISSING")
        if not seen:
            event(db, ident, kind, data)
    return receipt
