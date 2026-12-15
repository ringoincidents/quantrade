"""Existing public-duty -> Field/Office read model. No extra provider request.
Writes only typed public metadata into an approved, separate projection directory.
"""
import json,os,stat,tempfile
from pathlib import Path
from datetime import datetime,timezone
import handoff
import duty as core
import archive_dispatch
import sys
ROOT=Path(__file__).resolve().parents[2]
for folder in (ROOT/"verification/private-office",ROOT/"research/market_data_vault"):
    if str(folder) not in sys.path:sys.path.append(str(folder))
import public_duty_projection as contract
def project(db,now,environment):
    jobs={}
    for sop in handoff.SOPS:
        row=db.execute("SELECT * FROM public_jobs WHERE sop=? ORDER BY due DESC LIMIT 1",(sop,)).fetchone()
        x={"state":row["state"] if row else "NOT_RUN","due":row["due"] if row else None,"archive":"NOT_VERIFIED","observed_at":None,"source_sha":None,"values":{}}
        if row and row["state"]=="COLLECTED":
            try:
                p=handoff.decode(row,"payload")
                seen=int(datetime.fromisoformat(p["observed_at"]).timestamp())
                if not row["due"]<=row["attempted"]<=seen<=row["finished"]<=now:raise ValueError("TIME")
                v=handoff.checked_observation(p,sop)
                assurance=db.execute("SELECT * FROM duty_handoffs WHERE sop=? AND due=? AND stage='ASSURE'",(sop,row["due"])).fetchone()
                if not assurance or assurance["state"]!="COMPLETED":raise ValueError("ASSURANCE")
                assured=handoff.decode(assurance)
                if assured["input_digest"]!=row["digest"] or assured["observations"]!=v:raise ValueError("ASSURANCE_BINDING")
                a=p.get("archive")
                if a and a["state"]=="ARCHIVE_VERIFIED" and a["raw_sha256"]==p["source_sha256"]:
                    x.update(archive="VERIFIED_LOCAL_READBACK",observed_at=p["observed_at"],source_sha=p["source_sha256"],values={k:{**q,"value":format(__import__("decimal").Decimal(q["value"]),"f")} for k,q in v.items()})
            except (ValueError,KeyError,TypeError,ArithmeticError):x["state"]="CORRUPT"
        jobs[sop]=x
    periods={}
    for kind in ("DAILY","WEEKLY","MONTHLY","QUARTERLY","ANNUAL"):
        row=db.execute("SELECT * FROM duty_period_reports WHERE kind=? ORDER BY period_end DESC LIMIT 1",(kind,)).fetchone()
        if row:
            p=handoff.decode(row)
            if p["kind"]!=kind or p["period_end"]!=row["period_end"]:raise ValueError("PERIOD_BINDING")
            periods[kind]={"end":p["period_end"],"coverage_complete":p["coverage_complete"],"all_completed":p["all_completed"]}
    unknown=None
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='hq_outbox'").fetchone():
        unknown=db.execute("SELECT count(*) FROM hq_outbox WHERE state='DELIVERY_UNKNOWN'").fetchone()[0]
    p={"schema":"QT_PUBLIC_OFFICE_PROJECTION_V1","environment":environment,"generated_at":now,"jobs":jobs,"periods":periods,"hq_unknown":unknown,"trade_authorized":False}
    if environment=="SCENARIO" and db.execute("SELECT 1 FROM sqlite_master WHERE type=\x27table\x27 AND name=\x27research_reference_plans\x27").fetchone():
        import research_ledger
        p["research"]=research_ledger.projection(db,datetime.fromtimestamp(now,timezone.utc).isoformat())
    return contract.validate(p,now)
def write(path,p,now):
    path=Path(path)
    if not path.is_absolute() or path!=path.resolve() or path.name!="duty.json" or any((x/".git").exists() for x in path.parents):raise ValueError("PROJECTION_PATH")
    parent=path.parent.stat()
    if parent.st_uid!=os.getuid() or stat.S_IMODE(parent.st_mode) not in (0o700,0o2750):raise ValueError("PROJECTION_DIRECTORY")
    contract.validate(p,now)
    raw=contract.canonical({"body":p,"sha256":contract.digest(p)})
    if len(raw)>contract.MAX:raise ValueError("PROJECTION_SIZE")
    fd,name=tempfile.mkstemp(prefix=".qt-projection-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as f:
            os.fchmod(f.fileno(),0o640 if parent.st_mode&stat.S_ISGID else 0o600)
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
        fd2=os.open(path.parent,os.O_DIRECTORY)
        try:os.fsync(fd2)
        finally:os.close(fd2)
    finally:
        if os.path.exists(name):os.unlink(name)
def configured(db,now):
    path=os.environ.get("QT_PUBLIC_OFFICE_PROJECTION_FILE")
    if not path:return False
    if os.environ.get("QT_PUBLIC_OFFICE_PROJECTION_ENABLED")!="1":raise ValueError("PROJECTION_DISABLED")
    env=os.environ.get("QT_PUBLIC_OFFICE_PROJECTION_ENV")
    write(path,project(db,now,env),now)
    return True
