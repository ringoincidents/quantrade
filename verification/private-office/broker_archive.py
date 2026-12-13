"""Owner-local Toss observations; no order, no cloud transmission.
Credentials and snapshots are isolated from Chart Lab on the existing LUKS mount.
"""
import os, sys, stat, json, hashlib, fcntl, getpass, tempfile, subprocess
from pathlib import Path
from datetime import datetime,timezone
from zoneinfo import ZoneInfo
MOUNT=Path("/mnt/qt-chart-lab")
ROOT=MOUNT/"broker-private"
IMAGE=Path("/var/lib/qt-chart-lab/storage.luks")
KST=ZoneInfo("Asia/Seoul")

def require(ok):
    if not ok:raise ValueError("PRIVATE_STORAGE_LOCKED_OR_UNVERIFIED")

def check(create=False):
    require(os.geteuid()==0 and MOUNT.resolve()==MOUNT)
    rows=[l.split(" - ",1) for l in Path("/proc/self/mountinfo").read_text().splitlines() if " - " in l]
    rows=[(a.split(),b.split()) for a,b in rows if a.split()[4]==str(MOUNT)]
    require(len(rows)==1)
    a,b=rows[0];s=MOUNT.stat()
    require(a[3]=="/" and b[0]=="ext4" and "rw" in a[5].split(","))
    require(a[2]==f"{os.major(s.st_dev)}:{os.minor(s.st_dev)}" and s.st_uid==0 and not s.st_mode&0o022)
    uuid=subprocess.run(["cryptsetup","luksUUID",str(IMAGE)],capture_output=True,text=True,check=True,timeout=5).stdout.strip().replace("-","")
    import re
    require(re.fullmatch("[a-f0-9]{32}",uuid))
    require(Path("/sys/dev/block",a[2],"dm/uuid").read_text().strip().startswith("CRYPT-LUKS2-"+uuid+"-"))
    if create:ROOT.mkdir(mode=0o700,exist_ok=True)
    q=ROOT.lstat()
    require(ROOT.resolve()==ROOT and stat.S_ISDIR(q.st_mode) and q.st_dev==s.st_dev and q.st_uid==0 and stat.S_IMODE(q.st_mode)==0o700)
    return ROOT

def private_file(path):
    s=path.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_uid==0 and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1 and s.st_dev==ROOT.stat().st_dev)
    return path

def atomic(path,raw):
    check()
    fd,tmp=tempfile.mkstemp(prefix=".qt-",dir=ROOT)
    try:
        with os.fdopen(fd,"wb") as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
        os.link(tmp,path)
        os.unlink(tmp)
        d=os.open(ROOT,os.O_DIRECTORY)
        try:os.fsync(d)
        finally:os.close(d)
        require(private_file(path).read_bytes()==raw)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def setup():
    check(create=True)
    p=ROOT/"credentials.json"
    if p.exists():
        private_file(p)
        print("QT_BROKER_CREDENTIALS_ALREADY_SET");return
    require(sys.stdin.isatty())
    a=getpass.getpass("TOSS CLIENT ID: ")
    b=getpass.getpass("TOSS CLIENT SECRET: ")
    require(all(0<len(x)<=4096 and x.isprintable() for x in (a,b)))
    atomic(p,canon({"client_id":a,"client_secret":b}))
    print("QT_BROKER_CREDENTIALS_SET")

def run():
    # The local publisher only reads receipts. Import network dependencies
    # exclusively on the collection path, before consuming the attempt.
    from broker_reader import BrokerReader, TLSDirectTransport
    check()
    day=datetime.now(KST).date().isoformat()
    archive=ROOT/(day+".json")
    marker=ROOT/(day+".attempt")
    fd=os.open(ROOT/"refresh.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"r+") as lock:
        private_file(ROOT/"refresh.lock")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if archive.exists():
            verify(archive)
            print("QT_BROKER_ALREADY_ARCHIVED");return
        if marker.exists():
            private_file(marker)
            raise ValueError("DAILY_ATTEMPT_ALREADY_USED")
        creds=json.loads(private_file(ROOT/"credentials.json").read_bytes())
        require(set(creds)=={"client_id","client_secret"})
        atomic(marker,canon({"date":day,"state":"ATTEMPT_STARTED"}))
        transport=TLSDirectTransport()
        try:
            reader=BrokerReader(transport,creds["client_id"],creds["client_secret"])
            result=reader.refresh()
            require(result["source"]=="TOSS_REST" and result["decision_authorized"] is False and result["order_authorized"] is False)
            body=canon(result);source_sha=hashlib.sha256(body).hexdigest()
            atomic(archive,canon({"sha256":source_sha,"observation":result}))
            verify(archive)
            print("QT_BROKER_ARCHIVED INTEGRITY_PASS order_authorized=false",flush=True)
            # Optional bounded extension; failure never invalidates the
            # already archived account snapshot, no token reissue or retry.
            if os.getenv("QT_ORDER_READ_ENABLED")=="1":
                try:
                    import time
                    from ordinary_order_read import collect
                    packet=collect(reader,reader.account_ids,now=datetime.now(timezone.utc),sleep=time.sleep)
                    packet["broker_sha256"]=source_sha
                    require(datetime.fromisoformat(packet["observed_at"]).astimezone(KST).date().isoformat()==day)
                    raw=canon(packet)
                    atomic(ROOT/("ordinary-orders-"+day+".json"),canon({"sha256":hashlib.sha256(raw).hexdigest(),"orders":packet}))
                    print("QT_ORDINARY_ORDERS_ARCHIVED REFERENCE_ONLY order_authorized=false",flush=True)
                except Exception:
                    print("QT_ORDINARY_ORDERS_BLOCKED snapshot_retained=true",flush=True)
            if os.getenv("QT_HELD_CANDLES_ENABLED")=="1" and not reader.fatal:
                try:
                    import time
                    from held_candles import collect
                    packet=collect(reader,result,now=datetime.now(timezone.utc),sleep=time.sleep)
                    packet["broker_sha256"]=source_sha
                    require(datetime.fromisoformat(packet["observed_at"]).astimezone(KST).date().isoformat()==day)
                    raw=canon(packet)
                    atomic(ROOT/("held-candles-"+day+".json"),canon({"sha256":hashlib.sha256(raw).hexdigest(),"candles":packet}))
                    print("QT_HELD_CANDLES_ARCHIVED REFERENCE_ONLY order_authorized=false",flush=True)
                except Exception:
                    print("QT_HELD_CANDLES_BLOCKED snapshot_retained=true",flush=True)
        finally:transport.close()

def verify(path):
    check()
    x=json.loads(private_file(path).read_bytes())
    require(set(x)=={"sha256","observation"} and hashlib.sha256(canon(x["observation"])).hexdigest()==x["sha256"])
    require(x["observation"]["source"]=="TOSS_REST" and x["observation"]["decision_authorized"] is False and x["observation"]["order_authorized"] is False)

def main():
    os.umask(0o077)
    if sys.argv[1:]==["--check"]:check(create=True);print("QT_BROKER_STORAGE_PASS")
    elif sys.argv[1:]==["--setup"]:setup()
    elif sys.argv[1:]==["--run"]:run()
    elif sys.argv[1:]==["--verify"]:
        check()
        paths=sorted(ROOT.glob("????-??-??.json"))
        require(bool(paths))
        for p in paths:verify(p)
        print("QT_BROKER_ARCHIVE_INTEGRITY_PASS",len(paths))
    else:raise ValueError("INVALID_MODE")
if __name__=="__main__":
    try:main()
    except Exception as e:
        # Never expose provider responses, credentials, positions or account IDs.
        reason=str(e)
        allowed={"PRIVATE_STORAGE_LOCKED_OR_UNVERIFIED","DAILY_ATTEMPT_ALREADY_USED","EGRESS_MISMATCH","TOKEN_SCHEMA_INVALID","CREDENTIALS_MISSING","REFRESH_BUSY","BROKER_HTTP_401","BROKER_HTTP_403","BROKER_HTTP_429","TRANSPORT_OR_PARSE_ERROR"}
        print("QT_BROKER_BLOCKED",reason if reason in allowed else type(e).__name__,flush=True)
        sys.exit(2)
