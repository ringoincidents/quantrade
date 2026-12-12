"""Project verified local work into a small root-owned runtime status file.
No position names, prices, values, raw evidence, IDs, or credentials exported.
"""
import os,stat,grp,tempfile,time,sqlite3,json,hashlib
from pathlib import Path
from datetime import datetime,timedelta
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

def attempts(conn,now):
    """Local attempt/result binding; no private payload, ID or start event exported."""
    rows=conn.execute("""SELECT a.artifact_id,a.work_order_id,a.metadata_json,w.issuer_type,w.status,w.constraints_json
        FROM artifacts a JOIN work_orders w ON w.work_order_id=a.work_order_id
        WHERE a.artifact_type='SOP_REFERENCE_ATTEMPT'
        ORDER BY a.created_at DESC,a.artifact_id DESC LIMIT 20""").fetchall()
    out=[]
    for aid,wid,raw,issuer,state,constraints in rows:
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
        out.append({"role":p["role"],"state":p["state"],"checked_at":int(checked.timestamp())})
    return sorted(out,key=lambda x:x["checked_at"],reverse=True)
def build_v2(base,now,*,report=None,include_report=False):
    db=a.private_file(a.ROOT/"institutional-work.sqlite")
    with sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=5) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        if conn.execute("PRAGMA quick_check(1)").fetchone()[0]!="ok":raise ValueError("DB_INTEGRITY")
        count=conn.execute("SELECT count(*) FROM artifacts WHERE artifact_type='SOP_REFERENCE_ATTEMPT'").fetchone()[0]
        if count!=base["attempt_count"]:raise ValueError("ATTEMPT_SNAPSHOT_CHANGED")
        rows=attempts(conn,now)
        if len(rows)!=min(count,20):raise ValueError("ATTEMPT_COVERAGE")
    body={"schema":s.SCHEMA_V2,"base":base,"attempts":rows}
    if include_report:body["report"]=report_summary(report,base)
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
            publish(build_v2(base,now,report=report,include_report=os.environ.get("QT_SOP_REPORT_SUMMARY_ENABLED")=="1"),ROOT/"status-v2.json")
            print("QT_SOP_STATUS_V2_PUBLISHED",flush=True)
    except Exception as e:print("QT_SOP_STATUS_BLOCKED",type(e).__name__,flush=True);raise SystemExit(2)
