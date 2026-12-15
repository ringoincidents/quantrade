"""Inactive QT-IC reference queue and exact-plan evidence diagnostics.
Stores admissions in existing InstitutionalKernel SQLite and audit chain.
Does not create actual cases, approve plans or replace Holdings authority.
"""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import hashlib,json,re
KST=ZoneInfo("Asia/Seoul")
POLICY="0edc8f5d7686bd0e1d97bb503547907a84fd5369"
def req(ok,reason):
    if not ok:raise ValueError(reason)
def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def token(x):
    req(isinstance(x,str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}",x),"IDENTIFIER");return x
def clock(s):
    d=datetime.fromisoformat(s);req(d.utcoffset() is not None,"CLOCK");return d.astimezone(timezone.utc)
SCHEMA="""CREATE TABLE IF NOT EXISTS ic_reference_intake(
 fingerprint TEXT PRIMARY KEY,issuer TEXT NOT NULL,thesis TEXT NOT NULL,event_id TEXT NOT NULL,
 priority INTEGER NOT NULL,kst_day TEXT NOT NULL,at TEXT NOT NULL,market TEXT NOT NULL,
 session_id TEXT NOT NULL,state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ic_reference_hearing(
 fingerprint TEXT NOT NULL REFERENCES ic_reference_intake(fingerprint),
 number INTEGER NOT NULL,at TEXT NOT NULL,evidence_sha TEXT NOT NULL,reason TEXT NOT NULL,
 PRIMARY KEY(fingerprint,number),UNIQUE(fingerprint,evidence_sha));
"""
SCHEMA += """CREATE TABLE IF NOT EXISTS ic_exercise_urgency(
 fingerprint TEXT PRIMARY KEY, priority INTEGER NOT NULL, last_at TEXT NOT NULL);
"""
class ReferenceQueue:
    def __init__(self,kernel):
        self.k=kernel;self.db=kernel.conn;self.db.executescript(SCHEMA)
    def intake(self,*,issuer,thesis,event_id,priority,market,session_id,now,environment):
        req(environment=="SCENARIO","SCENARIO_ONLY")
        for x in (issuer,thesis,event_id,session_id):token(x)
        req(type(priority) is int and priority in range(4) and market in ("XKRX","XNYS","XNAS"),"PRIORITY_OR_MARKET")
        dt=clock(now);day=dt.astimezone(KST).date().isoformat();at=dt.isoformat()
        fp=sha([issuer,thesis,event_id])
        self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT * FROM ic_reference_intake WHERE fingerprint=?",(fp,)).fetchone()
            if row:
                req(row["market"]==market,"MARKET_CONFLICT")
                prior=self.db.execute("SELECT priority,last_at FROM ic_exercise_urgency WHERE fingerprint=?",(fp,)).fetchone()
                req(dt>=clock(prior[1] if prior else row["at"]),"CLOCK_REGRESSION")
                previous=prior[0] if prior else row["priority"]
                escalated=priority<previous
                self.db.execute("INSERT OR REPLACE INTO ic_exercise_urgency VALUES(?,?,?)",(fp,min(previous,priority),at))
                if escalated:
                    # Preserve original P2 admission accounting; P0/P1 alerts
                    # remain visible, do not resurrect an expired entry plan.
                    self.k._ledger("ICReference",fp,"PRIORITY_ALERT",{"priority":priority,"at":at})
                self.db.commit();return {"fingerprint":fp,"state":"MERGED","original_state":row["state"],"priority_alert":escalated,"order_authorized":False}
            count=self.db.execute("SELECT count(*) FROM ic_reference_intake WHERE priority=2 AND kst_day=? AND state IN ('ADMITTED','EXPIRED')",(day,)).fetchone()[0]
            state="OVERFLOW" if priority==2 and count>=10 else "ADMITTED"
            self.db.execute("INSERT INTO ic_reference_intake VALUES(?,?,?,?,?,?,?,?,?,?)",(fp,issuer,thesis,event_id,priority,day,at,market,session_id,state))
            self.k._ledger("ICReference",fp,"REFERENCE_INTAKE",{"priority":priority,"state":state,"at":at})
            self.db.commit();return {"fingerprint":fp,"state":state,"order_authorized":False}
        except BaseException:self.db.rollback();raise
    def reevaluate(self,fp,*,completed_sessions,source_ref,condition_valid,now):
        # Explicit consecutive exchange-local session evidence supplied by fixture.
        # No guessed holidays; caller's evidence is not independently verified.
        token(source_ref);req(type(condition_valid) is bool,"CONDITION")
        dt=clock(now);self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT * FROM ic_reference_intake WHERE fingerprint=?",(fp,)).fetchone()
            req(row is not None and row["state"]=="OVERFLOW","OVERFLOW_REQUIRED")
            req(isinstance(completed_sessions,list) and len(completed_sessions)==len(set(completed_sessions)) and completed_sessions==sorted(completed_sessions),"SESSION_ORDER")
            from datetime import date
            for s in completed_sessions:req(date.fromisoformat(s)>date.fromisoformat(row["session_id"]) and date.fromisoformat(s)<=dt.astimezone(KST if row["market"]=="XKRX" else ZoneInfo("America/New_York")).date(),"SESSION_RANGE")
            if len(completed_sessions)<5:
                self.db.commit();return "WAIT_SESSIONS"
            state="REVIEW_DUE" if condition_valid else "OVERFLOW_EXPIRED"
            self.db.execute("UPDATE ic_reference_intake SET state=? WHERE fingerprint=?",(state,fp))
            self.k._ledger("ICReference",fp,"OVERFLOW_REEVALUATED",{"state":state,"sessions":completed_sessions,"source":source_ref})
            self.db.commit();return state
        except BaseException:self.db.rollback();raise
    def hear(self,fp,*,now,evidence_sha,resolution,urgent_reduction=False):
        req(re.fullmatch(r"[a-f0-9]{64}",evidence_sha or ""),"EVIDENCE")
        req(isinstance(resolution,str) and 0<len(resolution.strip())<=500,"RESOLUTION_REQUIRED")
        at=clock(now);self.db.execute("BEGIN IMMEDIATE")
        try:
            row=self.db.execute("SELECT * FROM ic_reference_intake WHERE fingerprint=?",(fp,)).fetchone()
            req(row is not None and row["state"]=="ADMITTED","ADMISSION_REQUIRED")
            history=self.db.execute("SELECT * FROM ic_reference_hearing WHERE fingerprint=? ORDER BY number",(fp,)).fetchall()
            req(len(history)<3,"HEARING_CAP")
            req(at>=clock(row["at"]),"CLOCK_REGRESSION")
            if history:
                delta=at-clock(history[-1]["at"])
                req(delta>=timedelta(0),"CLOCK_REGRESSION")
                req(delta>=timedelta(hours=24) or (urgent_reduction is True and row["priority"]==0),"REHEARING_WAIT")
                req(evidence_sha not in {h["evidence_sha"] for h in history},"EVIDENCE_UNCHANGED")
            n=len(history)+1
            self.db.execute("INSERT INTO ic_reference_hearing VALUES(?,?,?,?,?)",(fp,n,at.isoformat(),evidence_sha,resolution))
            self.k._ledger("ICReference",fp,"REFERENCE_HEARING",{"number":n,"evidence_sha":evidence_sha,"urgent_wait_waiver":urgent_reduction is True})
            self.db.commit();return n
        except BaseException:self.db.rollback();raise
def plan_check(plan,clearance,approval,now,*,reviewer_ids=(),required_reviewers=2):
    """Exact content binding and expiry, no actual authority authentication."""
    out={"state":"BLOCKED","order_authorized":False,"independent_review_verified":False}
    try:
        dt=clock(now);req(plan["environment"]=="SCENARIO" and plan["policy_sha"]==POLICY,"POLICY_OR_ENVIRONMENT")
        for k in ("case_id","version"):token(plan[k])
        for k in ("evidence_sha","risk_snapshot_sha"):
            req(isinstance(plan[k],str) and re.fullmatch(r"[a-f0-9]{64}",plan[k]),"DIGEST")
        req(isinstance(reviewer_ids,(tuple,list)),"REVIEWER_LIST")
        for reviewer in reviewer_ids:token(reviewer)
        expires=clock(plan["expires_at"])
        req(clock(plan["created_at"])<=dt<expires,"PLAN_EXPIRED")
        digest=sha(plan)
        for rec in (clearance,approval):
            req(rec["plan_sha"]==digest and rec["policy_sha"]==POLICY and rec["case_id"]==plan["case_id"],"VERSION_BINDING")
            req(clock(plan["created_at"])<=clock(rec["at"])<=dt<clock(rec["expires_at"]),"CLEARANCE_OR_APPROVAL_EXPIRED")
        req(clearance["status"] in ("PASS","PASS_WITH_LIMITS"),"RISK_NOT_PASSED")
        req(approval["state"]=="FIXTURE_APPROVAL" and clock(clearance["at"])<=clock(approval["at"]),"APPROVAL_REQUIRED")
        req(type(plan["units"]) is int and 0<plan["units"]<=clearance["max_units"],"SIZE_LIMIT")
        from decimal import Decimal
        price=Decimal(plan["limit_price"]);cap=Decimal(clearance["max_price"])
        req(price.is_finite() and cap.is_finite() and 0<price<=cap,"PRICE_LIMIT")
        req(type(required_reviewers) is int and required_reviewers in (1,2) and len(set(reviewer_ids))>=required_reviewers,"REVIEW_CAPACITY")
    except (ValueError,TypeError,KeyError,ArithmeticError):return {**out,"reason":"MISSING_EXPIRED_OR_MISMATCHED_EVIDENCE"}
    return {**out,"state":"SCENARIO_BINDING_CHECKED","plan_sha":digest,"reason":"NO_ACTUAL_AUTHORITY"}
