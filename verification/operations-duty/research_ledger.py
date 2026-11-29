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
