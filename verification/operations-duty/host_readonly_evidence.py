"""Read-only local operator evidence. Fixed commands only; no remote requests, DB writes,
credentials, raw logs, process names, IPs or arbitrary paths. Linux / systemd.
Current interval is not historical p95 or a billing statement.
"""
import argparse,json,os,re,sqlite3,stat,subprocess,time
from pathlib import Path
TIMERS=("qt-public-duty.timer","qt-operations-audit.timer","qt-audit-hq-prepare.timer")
UNITS=TIMERS+tuple(x.replace(".timer",".service") for x in TIMERS)+("qt-stage-a-runtime.service","squid.service")
STATES={"active","inactive","failed","activating","deactivating","reloading","maintenance","not-found","unknown","loaded","masked","running","dead","waiting","exited","success","exit-code","timeout","signal","resources","oom-kill","start-limit-hit","protocol","watchdog","core-dump","dependency","skipped"}
PROPERTIES=("ActiveState","SubState","LoadState","Result","ExecMainStatus","MemoryCurrent","MemoryPeak","MemoryMax","CPUUsageNSec","CPUQuotaPerSecUSec","TasksCurrent","NRestarts","LastTriggerUSecMonotonic")
def integer(v):
    return int(v) if isinstance(v,str) and re.fullmatch(r"[0-9]{1,20}",v) else None
def command(args):
    return subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=4,check=False,env={"PATH":"/usr/bin:/bin","LC_ALL":"C"}).stdout
def units():
    out={}
    for u in UNITS:
        try:
            v=dict(l.split("=",1) for l in command(["/usr/bin/systemctl","show",u,*["--property="+k for k in PROPERTIES]]).splitlines() if "=" in l)
            out[u]={k:(v.get(k) if v.get(k) in STATES else integer(v.get(k))) for k in PROPERTIES if k!="CPUQuotaPerSecUSec"}
            q=v.get("CPUQuotaPerSecUSec","")
            out[u]["CPUQuotaPerSecUSec"]=q if re.fullmatch(r"[0-9]+(?:us|ms|s)",q) else None
        except (OSError,subprocess.SubprocessError):out[u]={"ActiveState":"unknown"}
    return out
def memory(raw):
    v={}
    for l in raw.splitlines():
        k,_,rest=l.partition(":")
        if k in ("MemTotal","MemAvailable","SwapTotal","SwapFree"):
            v[k]=int(rest.split()[0])*1024
    return v
def cpu(raw):
    x=list(map(int,raw.splitlines()[0].split()[1:9]))
    if len(x)!=8:raise ValueError("CPU")
    return sum(x),x[3]+x[4],x[7]
def traffic(raw):
    rx=tx=0
    for l in raw.splitlines()[2:]:
        name,_,v=l.partition(":")
        if name.strip()=="lo" or not v:continue
        a=list(map(int,v.split()))
        if len(a)!=16:raise ValueError("NET")
        rx+=a[0];tx+=a[8]
    return rx,tx
def sample():
    return {"at":time.time(),"mono":time.monotonic(),"cpu":cpu(Path("/proc/stat").read_text()),"net":traffic(Path("/proc/net/dev").read_text()),"memory":memory(Path("/proc/meminfo").read_text())}
def delta(a,b):
    dt=b["mono"]-a["mono"];total=b["cpu"][0]-a["cpu"][0];idle=b["cpu"][1]-a["cpu"][1];steal=b["cpu"][2]-a["cpu"][2]
    require=dt>0 and total>0 and 0<=idle<=total and 0<=steal<=total
    return {"seconds":round(dt,2),"cpu_busy_pct":round(100*(total-idle)/total,2) if require else None,"cpu_steal_pct":round(100*steal/total,2) if require else None,
        "rx_bytes":b["net"][0]-a["net"][0] if b["net"][0]>=a["net"][0] else None,"tx_bytes":b["net"][1]-a["net"][1] if b["net"][1]>=a["net"][1] else None,
        "memory":b["memory"]}
def disk(path):
    s=os.statvfs(path);return {"total_bytes":s.f_blocks*s.f_frsize,"available_bytes":s.f_bavail*s.f_frsize}
def spool(path):
    # Read-only, do not open WAL DB if SQLite would create sidecar files.
    p=Path(path)
    if not p.is_file() or p.is_symlink():return {"state":"UNKNOWN"}
    if Path(str(p)+"-wal").exists() or Path(str(p)+"-shm").exists():return {"state":"UNKNOWN_WAL"}
    try:
        with p.open("rb") as f:
            h=f.read(100)
        if len(h)<100 or h[:16]!=b"SQLite format 3\x00" or h[18:20]!=b"\x01\x01":return {"state":"UNKNOWN_FORMAT_OR_WAL"}
        db=sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=1)
        try:
            db.execute("PRAGMA query_only=ON");db.execute("BEGIN")
            out={"state":"READ_ONLY"}
            tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "public_jobs" in tables:
                out["jobs"]={}
                for sop in ("UST_PAR","BLS_V1"):
                    r=db.execute("SELECT due,state,attempted,finished FROM public_jobs WHERE sop=? ORDER BY due DESC LIMIT 1",(sop,)).fetchone()
                    out["jobs"][sop]=None if r is None else {"due":r[0] if type(r[0]) is int else None,"state":r[1] if r[1] in ("READY","RUNNING","COLLECTED","BLOCKED","MISSED") else "UNKNOWN","attempted":r[2] if type(r[2]) is int else None,"finished":r[3] if type(r[3]) is int else None}
            if "public_reports" in tables:out["latest_report_hour"]=db.execute("SELECT MAX(hour) FROM public_reports").fetchone()[0]
            if "hq_outbox" in tables:
                out["hq_unknown"]=db.execute("SELECT count(*) FROM hq_outbox WHERE state='DELIVERY_UNKNOWN'").fetchone()[0]
                out["hq_latest_sent_hour"]=db.execute("SELECT MAX(hour) FROM hq_outbox WHERE state='SENT'").fetchone()[0]
            if "audit_hq_outbox" in tables:out["audit_hq_unknown"]=db.execute("SELECT count(*) FROM audit_hq_outbox WHERE state='DELIVERY_UNKNOWN'").fetchone()[0]
            if "audits" in tables:out["latest_audit_at"]=db.execute("SELECT MAX(at) FROM audits").fetchone()[0]
            return out
        finally:db.close()
    except (OSError,sqlite3.Error,ValueError):return {"state":"UNKNOWN"}
def main():
    p=argparse.ArgumentParser();p.add_argument("--seconds",type=int,default=10,choices=(1,10,30,60));a=p.parse_args()
    first=sample();u=units();time.sleep(a.seconds);last=sample()
    paths={"/var/lib/qt-public-duty/public.sqlite","/srv/qt-stage-a-verification/public.sqlite","/srv/qt-stage-a-verification/audit.sqlite"}
    print(json.dumps({"schema":"QT_HOST_READONLY_EVIDENCE_V1","observed_at":int(last["at"]),"interval":delta(first,last),"disk":disk("/"),"units":u,"spools":{p:spool(p) for p in sorted(paths)},"historical_usage_verified":False,"billing_verified":False,"execution_authorized":False},sort_keys=True))
if __name__=="__main__":main()
