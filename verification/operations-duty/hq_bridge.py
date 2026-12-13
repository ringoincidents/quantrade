"""Public-safe HQ bridge pilot, NOT a production command authority.

Only typed status metadata leaves the local public-reference spool. No data values,
private holdings, raw errors, arbitrary instructions or keys. GitHub identity
proves account, not human/ChatGPT identity. Commands are review proposals only.
"""
import argparse
import json
import os
import re
import time
from datetime import datetime,timezone
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler
import duty as core
import public_duty as public
import command_contract as local

ROOT="https://api.github.com"
PATH="/repos/ringoincidents/quantrade/issues/150/comments"
REPORT_PREFIX="QT-HQ-REPORT-V1 "
COMMAND_PREFIX="QT-HQ-PROPOSAL-V1 "
STATES={"NOT_RUN","READY","RUNNING","COLLECTED","BLOCKED","MISSED","CORRUPT"}
SCHEMA="""
CREATE TABLE IF NOT EXISTS hq_outbox(
 digest TEXT PRIMARY KEY, hour INTEGER UNIQUE NOT NULL, body TEXT NOT NULL,
 state TEXT NOT NULL, comment_id INTEGER, attempted INTEGER);
CREATE TABLE IF NOT EXISTS hq_delivery_events(
 seq INTEGER PRIMARY KEY AUTOINCREMENT,digest TEXT NOT NULL,at INTEGER NOT NULL,
 event TEXT NOT NULL,comment_id INTEGER,actor_id INTEGER);
CREATE TABLE IF NOT EXISTS hq_recovery_receipts(
 digest TEXT PRIMARY KEY,comment_id INTEGER NOT NULL UNIQUE,actor_id INTEGER NOT NULL,
 remote_created INTEGER NOT NULL,checked_at INTEGER NOT NULL,previous_attempt INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hq_continuation(
 digest TEXT PRIMARY KEY, hour INTEGER NOT NULL, attempted INTEGER NOT NULL,
 approval_ref TEXT NOT NULL UNIQUE, approved_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS hq_proposals(
 comment_id INTEGER PRIMARY KEY, actor_id INTEGER NOT NULL, report_digest TEXT NOT NULL,
 sop TEXT NOT NULL, created INTEGER NOT NULL, state TEXT NOT NULL);
"""
def init(db):db.executescript(SCHEMA)
def bounded(n,minimum=0,maximum=2**53-1):
    if type(n) is not int or not minimum<=n<=maximum:raise ValueError("INTEGER")
    return n
def strict_bool(v):
    if type(v) is not bool:raise ValueError("BOOLEAN")
    return v
def project(p):
    if p.get("mode")!="PUBLIC_REFERENCE_PILOT" or p.get("trade_authorized") is not False or p.get("llm_calls")!=0:
        raise ValueError("WRONG_MODE")
    hour=bounded(p["hour"]);created=bounded(p["created_at"],hour,hour+3599)
    if hour%3600:raise ValueError("HOUR_ALIGNMENT")
    jobs=p["jobs"]
    if not isinstance(jobs,list) or len(jobs)!=len(public.PLAN):raise ValueError("SOP_SET")
    out=[];seen=set()
    for j in jobs:
        sop=j["sop"];state=j["latest_state"]
        if sop not in public.PLAN or sop in seen or state not in STATES or j.get("reference_only") is not True:
            raise ValueError("JOB")
        seen.add(sop);due=j["latest_due"]
        if due is not None:bounded(due,0,created)
        last=j["last_success"]
        last_due=None
        if last is not None:
            if last.get("historical_only") is not True:raise ValueError("NOT_REFERENCE")
            last_due=bounded(last["due"],0,created)
        out.append({"sop":sop,"state":state,"due":due,"last_success_due":last_due})
    return {"schema":"QT_HQ_STATUS_V1","mode":"PUBLIC_REFERENCE_PILOT",
            "hour":hour,"created_at":created,"jobs":sorted(out,key=lambda x:x["sop"]),
            "missed_last_24h":bounded(p["missed_last_24h"],0,100000),
            "history_gap":strict_bool(p["history_gap"]),"decision_requested":strict_bool(p["decision_requested"]),
            "llm_calls":0,"trade_authorized":False}
def prepare(db):
    row=db.execute("SELECT payload,digest FROM public_reports ORDER BY hour DESC LIMIT 1").fetchone()
    if not row:raise ValueError("NO_REPORT")
    p=json.loads(row[0])
    if core.digest(p)!=row[1]:raise ValueError("SOURCE_REPORT_CORRUPT")
    view=project(p);sha=core.digest(view)
    body=REPORT_PREFIX+core.canonical({"digest":sha,"status":view})
    with db:db.execute("INSERT OR IGNORE INTO hq_outbox VALUES(?,?,?,'READY',NULL,NULL)",(sha,view["hour"],body))
    stored=db.execute("SELECT * FROM hq_outbox WHERE hour=?",(view["hour"],)).fetchone()
    if stored["digest"]!=sha or stored["body"]!=body:raise ValueError("OUTBOX_CONFLICT")
    return stored
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
class GitHub:
    def __init__(self,token):
        if not re.fullmatch(r"[A-Za-z0-9_]{20,255}",token):raise ValueError("TOKEN_FORMAT")
        self.token=token;self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def request(self,path,body=None):
        if path!="/user" and path!=PATH and not re.fullmatch(re.escape(PATH)+r"\?per_page=100&page=[1-9][0-9]?",path):
            raise ValueError("PATH")
        url=ROOT+path
        payload=None if body is None else core.canonical(body).encode()
        req=Request(url,data=payload,headers={"Authorization":"Bearer "+self.token,
             "Accept":"application/vnd.github+json","Content-Type":"application/json",
             "X-GitHub-Api-Version":"2022-11-28","User-Agent":"QuanTrade-HQ-Pilot/1"},
             method="GET" if body is None else "POST")
        with self.opener.open(req,timeout=8) as res:
            if res.geturl()!=url or res.status not in (200,201):raise ValueError("HTTP_RESPONSE")
            raw=res.read(4_000_001)
        if len(raw)>4_000_000:raise ValueError("HTTP_SIZE")
        return json.loads(raw)
    def actor(self):return bounded(self.request("/user")["id"],1)
    def comments(self):
        result=[]
        for page in range(1,6):
            rows=self.request(PATH+"?per_page=100&page="+str(page))
            if not isinstance(rows,list) or len(rows)>100:raise ValueError("COMMENTS_SHAPE")
            result.extend(rows)
            if len(rows)<100:return result
        # Do not treat incomplete pagination as proof of absence.
        raise ValueError("COMMENTS_PAGE_LIMIT")
    def post(self,body):return self.request(PATH,{"body":body})
    def receipt_time(self):return int(time.time())
def actor_id(comment):
    user=comment.get("user")
    if not isinstance(user,dict):return None
    return user.get("id") if type(user.get("id")) is int else None
def record_delivery(db,sha,now,event,cid=None,actor=None):
    db.execute("INSERT INTO hq_delivery_events(digest,at,event,comment_id,actor_id) VALUES(?,?,?,?,?)",(sha,now,event,cid,actor))

def validate_outbox(db,row,now):
    hour=bounded(row["hour"],0,now)
    source=db.execute("SELECT payload,digest FROM public_reports WHERE hour=?",(hour,)).fetchone()
    if source is None:raise ValueError("SOURCE_REPORT_MISSING")
    obj=json.loads(source[0])
    if core.digest(obj)!=source[1]:raise ValueError("SOURCE_REPORT_CORRUPT")
    view=project(obj);sha=core.digest(view)
    if view["hour"]!=hour or view["created_at"]>now or sha!=row["digest"] or row["body"]!=REPORT_PREFIX+core.canonical({"digest":sha,"status":view}):raise ValueError("OUTBOX_SOURCE_MISMATCH")
    return view

def match_remote(db,row,comments,now,expected_actor):
    view=validate_outbox(db,row,now)
    matches=[]
    for c in comments:
        body=c.get("body")
        if body==row["body"]:matches.append(c)
        elif isinstance(body,str) and body.startswith(REPORT_PREFIX):
            try:
                if json.loads(body[len(REPORT_PREFIX):]).get("digest")==row["digest"]:return {"state":"REMOTE_DIGEST_CONFLICT"}
            except (ValueError,AttributeError,TypeError):pass
    if len(matches)>1:return {"state":"DUPLICATE_REMOTE_REPORT"}
    if not matches:return {"state":"NO_REMOTE_MATCH"}
    c=matches[0]
    if actor_id(c)!=expected_actor:return {"state":"REMOTE_ACTOR_MISMATCH"}
    try:
        at=epoch(c["created_at"]);cid=bounded(c["id"],1)
        lower=view["created_at"]
        if row["state"]=="DELIVERY_UNKNOWN":lower=bounded(row["attempted"],lower,now)
        if c["created_at"]!=c["updated_at"] or not lower<=at<=now:return {"state":"REMOTE_TIME_OR_EDIT_MISMATCH"}
    except (KeyError,ValueError,TypeError,OverflowError):return {"state":"REMOTE_METADATA_UNVERIFIED"}
    return {"state":"REMOTE_PUBLICATION_VERIFIED","comment_id":cid,"remote_created":at}

def reconcile(db,sha,api,now,expected_actor,*,apply=False,expected_comment_id=None):
    """Explicit historical readback; never POST, never infer Holdings acceptance."""
    if not re.fullmatch(r"[0-9a-f]{64}",sha):raise ValueError("DIGEST")
    bounded(expected_actor,1)
    row=db.execute("SELECT * FROM hq_outbox WHERE digest=?",(sha,)).fetchone()
    if row is None or row["state"]!="DELIVERY_UNKNOWN" or row["comment_id"] is not None:raise ValueError("UNKNOWN_ROW_REQUIRED")
    if api.actor()!=expected_actor:raise ValueError("PUBLISHER_IDENTITY")
    ev=match_remote(db,row,api.comments(),now,expected_actor)
    result={**ev,"digest":sha,"hour":row["hour"],"attempted":row["attempted"],"local_state":"DELIVERY_UNKNOWN",
            "post_attempted":False,"receiver_acceptance_verified":False,"server_origin_verified":False,"execution_authorized":False}
    if not apply or ev["state"]!="REMOTE_PUBLICATION_VERIFIED":return result
    if type(expected_comment_id) is not int or expected_comment_id!=ev["comment_id"]:raise ValueError("REVIEWED_COMMENT_ID_REQUIRED")
    db.execute("BEGIN IMMEDIATE")
    try:
        current=db.execute("SELECT * FROM hq_outbox WHERE digest=?",(sha,)).fetchone()
        if current is None or tuple(current)!=tuple(row):raise ValueError("OUTBOX_CHANGED")
        validate_outbox(db,current,now)
        db.execute("INSERT INTO hq_recovery_receipts VALUES(?,?,?,?,?,?)",(sha,ev["comment_id"],expected_actor,ev["remote_created"],now,row["attempted"]))
        db.execute("UPDATE hq_outbox SET state='SENT',comment_id=? WHERE digest=? AND state='DELIVERY_UNKNOWN'",(ev["comment_id"],sha))
        record_delivery(db,sha,now,"REMOTE_READBACK_RECONCILED",ev["comment_id"],expected_actor)
        db.commit()
    except BaseException:
        db.rollback();raise
    return {**result,"local_state":"SENT","recovery_recorded":True}

def approve_continuation(db,sha,approval_ref,now):
    """Preserve original uncertainty; permit only subsequent hours after explicit approval."""
    if not re.fullmatch(r"[a-f0-9]{64}",sha or "") or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",approval_ref or ""):
        raise ValueError("CONTINUATION_APPROVAL")
    db.execute("BEGIN IMMEDIATE")
    try:
        row=db.execute("SELECT * FROM hq_outbox WHERE digest=?",(sha,)).fetchone()
        if not row or row["state"]!="DELIVERY_UNKNOWN" or row["comment_id"] is not None:
            raise ValueError("UNKNOWN_ROW_REQUIRED")
        view=validate_outbox(db,row,now)
        attempt=bounded(row["attempted"],view["created_at"],now)
        if now<row["hour"]+7200:raise ValueError("REPORT_NOT_EXPIRED")
        old=db.execute("SELECT hour,attempted,approval_ref FROM hq_continuation WHERE digest=?",(sha,)).fetchone()
        if old:
            if tuple(old)!=(row["hour"],attempt,approval_ref):raise ValueError("APPROVAL_CONFLICT")
        else:
            db.execute("INSERT INTO hq_continuation VALUES(?,?,?,?,?)",(sha,row["hour"],attempt,approval_ref,now))
            record_delivery(db,sha,now,"FUTURE_CONTINUATION_APPROVED")
        db.commit()
    except BaseException:
        db.rollback();raise
    return {"state":"FUTURE_CONTINUATION_APPROVED","digest":sha,"original_state":"DELIVERY_UNKNOWN","post_attempted":False,"defect_closed":False}
def failure_code(exc):
    from urllib.error import HTTPError,URLError
    if isinstance(exc,HTTPError):
        if exc.code in (401,403):return "POST_ACCESS_REJECTED"
        if exc.code==429:return "POST_RATE_LIMITED"
        if exc.code>=500:return "POST_REMOTE_ERROR"
        return "POST_HTTP_REJECTED"
    if isinstance(exc,TimeoutError):return "POST_TIMEOUT"
    if isinstance(exc,(URLError,OSError)):return "POST_TRANSPORT_ERROR"
    return "POST_RESPONSE_UNVERIFIED"

def post_receipt(comment,body,expected_actor,attempted,verified_at):
    """Do not turn a malformed, previous or edited reply into a delivery receipt."""
    if not isinstance(comment,dict) or actor_id(comment)!=expected_actor or comment.get("body")!=body:
        raise ValueError("RECEIPT_MISMATCH")
    created=epoch(comment.get("created_at"))
    if comment["created_at"]!=comment.get("updated_at") or not attempted<=created<=verified_at:
        raise ValueError("RECEIPT_TIME_OR_EDIT_MISMATCH")
    return bounded(comment.get("id"),1)

def publish(db,api,now,expected_actor):
    row=prepare(db)
    view=validate_outbox(db,row,now)
    if now<view["created_at"] or now-row["hour"]>=7200:raise ValueError("STALE_REPORT")
    if api.actor()!=bounded(expected_actor,1):raise ValueError("PUBLISHER_IDENTITY")
    if db.execute("""SELECT 1 FROM hq_outbox o WHERE o.state='DELIVERY_UNKNOWN' AND o.digest<>?
       AND NOT EXISTS (SELECT 1 FROM hq_continuation c WHERE c.digest=o.digest
       AND c.hour=o.hour AND c.attempted=o.attempted AND c.hour<? AND c.approved_at<=?
       AND c.approved_at>=o.hour+7200 AND o.comment_id IS NULL) LIMIT 1""",
       (row["digest"],row["hour"],now)).fetchone():
        return "DELIVERY_UNKNOWN"
    if row["state"]=="SENT":return "SENT"
    if row["state"]=="DELIVERY_UNKNOWN":
        ev=reconcile(db,row["digest"],api,now,expected_actor)
        if ev["state"]=="REMOTE_PUBLICATION_VERIFIED":
            return reconcile(db,row["digest"],api,now,expected_actor,apply=True,expected_comment_id=ev["comment_id"])["local_state"]
        return "DELIVERY_UNKNOWN"
    ev=match_remote(db,row,api.comments(),now,expected_actor)
    if ev["state"]=="REMOTE_PUBLICATION_VERIFIED":
        with db:
            db.execute("UPDATE hq_outbox SET state='SENT',comment_id=? WHERE digest=? AND state='READY'",(ev["comment_id"],row["digest"]))
            record_delivery(db,row["digest"],now,"REMOTE_PUBLICATION_READBACK",ev["comment_id"],expected_actor)
        return "SENT"
    if ev["state"]!="NO_REMOTE_MATCH":raise ValueError(ev["state"])
    if row["state"]!="READY":return "DELIVERY_UNKNOWN"
    with db:
        cur=db.execute("UPDATE hq_outbox SET state='DELIVERY_UNKNOWN',attempted=? WHERE digest=? AND state='READY'",(now,row["digest"]))
        if cur.rowcount!=1:raise ValueError("OUTBOX_CHANGED")
        record_delivery(db,row["digest"],now,"POST_INTENT_RECORDED")
    try:
        c=api.post(row["body"])
        cid=post_receipt(c,row["body"],expected_actor,now,api.receipt_time())
    except Exception as exc:
        with db:record_delivery(db,row["digest"],now,failure_code(exc))
        raise
    with db:
        cur=db.execute("""UPDATE hq_outbox SET state='SENT',comment_id=?
            WHERE digest=? AND state='DELIVERY_UNKNOWN' AND attempted=? AND body=? AND comment_id IS NULL""",
            (cid,row["digest"],now,row["body"]))
        if cur.rowcount!=1:raise ValueError("OUTBOX_CHANGED")
        record_delivery(db,row["digest"],now,"POST_RECEIPT_VERIFIED",cid,expected_actor)
    return "SENT"
def epoch(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",s):raise ValueError("TIME")
    return int(datetime.fromisoformat(s.replace("Z","+00:00")).timestamp())
def ingest(db,comments,now,authorized_actor):
    counts={"accepted":0,"rejected":0,"duplicate":0}
    for c in comments:
        body=c.get("body")
        if not isinstance(body,str) or not body.startswith(COMMAND_PREFIX):continue
        try:
            if len(body)>1024 or actor_id(c)!=authorized_actor:raise ValueError("ACTOR")
            cid=bounded(c["id"],1)
            if db.execute("SELECT 1 FROM hq_proposals WHERE comment_id=?",(cid,)).fetchone():
                counts["duplicate"]+=1;continue
            created=epoch(c["created_at"])
            if c["created_at"]!=c["updated_at"] or not created<=now<created+3600:raise ValueError("EDITED_OR_EXPIRED")
            p=json.loads(body[len(COMMAND_PREFIX):])
            if body!=COMMAND_PREFIX+core.canonical(p) or set(p)!={"action","report_digest","sop"} or p["action"]!="REQUEST_REVIEW":
                raise ValueError("COMMAND_SCHEMA")
            sop=p["sop"];sha=p["report_digest"]
            if sop not in public.PLAN or not isinstance(sha,str) or not re.fullmatch(r"[0-9a-f]{64}",sha):raise ValueError("COMMAND_SCOPE")
            r=db.execute("SELECT hour,state FROM hq_outbox WHERE digest=?",(sha,)).fetchone()
            if not r or r["state"]!="SENT" or not r["hour"]<=created<r["hour"]+7200:raise ValueError("REPORT_BINDING")
            # No execution: a proposal is recorded for a future governed Mission mapping.
            with db:db.execute("INSERT INTO hq_proposals VALUES(?,?,?,?,?,'PENDING_GOVERNANCE')",(cid,authorized_actor,sha,sop,created))
            counts["accepted"]+=1
        except (ValueError,KeyError,TypeError,OverflowError):counts["rejected"]+=1
    return counts
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True)
    p.add_argument("action",choices=("prepare","exchange","reconcile","apply-reconcile","approve-continuation"))
    p.add_argument("--token-file");p.add_argument("--publisher-id",type=int);p.add_argument("--commander-id",type=int)
    p.add_argument("--digest");p.add_argument("--comment-id",type=int);p.add_argument("--approval-ref")
    a=p.parse_args();os.umask(0o077);path=Path(a.db)
    if not path.is_file():raise ValueError("EXISTING_PUBLIC_DB_REQUIRED")
    if a.action=="reconcile":
        if not a.digest or not a.token_file or not a.publisher_id:p.error("explicit digest, identity and key required")
        if os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1":raise ValueError("EXCHANGE_DISABLED")
        import operations_audit as audit
        db=audit.open_readonly(path)
        try:
            db.execute("BEGIN")
            print(core.canonical(reconcile(db,a.digest,GitHub(local.read_key(a.token_file).decode("ascii")),int(time.time()),a.publisher_id)))
        finally:db.close()
        return
    if a.action=="apply-reconcile":
        if os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1" or os.getenv("QT_HQ_RECOVERY_ENABLED")!="1":raise ValueError("RECOVERY_DISABLED")
        if not a.digest or not a.comment_id or not a.token_file or not a.publisher_id:p.error("reviewed digest, comment, identity and key required")
    if a.action=="approve-continuation" and (os.getenv("QT_HQ_CONTINUATION_ENABLED")!="1" or not a.digest or not a.approval_ref):raise ValueError("CONTINUATION_DISABLED")
    if a.action=="exchange" and os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1":raise ValueError("EXCHANGE_DISABLED")
    with core.locked(path):
        db=core.open_db(path,journal_mode='DELETE');public.init(db);init(db)
        try:
            if a.action=="prepare":print(prepare(db)["body"]);return
            if a.action=="approve-continuation":
                print(core.canonical(approve_continuation(db,a.digest,a.approval_ref,int(time.time()))));return
            if a.action=="apply-reconcile":
                if os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1" or os.getenv("QT_HQ_RECOVERY_ENABLED")!="1":raise ValueError("RECOVERY_DISABLED")
                if not a.digest or not a.comment_id or not a.token_file or not a.publisher_id:p.error("reviewed digest, comment, identity and key required")
                print(core.canonical(reconcile(db,a.digest,GitHub(local.read_key(a.token_file).decode("ascii")),int(time.time()),a.publisher_id,apply=True,expected_comment_id=a.comment_id)))
                return
            if not a.token_file or not a.publisher_id or not a.commander_id:p.error("explicit identities and owner-only token file required")
            if os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1":raise ValueError("EXCHANGE_DISABLED")
            # Token file permissions, regular-file ownership checked by local contract.
            api=GitHub(local.read_key(a.token_file).decode("ascii"))
            now=int(time.time());state=publish(db,api,now,a.publisher_id)
            print(core.canonical({"delivery":state,"proposals":ingest(db,api.comments(),now,a.commander_id),
                                  "execution_authorized":False,"llm_calls":0}))
        finally:db.close()
if __name__=="__main__":main()
