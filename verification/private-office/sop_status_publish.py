"""Project verified local work into a small root-owned runtime status file.
No position names, prices, values, raw evidence, IDs, or credentials exported.
"""
import os,stat,grp,tempfile,time,sqlite3,json,hashlib
from pathlib import Path
from datetime import datetime,timedelta
if __name__=="__main__":
    # ExecStartPost inherits the runner's PYTHONPATH, which may be older.
    import sys
    release=Path(__file__).resolve().parents[2]
    sys.path[:0]=[str(release/path) for path in
                  ("verification/private-office", "", "research/market_data_vault", "research/qt_mri")]
import broker_archive as a
import broker_daily_work as daily
import sop_status_transport as s
ROOT=Path("/run/qt-sop-status")
FILE=ROOT/"status.json"
def build_snapshot(now):
    a.check()
    day=datetime.fromtimestamp(now,a.KST).date()
    report=None;at=None
    for i in range(7):
        d=(day-timedelta(days=i)).isoformat()
        paths=list(a.ROOT.glob("daily-work-"+d+"-*.json"))
        if not paths:continue
        p=max(paths,key=lambda p:p.stat().st_mtime_ns)
        o=daily.read_private(p,"review")
        r=o["review"]
        if r["schema"]!="QT-LOCAL-DAILY-WORK-v1" or r["date"]!=d or r["order_authorized"] is not False or r["decision_authorized"] is not False:
            raise ValueError("REPORT_SCOPE")
        if p.name!="daily-work-"+d+"-"+o["sha256"]+".json":raise ValueError("REPORT_NAME")
        if "departmental_outputs" not in r:continue
        report=r;at=int(p.stat().st_mtime);break
    db=a.private_file(a.ROOT/"institutional-work.sqlite")
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5) as conn:
        if conn.execute("PRAGMA quick_check(1)").fetchone()[0]!="ok":raise ValueError("DB_INTEGRITY")
        n=conn.execute("SELECT count(*) FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT'").fetchone()[0]
    b={"schema":s.SCHEMA,"generated_at":now,"report_at":at,"issuer_count":0,"reference_cells":0,"required_cells":0,
       "roles":{r:"UNAVAILABLE" for r in s.ROLES},"attempt_count":n,"accepted":0,"order_authorized":False}
    if report is not None:
        c=report["coverage"]
        b.update({k:c[k] for k in ("issuer_count","reference_cells","required_cells")})
        b["roles"]={r:report["departmental_outputs"][r]["state"] for r in s.ROLES}
    return s.validate(b,now),report

def build(now):return build_snapshot(now)[0]

def report_summary(report,base):
    """Explicitly redact everything except fixed blocker codes and timestamps."""
    if report is None:return None
    if report["schema"]!="QT-LOCAL-DAILY-WORK-v1" or report["state"]!="REFERENCE_ONLY_BLOCKED_DECISION" or any(report[k] is not False for k in ("decision_authorized","order_authorized")):raise ValueError("REPORT_SCOPE")
    def codes(items):
        if not isinstance(items,list) or len(items)>100000:raise ValueError("REPORT_BLOCKERS")
        allowed=sorted({x for x in items if isinstance(x,str) and x in s.REPORT_CODES})
        other=sum(not isinstance(x,str) or x not in s.REPORT_CODES for x in items)
        return {"codes":allowed,"other_count":other}
    ds=report["departmental_outputs"]
    if set(ds)!=set(s.ROLES):raise ValueError("REPORT_ROLES")
    rows={}
    for role,x in ds.items():
        if any(x[k] is not False for k in ("accepted","independent_review","decision_authorized","order_authorized")):raise ValueError("REPORT_AUTHORITY")
        rows[role]={"state":x["state"],"missing":codes(x["missing"])}
    at=datetime.fromisoformat(ds["CLI"]["facts"]["snapshot_at"])
    if at.utcoffset() is None:raise ValueError("REPORT_OBSERVATION_TIME")
    market=report["market_sha256"]
    if market is not None and (not isinstance(market,str) or len(market)!=64 or any(c not in "0123456789abcdef" for c in market)):raise ValueError("REPORT_MARKET_HASH")
    return s.validate_report({"report_at":base["report_at"],"date":report["date"],"state":report["state"],
        "broker_observation_at":int(at.timestamp()),"market_archive_present":market is not None,
        "blockers":codes(report["blockers"]),"departments":rows,"decision_authorized":False,"order_authorized":False},base)

# Malformed nested JSON is row-local. Database and global chain failures
# remain fatal even when the caller requests a degraded projection.
ROW_ERRORS=(ValueError,TypeError,KeyError,IndexError,AttributeError,OverflowError,RecursionError)

def attempts(conn,now,*,rejected=None):
    """Local attempt/result binding; no private payload, ID or start event exported."""
    rows=conn.execute("""SELECT a.artifact_id,a.work_order_id,a.metadata_json,w.issuer_type,w.status,w.constraints_json
        FROM artifacts a LEFT JOIN work_orders w ON w.work_order_id=a.work_order_id
        WHERE a.artifact_type='SOP_REFERENCE_ATTEMPT'
        ORDER BY a.created_at DESC,a.artifact_id DESC LIMIT 20""").fetchall()
    out=[]
    for aid,wid,raw,issuer,state,constraints in rows:
        try:
            if issuer!="SOP_REFERENCE" or state!="BLOCKED":raise ValueError("ATTEMPT_WORK")
            p=json.loads(raw);o=json.loads(constraints)["occurrence"]
            if (p["schema"]!="QT-SOP-ATTEMPT-v1" or (p["role"],p["receiver"],p["sop_key"])!=(o["owner"],o["receiver"],o["key"])
                    or any(p[k] is not False for k in ("order_authorized","decision_authorized","handoff_accepted","independent_review"))):
                raise ValueError("ATTEMPT_SCOPE")
            events=conn.execute("""SELECT payload FROM ledger_events WHERE aggregate_type='WorkOrder'
                AND aggregate_id=? AND event_type='SOP_REFERENCE_ATTEMPT_RECORDED'""",(wid,)).fetchall()
            matched=[json.loads(x[0]) for x in events if json.loads(x[0]).get("artifact_id")==aid]
            if len(matched)!=1 or matched[0].get("result_sha256")!=hashlib.sha256(raw.encode()).hexdigest() or matched[0].get("state")!=p["state"] or matched[0].get("handoff_accepted") is not False:
                raise ValueError("ATTEMPT_LEDGER_BINDING")
            checked=datetime.fromisoformat(p["checked_at"])
            if checked.utcoffset() is None or not 0<=checked.timestamp()<=now:raise ValueError("ATTEMPT_TIME")
            if p["role"] not in s.ROLES or p["state"] not in s.ATTEMPT_STATES:raise ValueError("ATTEMPT_ENUM")
            out.append({"role":p["role"],"state":p["state"],"checked_at":int(checked.timestamp())})
        except ROW_ERRORS:
            if rejected is None:raise
            rejected.append(1)
    return sorted(out,key=lambda x:x["checked_at"],reverse=True)
def execution_rows(conn,now,*,rejected=None):
    """Project local ledger-recorded starts and terminals, never liveness."""
    from sop_execution import check_start, check_result, recovery_record
    starts=conn.execute("""SELECT aggregate_id,payload,occurred_at,ledger_id FROM ledger_events
        WHERE aggregate_type='SOPExecution' AND event_type='SOP_EXECUTION_STARTED'
        ORDER BY ledger_id DESC LIMIT 10""").fetchall()
    out=[]
    def stamp(value):
        at=datetime.fromisoformat(value)
        if at.utcoffset() is None or not 0<=int(at.timestamp())<=now:raise ValueError("EXECUTION_TIME")
        return int(at.timestamp())
    for run_id, raw, at, start_id in starts:
        try:
            p = json.loads(raw)
            occurrence = check_start(conn, p, at)
            events = conn.execute("""SELECT event_type,payload,occurred_at,ledger_id FROM ledger_events
                WHERE aggregate_type='SOPExecution' AND aggregate_id=? ORDER BY ledger_id""", (run_id,)).fetchall()
            if len(events) not in (1, 2) or tuple(events[0]) != ("SOP_EXECUTION_STARTED", raw, at, start_id):
                raise ValueError("EXECUTION_SEQUENCE")
            start = stamp(at)
            row = {"role": p["role"], "state": "END_UNCONFIRMED_STALE" if now-start>s.UNRESOLVED_AFTER else "START_ONLY",
                   "started_at": start, "ended_at": None}
            if len(events) == 2:
                event, terminal_raw, terminal_at, terminal_id = events[1]
                q = json.loads(terminal_raw)
                if any(q.get(k) != v for k, v in p.items()):
                    raise ValueError("EXECUTION_BINDING")
                if event == "SOP_EXECUTION_RECONCILED":
                    # An orphan classification is not proof of an actual end.
                    if stamp(terminal_at)-start <= s.UNRESOLVED_AFTER:
                        raise ValueError("EXECUTION_RECOVERY_TIME")
                    if q != recovery_record(conn, p, occurrence, start_id, at):
                        raise ValueError("EXECUTION_RECOVERY_SCOPE")
                elif event == "SOP_EXECUTION_FAILED" and q == p:
                    row.update(state="FAILED", ended_at=stamp(terminal_at))
                elif event == "SOP_EXECUTION_RECORDED" and set(q) == set(p) | {"artifact_id", "state"}:
                    receipt_id = check_result(conn, p, occurrence, start_id, at, q["artifact_id"], q["state"])
                    if receipt_id >= terminal_id:
                        raise ValueError("EXECUTION_SEQUENCE")
                    row.update(state=q["state"], ended_at=stamp(terminal_at))
                else:
                    raise ValueError("EXECUTION_TERMINAL")
            s.validate_execution([row],{"generated_at":now})
            out.append(row)
        except ROW_ERRORS:
            if rejected is None:raise
            rejected.append(1)
    return sorted(out,key=lambda x:x["started_at"],reverse=True)
def verify_projection_ledger(conn):
    # Reuse the canonical verifier on the existing read-only snapshot;
    # do not instantiate a kernel (which would initialize/write the DB).
    from types import SimpleNamespace
    from quantrade.institutional.service import InstitutionalKernel
    previous=conn.row_factory
    try:
        conn.row_factory=sqlite3.Row
        if not InstitutionalKernel.verify_ledger_chain(SimpleNamespace(conn=conn)):raise ValueError("LEDGER_INTEGRITY")
    finally:conn.row_factory=previous

def build_v2(base,now,*,report=None,include_report=False,include_execution=False):
    db=a.private_file(a.ROOT/"institutional-work.sqlite")
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        if conn.execute("PRAGMA quick_check(1)").fetchone()[0]!="ok":raise ValueError("DB_INTEGRITY")
        verify_projection_ledger(conn)
        count=conn.execute("SELECT count(*) FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT'").fetchone()[0]
        if count!=base["attempt_count"]:raise ValueError("ATTEMPT_SNAPSHOT_CHANGED")
        bad_attempts=[];bad_execution=[]
        rows=attempts(conn,now,rejected=bad_attempts)
        if len(rows)+len(bad_attempts)!=min(count,20):raise ValueError("ATTEMPT_COVERAGE")
        executions=execution_rows(conn,now,rejected=bad_execution) if include_execution else None
        selected_execution=min(10,conn.execute("SELECT count(*) FROM ledger_events WHERE aggregate_type='SOPExecution' AND event_type='SOP_EXECUTION_STARTED'").fetchone()[0]) if include_execution else 0
        if include_execution and len(executions)+len(bad_execution)!=selected_execution:raise ValueError("EXECUTION_COVERAGE")
    quality={"attempts_rejected":len(bad_attempts),"execution_rejected":len(bad_execution),"report_rejected":False}
    body={"schema":s.SCHEMA_V2,"base":base,"attempts":rows,"quality":quality}
    if include_report:
        try:body["report"]=report_summary(report,base)
        except ROW_ERRORS:body["report"]=None;quality["report_rejected"]=True
    if include_execution:body["execution"]=executions
    return s.validate_v2(body,now)
def publish(body,target=FILE):
    if target not in (FILE,ROOT/"status-v2.json"):raise ValueError("STATUS_TARGET")
    gid=grp.getgrnam("qt-chart-lab").gr_gid
    ROOT.mkdir(mode=0o750,exist_ok=True)
    q=ROOT.lstat()
    if not stat.S_ISDIR(q.st_mode) or q.st_uid!=0 or ROOT.resolve()!=ROOT or q.st_mode&0o022:raise ValueError("STATUS_DIRECTORY")
    os.chown(ROOT,0,gid);os.chmod(ROOT,0o750)
    fd,tmp=tempfile.mkstemp(dir=ROOT,prefix=".status-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(s.canon(body));f.flush();os.fsync(f.fileno());os.fchown(f.fileno(),0,gid);os.fchmod(f.fileno(),0o640)
        os.replace(tmp,target)
        d=os.open(ROOT,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
if __name__=="__main__":
    os.umask(0o077)
    try:
        now=int(time.time());base,report=build_snapshot(now);publish(base)
        print("QT_SOP_STATUS_PUBLISHED",flush=True)
        if os.environ.get("QT_SOP_STATUS_V2_ENABLED")=="1":
            packet=build_v2(base,now,report=report,include_report=os.environ.get("QT_SOP_REPORT_SUMMARY_ENABLED")=="1",include_execution=os.environ.get("QT_SOP_EXECUTION_ENABLED")=="1")
            publish(packet,ROOT/"status-v2.json")
            if any(packet["quality"].values()):
                print("QT_SOP_STATUS_V2_DEGRADED",s.canon(packet["quality"]).decode(),flush=True)
                raise SystemExit(2)
            print("QT_SOP_STATUS_V2_PUBLISHED",flush=True)
    except Exception as e:print("QT_SOP_STATUS_BLOCKED",type(e).__name__,flush=True);raise SystemExit(2)
