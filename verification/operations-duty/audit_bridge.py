"""Audit-to-HQ exception projection, using the existing bounded GitHub transport.

No network unless explicit exchange flag/identity/token. Never accepts commands.
The outbox is separate from both the audited source and auditor's ledger.
"""
import argparse,json,os,sqlite3,time,re
from pathlib import Path
import operations_audit as audit
import hq_bridge as hq
import command_contract as local
import duty as core

PREFIX="QT-HQ-AUDIT-V1 "
CODES=set("""SCHEMA_INCOMPLETE SQLITE_INTEGRITY COVERAGE_UNVERIFIED SCHEDULER_STALE HISTORY_GAP
SCHEDULE_MISSING UNSCHEDULED_JOB SOURCE_MISSED SOURCE_BLOCKED READY_EXPIRED RUNNING_STALE
UNKNOWN_JOB_STATE SOURCE_ARTIFACT_INVALID HANDOFF_INCOMPLETE PREMATURE_HANDOFF STAGE_METADATA_INVALID
STAGE_ARTIFACT_INVALID STAGE_BLOCKED BLOCKED_STAGE_HAS_ARTIFACT UNKNOWN_STAGE_STATE SOURCE_STAGE_LINK_INVALID
DEPENDENCY_VIOLATION HANDOFF_LINK_INVALID COMPLETION_WITHOUT_SOURCE ORPHAN_STAGE HOURLY_REPORT_MISSING
HOURLY_REPORT_INVALID PERIOD_REPORT_INVALID REVIEW_PENDING HQ_DELIVERY_UNCERTAIN UNEXPECTED_AI_RESERVATION""".split())
SCHEMA="""
CREATE TABLE IF NOT EXISTS audit_hq_outbox(
 at INTEGER PRIMARY KEY, fingerprint TEXT NOT NULL, body TEXT NOT NULL,
 state TEXT NOT NULL, comment_id INTEGER);
CREATE TABLE IF NOT EXISTS audit_hq_attempts(
 at INTEGER PRIMARY KEY, attempted INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit_hq_recovery(
 at INTEGER PRIMARY KEY,digest TEXT NOT NULL,comment_id INTEGER NOT NULL UNIQUE,
 actor_id INTEGER NOT NULL,remote_created INTEGER NOT NULL,checked_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit_hq_checkpoint(id INTEGER PRIMARY KEY CHECK(id=1),
 at INTEGER NOT NULL,fingerprint TEXT NOT NULL);
"""
def init(db):db.executescript(SCHEMA)
def project(p,now):
    if (p.get("schema")!="QT_OPERATIONS_AUDIT_V1" or p.get("mode")!="PUBLIC_REFERENCE_PILOT"
        or p.get("execution_authorized") is not False or p.get("trade_authorized") is not False
        or p.get("source_independently_verified") is not False or p.get("llm_calls")!=0):
        raise ValueError("AUDIT_CONTRACT")
    at=hq.bounded(p["checked_at"],max(0,now-1800),now)
    findings=p["findings"]
    if not isinstance(findings,dict) or not set(findings)<=CODES:raise ValueError("FINDING_CODES")
    for n in findings.values():hq.bounded(n,1,100000)
    state="EXCEPTION" if findings else "PASS"
    if p["state"]!=state or p["finding_count"]!=sum(findings.values()):raise ValueError("FINDING_COUNT")
    detail=[]
    for x in p.get("hq_delivery_unconfirmed",[]):
        if len(detail)>=30:raise ValueError("DETAIL_LIMIT")
        if not isinstance(x,dict) or set(x)!={"digest","hour","attempted","last_event"}:raise ValueError("DETAIL_SCHEMA")
        if x["digest"] is not None and not re.fullmatch(r"[0-9a-f]{64}",x["digest"]):raise ValueError("DETAIL_DIGEST")
        for k in ("hour","attempted"):
            if x[k] is not None:hq.bounded(x[k],0,at)
        if x["last_event"] not in {"UNKNOWN","POST_INTENT_RECORDED","POST_ACCESS_REJECTED","POST_RATE_LIMITED","POST_REMOTE_ERROR","POST_HTTP_REJECTED","POST_TIMEOUT","POST_TRANSPORT_ERROR","POST_RESPONSE_UNVERIFIED"}:raise ValueError("DETAIL_EVENT")
        detail.append(dict(x))
    if len(detail)>findings.get("HQ_DELIVERY_UNCERTAIN",0):raise ValueError("DETAIL_COUNT")
    return {"schema":"QT_HQ_AUDIT_STATUS_V1","checked_at":at,"state":state,"hq_delivery_unconfirmed":detail,
            "findings":findings,"execution_authorized":False,"trade_authorized":False,"llm_calls":0}
def prepare(db,p,now):
    status=project(p,now);at=status["checked_at"]
    fp=core.digest({"state":status["state"],"findings":status["findings"],"hq_delivery_unconfirmed":status["hq_delivery_unconfirmed"]})
    row=db.execute("SELECT at,fingerprint FROM audit_hq_checkpoint WHERE id=1").fetchone()
    if row and at<row[0]:raise ValueError("AUDIT_CLOCK_REGRESSION")
    if row and at==row[0] and fp!=row[1]:raise ValueError("AUDIT_CONFLICT")
    with db:
        if (row is None and status["state"]=="PASS") or (row and fp==row[1]):
            # Initial healthy check or unchanged findings: no external post.
            db.execute("INSERT OR REPLACE INTO audit_hq_checkpoint VALUES(1,?,?)",(at,fp))
        else:
            body=PREFIX+core.canonical({"digest":core.digest(status),"status":status})
            db.execute("INSERT INTO audit_hq_outbox VALUES(?,?,?,'READY',NULL)",(at,fp,body))
            db.execute("INSERT OR REPLACE INTO audit_hq_checkpoint VALUES(1,?,?)",(at,fp))
    return db.execute("SELECT * FROM audit_hq_outbox WHERE state!='SENT' ORDER BY at LIMIT 1").fetchone()
def validate_historical(row,source,now):
    raw=source.execute("SELECT body,digest FROM audits WHERE at=?",(row["at"],)).fetchone()
    if not raw:raise ValueError("SOURCE_AUDIT_MISSING")
    payload=audit.verified(raw[0],raw[1])
    if payload["checked_at"]!=row["at"] or row["at"]>now:raise ValueError("SOURCE_TIME")
    view=project(payload,row["at"])
    # Historical v1 projection lacked the detail field. Accept only the
    # exact legacy projection of a source record that lacked this field.
    variants=[view]
    if "hq_delivery_unconfirmed" not in payload:
        variants.append({k:v for k,v in view.items() if k!="hq_delivery_unconfirmed"})
    for v in variants:
        fp=core.digest({k:v[k] for k in ("state","findings","hq_delivery_unconfirmed") if k in v})
        sha=core.digest(v)
        if fp==row["fingerprint"] and row["body"]==PREFIX+core.canonical({"digest":sha,"status":v}):return sha
    raise ValueError("AUDIT_OUTBOX_SOURCE_MISMATCH")

def reconcile(db,source,api,now,expected_actor,at,*,apply=False,expected_comment_id=None,legacy_attempt=None):
    """Historical audit outbox readback only; no POST. Old rows lack attempt time."""
    if api.actor()!=expected_actor:raise ValueError("PUBLISHER_IDENTITY")
    row=db.execute("SELECT * FROM audit_hq_outbox WHERE at=?",(at,)).fetchone()
    if row is None or row["state"]!="DELIVERY_UNKNOWN" or row["comment_id"] is not None:raise ValueError("UNKNOWN_ROW_REQUIRED")
    sha=validate_historical(row,source,now)
    table=db.execute("SELECT 1 FROM sqlite_master WHERE name='audit_hq_attempts' AND type='table'").fetchone()
    attempt=db.execute("SELECT attempted FROM audit_hq_attempts WHERE at=?",(at,)).fetchone() if table else None
    # Legacy attempt evidence is never accepted from a bare caller timestamp.
    lower=attempt[0] if attempt else None
    result={"state":"ADDITIONAL_EVIDENCE_REQUIRED","digest":sha,"at":at,"attempted":lower,
            "post_attempted":False,"holdings_acceptance_verified":False,"local_state":"DELIVERY_UNKNOWN"}
    candidates=[]
    for c in api.comments():
        body=c.get("body")
        if body==row["body"]:candidates.append(c)
        elif isinstance(body,str) and body.startswith(PREFIX):
            try:
                if json.loads(body[len(PREFIX):]).get("digest")==sha:return {**result,"state":"REMOTE_DIGEST_CONFLICT"}
            except (ValueError,TypeError,AttributeError):pass
    if len(candidates)!=1:return {**result,"state":"DUPLICATE_REMOTE_AUDIT" if candidates else "NO_REMOTE_MATCH"}
    c=candidates[0]
    try:
        cid=hq.bounded(c["id"],1);created=hq.epoch(c["created_at"])
        if hq.actor_id(c)!=expected_actor:return {**result,"state":"REMOTE_ACTOR_MISMATCH"}
        if c["created_at"]!=c["updated_at"] or not at<=created<=now:return {**result,"state":"REMOTE_TIME_OR_EDIT_MISMATCH"}
    except (KeyError,ValueError,TypeError,OverflowError):return {**result,"state":"REMOTE_METADATA_UNVERIFIED"}
    result.update(comment_id=cid,remote_created=created)
    if lower is None:return result
    if not at<=lower<=created:return {**result,"state":"REMOTE_TIME_OR_EDIT_MISMATCH"}
    result["state"]="REMOTE_PUBLICATION_VERIFIED"
    if not apply:return result
    if type(expected_comment_id) is not int or expected_comment_id!=cid:raise ValueError("REVIEWED_COMMENT_ID_REQUIRED")
    db.execute("BEGIN IMMEDIATE")
    try:
        current=db.execute("SELECT * FROM audit_hq_outbox WHERE at=?",(at,)).fetchone()
        if current is None or tuple(current)!=tuple(row):raise ValueError("OUTBOX_CHANGED")
        if db.execute("SELECT attempted FROM audit_hq_attempts WHERE at=?",(at,)).fetchone()[0]!=lower:raise ValueError("ATTEMPT_CHANGED")
        db.execute("INSERT INTO audit_hq_recovery VALUES(?,?,?,?,?,?)",(at,sha,cid,expected_actor,created,now))
        db.execute("UPDATE audit_hq_outbox SET state='SENT',comment_id=? WHERE at=?",(cid,at))
        db.commit()
    except BaseException:db.rollback();raise
    return {**result,"local_state":"SENT"}

def publish(db,api,expected_actor,now):
    if api.actor()!=expected_actor:raise ValueError("PUBLISHER_IDENTITY")
    row=db.execute("SELECT * FROM audit_hq_outbox WHERE state!='SENT' ORDER BY at LIMIT 1").fetchone()
    if not row:return "NO_CHANGE"
    # Reconcile uncertain delivery even if old. Do not post stale unsent records.
    matches=[c for c in api.comments() if c.get("body")==row["body"]]
    if len(matches)>1:raise ValueError("DUPLICATE_REMOTE_AUDIT")
    if matches:
        c=matches[0]
        if hq.actor_id(c)!=expected_actor:raise ValueError("REMOTE_ACTOR_MISMATCH")
        attempt=db.execute("SELECT attempted FROM audit_hq_attempts WHERE at=?",(row["at"],)).fetchone()
        if row["state"]=="DELIVERY_UNKNOWN" and not attempt:return "DELIVERY_UNKNOWN"
        created=hq.epoch(c["created_at"])
        if c["created_at"]!=c["updated_at"] or not max(row["at"],attempt[0] if attempt else 0)<=created<=now:raise ValueError("REMOTE_TIME_OR_EDIT_MISMATCH")
        cid=hq.bounded(c["id"],1)
    elif row["state"]=="DELIVERY_UNKNOWN":return "DELIVERY_UNKNOWN"
    elif not 0<=now-row["at"]<=1800:return "STALE_PENDING"
    else:
        with db:
            cur=db.execute("UPDATE audit_hq_outbox SET state='DELIVERY_UNKNOWN' WHERE at=? AND state='READY'",(row["at"],))
            if cur.rowcount!=1:raise ValueError("OUTBOX_CHANGED")
            db.execute("INSERT INTO audit_hq_attempts VALUES(?,?)",(row["at"],now))
        c=api.post(row["body"])
        if hq.actor_id(c)!=expected_actor or c.get("body")!=row["body"]:raise ValueError("RECEIPT_MISMATCH")
        cid=hq.bounded(c["id"],1)
    with db:db.execute("UPDATE audit_hq_outbox SET state='SENT',comment_id=? WHERE at=?",(cid,row["at"]))
    return "SENT"
def main():
    p=argparse.ArgumentParser();p.add_argument("--audit-db",required=True);p.add_argument("--outbox-db",required=True)
    p.add_argument("action",choices=("prepare","exchange","reconcile","apply-reconcile"));p.add_argument("--token-file");p.add_argument("--publisher-id",type=int)
    p.add_argument("--at",type=int);p.add_argument("--comment-id",type=int)
    args=p.parse_args();os.umask(0o077)
    src=Path(args.audit_db).resolve(strict=True);dst=Path(args.outbox_db).resolve()
    if src==dst or (dst.exists() and os.path.samefile(src,dst)):raise ValueError("SEPARATE_LEDGER_REQUIRED")
    if args.action!="prepare" and (os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1" or not args.token_file or not args.publisher_id):raise ValueError("EXCHANGE_DISABLED")
    if args.action in ("reconcile","apply-reconcile"):
        if args.at is None:raise ValueError("AT_REQUIRED")
        apply=args.action=="apply-reconcile"
        if apply and (os.getenv("QT_HQ_RECOVERY_ENABLED")!="1" or not args.comment_id):raise ValueError("RECOVERY_DISABLED")
        from contextlib import nullcontext
        with core.locked(dst) if apply else nullcontext():
            reader=audit.open_readonly(src);db=audit.open_readonly(dst) if not apply else sqlite3.connect(dst.as_uri()+"?mode=rw",uri=True)
            db.row_factory=sqlite3.Row
            try:
                reader.execute("BEGIN")
                if apply:init(db)
                v=reconcile(db,reader,hq.GitHub(local.read_key(args.token_file).decode("ascii")),int(time.time()),args.publisher_id,args.at,apply=apply,expected_comment_id=args.comment_id)
                print(core.canonical(v))
            finally:reader.close();db.close()
        return
    reader=audit.open_readonly(src)
    try:
        r=reader.execute("SELECT body,digest FROM audits ORDER BY at DESC LIMIT 1").fetchone()
        if not r:raise ValueError("NO_AUDIT")
        payload=audit.verified(r[0],r[1])
    finally:reader.close()
    dst.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with core.locked(dst):
        db=sqlite3.connect(dst);db.row_factory=sqlite3.Row
        try:
            init(db);now=int(time.time());row=prepare(db,payload,now)
            if args.action=="prepare":
                print(row["body"] if row else '{"state":"NO_CHANGE"}');return
            if os.getenv("QT_HQ_EXCHANGE_ENABLED")!="1" or not args.token_file or not args.publisher_id:
                raise ValueError("EXCHANGE_DISABLED")
            print(core.canonical({"delivery":publish(db,hq.GitHub(local.read_key(args.token_file).decode("ascii")),args.publisher_id,now),
                "execution_authorized":False}))
        finally:db.close()
if __name__=="__main__":main()
