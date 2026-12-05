"""Bounded explicit Stage A transfer; existing spool is read-only.
No automatic retry, no existing timer modifications, no canonical feed.
"""
import argparse,json,os,time,sqlite3,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"verification/private-office"))
import stage_a_transport as t
def send(projection,uid,url,request_key,receipt_key,receipt_path):
    now=int(time.time())
    v=t.p.read(projection,uid,now)
    body={k:v[k] for k in ("schema","environment","generated_at","jobs","periods","hq_unknown","trade_authorized")}
    if "research" in v:body["research"]=v["research"]
    obj=t.envelope(body,now,request_key)
    # Intent persisted before network. No blind retry on unknown delivery.
    path=Path(receipt_path);t.require(path.is_absolute() and path==path.resolve() and path.parent.stat().st_uid==os.getuid() and path.parent.stat().st_mode&0o777==0o700,"RECEIPT_PATH")
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(t.p.canonical({"state":"ATTEMPT_RECORDED","request_sha":t.p.digest(obj),"projection_sha":obj["projection_sha"],"issued_at":now}));f.flush();os.fsync(f.fileno())
    receipt=t.exchange(url,obj,receipt_key)
    fd=os.open(str(path)+".verified",os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:f.write(t.p.canonical(receipt));f.flush();os.fsync(f.fileno())
    return receipt
def main():
    p=argparse.ArgumentParser()
    for k in ("projection","url","request-key-file","receipt-key-file","receipt-path"):p.add_argument("--"+k,required=True)
    p.add_argument("--uid",required=True,type=int);a=p.parse_args()
    t.require(os.environ.get("QT_STAGE_A_TRANSFER_ENABLED")=="1","DISABLED")
    k1,k2=t.read_key(a.request_key_file),t.read_key(a.receipt_key_file);t.require(k1!=k2,"DIRECTIONAL_KEYS")
    print(json.dumps(send(a.projection,a.uid,a.url,k1,k2,a.receipt_path)))
if __name__=="__main__":main()
