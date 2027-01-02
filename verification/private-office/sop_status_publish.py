"""Project verified local work into a small root-owned runtime status file.
No position names, prices, values, raw evidence, IDs, or credentials exported.
"""
import os,stat,grp,tempfile,time,sqlite3
from pathlib import Path
from datetime import datetime,timedelta
import broker_archive as a
import broker_daily_work as daily
import sop_status_transport as s
ROOT=Path("/run/qt-sop-status")
FILE=ROOT/"status.json"
def build(now):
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
    return s.validate(b,now)
def publish(body):
    gid=grp.getgrnam("qt-chart-lab").gr_gid
    ROOT.mkdir(mode=0o750,exist_ok=True)
    q=ROOT.lstat()
    if not stat.S_ISDIR(q.st_mode) or q.st_uid!=0 or ROOT.resolve()!=ROOT or q.st_mode&0o022:raise ValueError("STATUS_DIRECTORY")
    os.chown(ROOT,0,gid);os.chmod(ROOT,0o750)
    fd,tmp=tempfile.mkstemp(dir=ROOT,prefix=".status-")
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(s.canon(body));f.flush();os.fsync(f.fileno());os.fchown(f.fileno(),0,gid);os.fchmod(f.fileno(),0o640)
        os.replace(tmp,FILE)
        d=os.open(ROOT,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)
if __name__=="__main__":
    os.umask(0o077)
    try:publish(build(int(time.time())));print("QT_SOP_STATUS_PUBLISHED",flush=True)
    except Exception as e:print("QT_SOP_STATUS_BLOCKED",type(e).__name__,flush=True);raise SystemExit(2)
