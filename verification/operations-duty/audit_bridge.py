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
CREATE TABLE IF NOT EXISTS audit_hq_continuation(
 at INTEGER PRIMARY KEY, digest TEXT NOT NULL, fingerprint TEXT NOT NULL,
 approval_ref TEXT NOT NULL UNIQUE, approved_at INTEGER NOT NULL);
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
def validate_continuation(db,row,receipt,now):
    """Use one fail-closed hold contract for both readback and delivery."""
    if (row["state"]!="READY" or row["comment_id"] is not None
        or type(receipt["approved_at"]) is not int
        or not row["at"]+1800<receipt["approved_at"]<=now
        or receipt["fingerprint"]!=row["fingerprint"]
        or db.execute("SELECT 1 FROM audit_hq_attempts WHERE at=?",(row["at"],)).fetchone()
        or not isinstance(receipt["approval_ref"],str)
        or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",receipt["approval_ref"])
        or not isinstance(row["body"],str) or not row["body"].startswith(PREFIX)):
        raise ValueError("CONTINUATION_CONFLICT")
    try:
        packet=json.loads(row["body"][len(PREFIX):])
        if (packet.get("digest")!=receipt["digest"]
            or core.digest(packet.get("status"))!=receipt["digest"]
            or packet["status"]["checked_at"]!=row["at"]
            or row["body"]!=PREFIX+core.canonical({"digest":receipt["digest"],"status":packet["status"]})):
            raise ValueError("CONTINUATION_CONFLICT")
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        raise ValueError("CONTINUATION_CONFLICT") from exc

def pending(db,now):
    # A continuation is a hold, never a successful delivery.
    for row in db.execute("SELECT * FROM audit_hq_outbox WHERE state!='SENT' ORDER BY at"):
        receipt=db.execute("SELECT * FROM audit_hq_continuation WHERE at=?",(row["at"],)).fetchone()
        if receipt is None:
            return row
        validate_continuation(db,row,receipt,now)
    return None

def review_ready(db,source,at,now):
    row=db.execute("SELECT * FROM audit_hq_outbox WHERE at=?",(at,)).fetchone()
    if not row or row["state"]!="READY" or row["comment_id"] is not None:
        raise ValueError("READY_ROW_REQUIRED")
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='audit_hq_attempts'").fetchone():
        if db.execute("SELECT 1 FROM audit_hq_attempts WHERE at=?",(at,)).fetchone():
            raise ValueError("ATTEMPT_EXISTS")
    digest=validate_historical(row,source,now)
    state="STALE_READY" if now-at>1800 else "READY"
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='audit_hq_continuation'").fetchone():
        prior=db.execute("SELECT * FROM audit_hq_continuation WHERE at=?",(at,)).fetchone()
        if prior:
            if prior["digest"]!=digest or state!="STALE_READY":
                raise ValueError("CONTINUATION_CONFLICT")
            validate_continuation(db,row,prior,now)
            state="HELD_UNSENT"
    return {"state":state,"at":at,"digest":digest,"original_state":"READY",
            "post_attempted":False,"delivery_verified":False,"execution_authorized":False}

def review_queue(db, source, now):
    """Bounded review of non-SENT audit rows, without delivery or approval."""
    counts = dict(READY=0, STALE_READY=0, HELD_UNSENT=0, DELIVERY_UNKNOWN=0)
    rows = db.execute("SELECT at,state FROM audit_hq_outbox WHERE state!='SENT' ORDER BY at LIMIT 101").fetchall()
    if len(rows) > 100:
        raise ValueError("QUEUE_LIMIT")
    for at, state in rows:
        if state == "DELIVERY_UNKNOWN":
            # No attempt to infer delivery from a local row or absence of a match.
            counts[state] += 1
        elif state == "READY":
            counts[review_ready(db, source, at, now)["state"]] += 1
        else:
            raise ValueError("QUEUE_STATE")
    return {"state":"LOCAL_REVIEW_ONLY","counts":counts,
            "delivery_verified":False,"execution_authorized":False}


def _breakdown(payload, findings):
    """Old auditors have no time split. Samples are truncated, never extrapolate."""
    from collections import Counter
    ctx = payload.get("operational_context")
    if ctx is None or (isinstance(ctx, dict) and ctx.get("scope") == "UNVERIFIED"):
        return None
    if (not isinstance(ctx, dict) or ctx.get("scope") != "LOCAL_SCHEDULED_SOURCE_AND_HANDOFF"
            or not isinstance(ctx.get("sources"), dict) or set(ctx["sources"]) != set(audit.SCHEDULE)):
        raise ValueError("CONTEXT")
    total = Counter()

    def take(counts):
        if not isinstance(counts, dict) or not set(counts) <= CODES:
            raise ValueError("CONTEXT_CODES")
        for count in counts.values():
            hq.bounded(count, 1, 100000)
        total.update(counts)
        return dict(counts)

    result = {"other": take(ctx["other_findings"])}
    for period in ("current", "historical"):
        result[period] = {sop: take(ctx["sources"][sop][period]["findings"])
                          for sop in sorted(audit.SCHEDULE)}
    if dict(total) != findings:
        raise ValueError("CONTEXT_TOTAL")
    return result


def _checkpoint_relation(db, payload, view, now):
    """Only an exact time and fingerprint match binds this local projection."""
    if db is None:
        return "NOT_READ"
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_hq_checkpoint'").fetchone():
        return "NO_TABLE"
    rows = db.execute("SELECT id,at,fingerprint FROM audit_hq_checkpoint LIMIT 2").fetchall()
    if not rows:
        return "ABSENT"
    if len(rows) != 1 or rows[0][0] != 1:
        raise ValueError("CHECKPOINT_SHAPE")
    _, stamp, fingerprint = rows[0]
    hq.bounded(stamp, 0, now)
    if stamp != view["checked_at"]:
        return "EARLIER" if stamp < view["checked_at"] else "LATER"
    fields = {k:view[k] for k in ("state","findings")}
    if fingerprint == core.digest(dict(fields, hq_delivery_unconfirmed=view["hq_delivery_unconfirmed"])):
        return "MATCH_CURRENT"
    if "hq_delivery_unconfirmed" not in payload and fingerprint == core.digest(fields):
        return "MATCH_LEGACY"
    raise ValueError("CHECKPOINT_MISMATCH")


def review_receipt(db, source, start, end, now):
    """One local audit, never the latest substitute or an inferred HQ acknowledgement."""
    hq.bounded(start, 0, now)
    hq.bounded(end, start, min(now, start + 29))
    rows = source.execute("SELECT at,body,digest FROM audits WHERE at BETWEEN ? AND ? LIMIT 2",
                          (start, end)).fetchall()
    if len(rows) != 1:
        raise ValueError("UNIQUE_AUDIT_REQUIRED")
    at, raw, digest = rows[0]
    hq.bounded(at, start, end)
    payload = audit.verified(raw, digest)
    if (payload.get("checked_at") != at or type(payload.get("finding_count")) is not int
            or type(payload.get("llm_calls")) is not int or raw != audit.canon(payload)):
        raise ValueError("AUDIT_BINDING")
    view = project(payload, at)
    breakdown = _breakdown(payload, view["findings"])
    matches = [] if db is None else db.execute("SELECT * FROM audit_hq_outbox WHERE at=? LIMIT 2", (at,)).fetchall()
    if len(matches) > 1:
        raise ValueError("AMBIGUOUS_OUTBOX")
    state = "NOT_READ" if db is None else "NO_EXACT_ROW"
    outbox_digest = None
    if matches:
        row = matches[0]
        state = row["state"]
        if state == "READY":
            review = review_ready(db, source, at, now)
            state, outbox_digest = review["state"], review["digest"]
        else:
            outbox_digest = validate_historical(row, source, now)
            if state == "SENT":
                hq.bounded(row["comment_id"], 1)
            elif state != "DELIVERY_UNKNOWN" or row["comment_id"] is not None:
                raise ValueError("OUTBOX_STATE")
    return {"state": "LOCAL_REVIEW_ONLY", "checked_at": at, "digest": digest,
            "checkpoint": _checkpoint_relation(db, payload, view, now),
            "outbox_digest": outbox_digest,
            "audit_state": view["state"], "expected_exit": 2 if view["findings"] else 0,
            "findings": view["findings"], "breakdown": breakdown, "outbox": state,
            "delivery_verified": False, "trade_authorized": False, "execution_authorized": False}


def review_files(source, outbox, now, *, window=None, audit_only=False):
    """Only stable rollback-mode files. No writer, WAL sidecars or migrations."""
    from contextlib import closing

    def stamp(path):
        if (path.resolve(strict=True) != path or not path.is_file()
                or any(os.path.lexists(str(path)+s) for s in ("-wal","-shm","-journal"))):
            raise ValueError("UNSTABLE_STORE")
        info = path.stat()
        with path.open("rb") as f:
            header = f.read(100)
        if len(header)!=100 or header[:16]!=b"SQLite format 3\x00" or header[18:20]!=b"\x01\x01":
            raise ValueError("UNSUPPORTED_STORE")
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def open_snapshot(path):
        db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1",uri=True)
        db.row_factory = sqlite3.Row
        return closing(db)

    from contextlib import ExitStack
    if audit_only and (window is None or outbox is not None):
        raise ValueError("AUDIT_ONLY_WINDOW_REQUIRED")
    paths = (Path(source),) if audit_only else (Path(source), Path(outbox))
    before = tuple(map(stamp, paths))
    if not audit_only and before[0][:2] == before[1][:2]:
        raise ValueError("SEPARATE_LEDGER_REQUIRED")
    with ExitStack() as stack:
        connections = [stack.enter_context(open_snapshot(path)) for path in paths]
        reader, db = connections[0], None if audit_only else connections[1]
        for conn in connections:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA temp_store=MEMORY")
            if window is not None and hasattr(conn, "setlimit"):
                conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2 * 1024 * 1024)
        result = (review_queue(db,reader,now) if window is None
                  else review_receipt(db,reader,*window,now))
    if tuple(map(stamp, paths)) != before:
        raise ValueError("UNSTABLE_STORE")
    return result


def approve_continuation(db,source,at,digest,approval_ref,now):
    """Bind a single reviewed stale *unattempted* item to owner authorization."""
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}",approval_ref or ""):
        raise ValueError("APPROVAL_REQUIRED")
    with db:
        db.execute("BEGIN IMMEDIATE")
        review=review_ready(db,source,at,now)
        if review["digest"]!=digest or review["state"]=="READY":
            raise ValueError("REVIEWED_STALE_DIGEST_REQUIRED")
        previous=db.execute("SELECT approval_ref,approved_at FROM audit_hq_continuation WHERE at=?",(at,)).fetchone()
        if previous:
            if previous[0]!=approval_ref or not at+1800<previous[1]<=now:
                raise ValueError("APPROVAL_CONFLICT")
        else:
            db.execute("""INSERT INTO audit_hq_continuation
                SELECT at,?,fingerprint,?,? FROM audit_hq_outbox WHERE at=?""",
                (digest,approval_ref,now,at))
    return {**review,"state":"HELD_UNSENT"}

def prepare(db,p,now):
    status=project(p,now);at=status["checked_at"]
    fp=core.digest({"state":status["state"],"findings":status["findings"],"hq_delivery_unconfirmed":status["hq_delivery_unconfirmed"]})
    with db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT at,fingerprint FROM audit_hq_checkpoint WHERE id=1").fetchone()
        if row and at<row[0]:raise ValueError("AUDIT_CLOCK_REGRESSION")
        if row and at==row[0] and fp!=row[1]:raise ValueError("AUDIT_CONFLICT")
        # Re-announce unchanged findings only from a new digest-verified source
        # snapshot after the most recent outbox item has been held.
        last=db.execute("""SELECT o.at,c.approved_at FROM audit_hq_outbox o
            LEFT JOIN audit_hq_continuation c USING(at) ORDER BY o.at DESC LIMIT 1""").fetchone()
        resume=last and last[1] is not None and at>last[1]
        if (not row and status["state"]!="PASS") or (row and fp!=row[1]) or resume:
            body=PREFIX+core.canonical({"digest":core.digest(status),"status":status})
            db.execute("INSERT INTO audit_hq_outbox VALUES(?,?,?,'READY',NULL)",(at,fp,body))
        db.execute("INSERT OR REPLACE INTO audit_hq_checkpoint VALUES(1,?,?)",(at,fp))
        return pending(db,now)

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

def publish(db,api,expected_actor,now,*,source):
    if api.actor()!=hq.bounded(expected_actor,1):raise ValueError("PUBLISHER_IDENTITY")
    row=pending(db,now)
    if not row:return "NO_CHANGE"
    if row["state"] not in ("READY","DELIVERY_UNKNOWN") or row["comment_id"] is not None:
        raise ValueError("OUTBOX_STATE")
    if row["state"]=="READY" and not 0<=now-row["at"]<=1800:return "STALE_PENDING"
    sha=validate_historical(row,source,now)
    if row["state"]=="DELIVERY_UNKNOWN":
        if now-row["at"]>1800:return "DELIVERY_UNKNOWN"  # reviewed historical apply only
        proof=reconcile(db,source,api,now,expected_actor,row["at"])
        if proof["state"]!="REMOTE_PUBLICATION_VERIFIED":return "DELIVERY_UNKNOWN"
        return reconcile(db,source,api,now,expected_actor,row["at"],apply=True,
                         expected_comment_id=proof["comment_id"])["local_state"]
    if db.execute("SELECT 1 FROM audit_hq_attempts WHERE at=?",(row["at"],)).fetchone():
        raise ValueError("ATTEMPT_EXISTS")
    matches=[]
    for c in api.comments():
        body=c.get("body")
        if body==row["body"]:matches.append(c)
        elif isinstance(body,str) and body.startswith(PREFIX):
            try:other=json.loads(body[len(PREFIX):])
            except ValueError:continue
            if isinstance(other,dict) and other.get("digest")==sha:raise ValueError("REMOTE_DIGEST_CONFLICT")
    if len(matches)>1:raise ValueError("DUPLICATE_REMOTE_AUDIT")
    if matches:
        c=matches[0]
        if hq.actor_id(c)!=expected_actor:raise ValueError("REMOTE_ACTOR_MISMATCH")
        cid=hq.post_receipt(c,row["body"],expected_actor,row["at"],now)
    else:
        with db:
            cur=db.execute("""UPDATE audit_hq_outbox SET state='DELIVERY_UNKNOWN'
                WHERE at=? AND state='READY' AND body=? AND comment_id IS NULL
                AND NOT EXISTS (SELECT 1 FROM audit_hq_continuation WHERE at=?)""",
                (row["at"],row["body"],row["at"]))
            if cur.rowcount!=1:raise ValueError("OUTBOX_CHANGED")
            db.execute("INSERT INTO audit_hq_attempts VALUES(?,?)",(row["at"],now))
        c=api.post(row["body"])
        cid=hq.post_receipt(c,row["body"],expected_actor,now,api.receipt_time())
    with db:
        cur=db.execute("""UPDATE audit_hq_outbox SET state='SENT',comment_id=?
            WHERE at=? AND state=? AND body=? AND comment_id IS NULL""",
            (cid,row["at"],row["state"] if matches else "DELIVERY_UNKNOWN",row["body"]))
        if cur.rowcount!=1:raise ValueError("OUTBOX_CHANGED")
    return "SENT"
def main():
    p=argparse.ArgumentParser();p.add_argument("--audit-db",required=True);p.add_argument("--outbox-db")
    p.add_argument("action",choices=("prepare","exchange","reconcile","apply-reconcile","review-queue","review-receipt","review-audit","review-ready","approve-continuation"));p.add_argument("--token-file");p.add_argument("--publisher-id",type=int)
    p.add_argument("--at",type=int);p.add_argument("--comment-id",type=int)
    p.add_argument("--digest");p.add_argument("--approval-ref")
    p.add_argument("--through",type=int)
    args=p.parse_args();os.umask(0o077)
    audit_only = args.action == "review-audit"
    if audit_only != (args.outbox_db is None):
        p.error("require --outbox-db except for review-audit, which forbids it")
    if args.through is not None and args.action not in ("review-receipt","review-audit"):
        p.error("--through requires review-receipt or review-audit")
    if args.action in ("review-queue","review-receipt","review-audit"):
        try:
            window = None
            if audit_only or args.action == "review-receipt":
                if args.at is None:
                    raise ValueError("TIME_REQUIRED")
                window = (args.at, args.at if args.through is None else args.through)
            result=review_files(args.audit_db,args.outbox_db,int(time.time()),window=window,audit_only=audit_only)
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError,OverflowError,sqlite3.Error):
            print(core.canonical({"state":"UNVERIFIED","delivery_verified":False,"execution_authorized":False}))
            raise SystemExit(2)
        print(core.canonical(result))
        return
    src=Path(args.audit_db).resolve(strict=True);dst=Path(args.outbox_db).resolve()
    if src==dst or (dst.exists() and os.path.samefile(src,dst)):raise ValueError("SEPARATE_LEDGER_REQUIRED")
    if args.action in ("review-ready","approve-continuation"):
        from contextlib import nullcontext
        apply=args.action=="approve-continuation"
        if args.at is None or not dst.is_file():raise ValueError("EXISTING_ROW_REQUIRED")
        if apply and (os.getenv("QT_HQ_CONTINUATION_ENABLED")!="1" or not args.digest or not args.approval_ref):
            raise ValueError("CONTINUATION_DISABLED")
        with core.locked(dst) if apply else nullcontext():
            reader=audit.open_readonly(src)
            db=sqlite3.connect(dst.as_uri()+"?mode=rw",uri=True) if apply else audit.open_readonly(dst)
            db.row_factory=sqlite3.Row
            try:
                reader.execute("BEGIN")
                if apply:
                    init(db)
                    result=approve_continuation(db,reader,args.at,args.digest,args.approval_ref,int(time.time()))
                else:
                    db.execute("BEGIN")
                    result=review_ready(db,reader,args.at,int(time.time()))
                print(core.canonical(result))
            finally:reader.close();db.close()
        return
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
            reader=audit.open_readonly(src)
            try:
                reader.execute("BEGIN")
                delivery=publish(db,hq.GitHub(local.read_key(args.token_file).decode("ascii")),args.publisher_id,now,source=reader)
                print(core.canonical({"delivery":delivery,"execution_authorized":False}))
            finally:reader.close()
        finally:db.close()
if __name__=="__main__":main()
