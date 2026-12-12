"""Stage A isolated public service cycle. Never operates on original duty DB.
Existing scheduler, collectors, vault, assurance, audit and projection reused.
No automatic delivery, paid call, policy activation, or personal data.
"""
import argparse,os,sys,time,json,stat,fcntl
from pathlib import Path
from datetime import datetime,timezone
import duty as core
import public_duty as pub
import archive_dispatch as archive
import office_projection as projection
import operations_audit as audit
def require(ok,code):
    if not ok:raise ValueError(code)
def root_path(path):
    p=Path(path)
    require(p.is_absolute() and p==p.resolve() and p.name.startswith("qt-stage-a-") and not any((x/".git").exists() for x in p.parents),"STAGE_ROOT")
    st=p.stat();require(st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,"STAGE_PERMISSIONS")
    return p
def cycle(root,now,environment,*,loader=None):
    root=root_path(root)
    require(environment in ("SCENARIO","PUBLIC_REFERENCE"),"ENVIRONMENT")
    require((environment=="SCENARIO" and loader is not None) or (environment=="PUBLIC_REFERENCE" and loader is None and os.environ.get("QT_STAGE_A_PUBLIC_ENABLED")=="1"),"SOURCE_AUTHORITY")
    # A root is permanently scoped; never mix a fixture with public observations.
    for name in ("stage.lock","environment","public.sqlite","public.sqlite.lock","audit.sqlite","duty.json"):
        f=root/name
        if f.exists() or f.is_symlink():
            st=f.lstat();require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600,"STAGE_FILE")
    lockfd=os.open(root/"stage.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(lockfd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        mode=root/"environment"
        if not mode.exists():
            fd=os.open(mode,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,"w") as f:f.write(environment);f.flush();os.fsync(f.fileno())
        require(mode.is_file() and not mode.is_symlink() and mode.read_text()==environment,"ENVIRONMENT_MISMATCH")
        for name in ("treasury","bls"):
            d=root/name;d.mkdir(mode=0o700,exist_ok=True);require(d==d.resolve() and d.stat().st_uid==os.getuid() and stat.S_IMODE(d.stat().st_mode)==0o700,"ARCHIVE_DIR")
        # SQLite creation must not depend on caller umask. Pre-create only new staged files.
        for name in ("public.sqlite","audit.sqlite"):
            f=root/name
            if not f.exists():
                fd=os.open(f,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600);os.close(fd)
        config={"QT_PUBLIC_ARCHIVE_ENABLED":"1","QT_PUBLIC_ARCHIVE_ROOT":str(root)}
        prior={k:os.environ.get(k) for k in config};os.environ.update(config)
        try:
            with core.locked(root/"public.sqlite"):
                db=core.open_db(root/"public.sqlite",journal_mode="DELETE")
                try:
                    pub.init(db);result=pub.tick(db,now,loader or pub.collect,clock=None if loader else time.time)
                    if environment=="SCENARIO" and db.execute("SELECT 1 FROM sqlite_master WHERE type=\x27table\x27 AND name=\x27research_reference_plans\x27").fetchone():
                        import research_ledger
                        research_ledger.expire(db,datetime.fromtimestamp(now,timezone.utc).isoformat())
                    finished=now if loader else int(time.time())
                    view=projection.project(db,finished,environment)
                    projection.write(root/"duty.json",view,finished)
                finally:db.close()
            ro=audit.open_readonly(root/"public.sqlite")
            try:ro.execute("BEGIN");assessment=audit.audit(ro,finished)
            finally:ro.close()
            audit.save(root/"audit.sqlite",assessment)
            return {"state":"STAGE_A_CYCLE_RECORDED","environment":environment,"projection_sha":projection.contract.digest(view),"audit_state":assessment["state"],"trade_authorized":False,"deployment_authorized":False}
        finally:
            for k,v in prior.items():
                if v is None:os.environ.pop(k,None)
                else:os.environ[k]=v
    finally:os.close(lockfd)
def main():
    p=argparse.ArgumentParser();p.add_argument("--root",required=True);p.add_argument("action",choices=("tick","status"));a=p.parse_args();os.umask(0o077)
    root=root_path(a.root)
    if a.action=="status":
        v=projection.contract.read(root/"duty.json",os.getuid())
        ro=audit.open_readonly(root/"audit.sqlite")
        try:
            row=ro.execute("SELECT at,body,digest FROM audits ORDER BY at DESC LIMIT 1").fetchone()
            require(row is not None,"AUDIT_MISSING")
            av=audit.verified(row[1],row[2]);require(av["checked_at"]==row[0],"AUDIT_TIME")
        finally:ro.close()
        print(json.dumps({"environment":v["environment"],"freshness":v["freshness_state"],"audit_state":av["state"],"audit_at":av["checked_at"],"trade_authorized":False}))
    else:
        print(json.dumps(cycle(root,int(time.time()),"PUBLIC_REFERENCE")))
if __name__=="__main__":main()
