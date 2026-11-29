"""Stage A typed public projection transport, separate from HQ work receipts.
Uses existing command_contract HMAC format; durable receiver SQLite is canonical
for transport only. No actual account, trade, policy or Holdings authority.
"""
import json,hmac,os,sqlite3,re,time,ssl,stat
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler,HTTPSHandler,ProxyHandler
import public_duty_projection as p
from command_contract import sign,read_key
from portfolio_projection import require
PATH="/internal/v1/qt-stage-a-projection"
MAX=65536
def signed(body,key):
    require(isinstance(key,bytes) and 32<=len(key)<=128,"KEY")
    return {**body,"signature":sign(body,key)}
def verify(obj,key):
    require(isinstance(obj,dict) and isinstance(obj.get("signature"),str),"SIGNATURE")
    body={k:v for k,v in obj.items() if k!="signature"}
    require(hmac.compare_digest(sign(body,key),obj["signature"]),"SIGNATURE");return body
def envelope(body,now,key):
    p.validate(body,now)
    require(now-body["generated_at"]<=3600,"STALE_PROJECTION")
    return signed({"schema":"QT_STAGE_A_REQUEST_V1","sender":"QT_STAGE_A_VULTR","receiver":"QT_STAGE_A_OFFICE","issued_at":now,"expires_at":now+300,"projection_sha":p.digest(body),"body":body},key)
def database(path):
    path=Path(path)
    require(path.is_absolute() and path==path.resolve() and path.name=="stage-a-receipts.sqlite" and not any((x/".git").exists() for x in path.parents),"PATH")
    st=path.parent.stat();require(st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,"DIRECTORY")
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        st=os.fstat(fd);require(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o600 and st.st_nlink==1,"DATABASE")
    finally:os.close(fd)
    db=sqlite3.connect(path,timeout=5)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS received_projection(environment TEXT PRIMARY KEY,generated INTEGER NOT NULL,sha TEXT NOT NULL,body TEXT NOT NULL)")
    return db
class Receiver:
    def __init__(self,path,request_key,receipt_key,environment):
        require(environment in ("SCENARIO","PUBLIC_REFERENCE") and request_key!=receipt_key,"RECEIVER_SCOPE")
        signed({},request_key);signed({},receipt_key)
        self.path=path;self.request_key=request_key;self.receipt_key=receipt_key;self.environment=environment
    def receive(self,obj,now):
        require(len(p.canonical(obj))<=MAX,"SIZE")
        v=verify(obj,self.request_key)
        require(set(v)=={"schema","sender","receiver","issued_at","expires_at","projection_sha","body"} and v["schema"]=="QT_STAGE_A_REQUEST_V1" and v["sender"]=="QT_STAGE_A_VULTR" and v["receiver"]=="QT_STAGE_A_OFFICE","SCOPE")
        require(type(v["issued_at"]) is int and type(v["expires_at"]) is int and v["issued_at"]<=now<v["expires_at"] and v["expires_at"]-v["issued_at"]==300,"TTL")
        body=p.validate(v["body"],now);sha=p.digest(body)
        require(sha==v["projection_sha"] and body["environment"]==self.environment and body["generated_at"]<=v["issued_at"] and now-body["generated_at"]<=3600,"BODY")
        db=database(self.path)
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                old=db.execute("SELECT generated,sha,body FROM received_projection WHERE environment=?",(self.environment,)).fetchone()
                if old:
                    require(body["generated_at"]>=old[0],"STALE_REPLAY")
                    if body["generated_at"]==old[0]:require(sha==old[1] and p.canonical(body).decode()==old[2],"VERSION_CONFLICT")
                if not old or body["generated_at"]>old[0]:
                    db.execute("INSERT OR REPLACE INTO received_projection VALUES(?,?,?,?)",(self.environment,body["generated_at"],sha,p.canonical(body).decode()))
            return signed({"schema":"QT_STAGE_A_RECEIPT_V1","request_sha":p.digest(obj),"projection_sha":sha,"received_at":now,"state":"DURABLY_RECEIVED","holdings_acceptance_verified":False,"trade_authorized":False},self.receipt_key)
        finally:db.close()
    def view(self,now):
        db=database(self.path)
        try:
            db.execute("PRAGMA query_only=ON");row=db.execute("SELECT generated,sha,body FROM received_projection WHERE environment=?",(self.environment,)).fetchone()
            if not row:return {}
            body=json.loads(row[2]);require(p.digest(body)==row[1] and body["generated_at"]==row[0] and body["environment"]==self.environment,"RECEIVER_INTEGRITY")
            p.validate(body,now)
            return {**body,"freshness_state":"STALE" if now-row[0]>3600 else "RECENT_PROJECTION","projection_age_seconds":now-row[0],"independent_source_verified":False}
        finally:db.close()
def verify_receipt(obj,receipt,key):
    r=verify(receipt,key)
    require(set(r)=={"schema","request_sha","projection_sha","received_at","state","holdings_acceptance_verified","trade_authorized"} and r["schema"]=="QT_STAGE_A_RECEIPT_V1" and r["request_sha"]==p.digest(obj) and r["projection_sha"]==obj["projection_sha"] and obj["issued_at"]<=r["received_at"]<obj["expires_at"] and r["state"]=="DURABLY_RECEIVED" and r["holdings_acceptance_verified"] is False and r["trade_authorized"] is False,"RECEIPT")
    return r
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def exchange(url,obj,key,*,context=None):
    u=urlsplit(url)
    require(u.scheme=="https" and u.hostname and u.hostname.endswith(".up.railway.app") and u.path==PATH and not (u.username or u.password or u.query or u.fragment),"APPROVED_RAILWAY_HTTPS")
    ctx=context or ssl.create_default_context();require(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,"TLS")
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ctx)).open(Request(url,data=p.canonical(obj),headers={"Content-Type":"application/json"},method="POST"),timeout=8) as resp:
        require(resp.status==200 and resp.geturl()==url,"HTTP")
        raw=resp.read(MAX+1)
    require(len(raw)<=MAX,"SIZE");receipt=json.loads(raw);require(p.canonical(receipt)==raw,"CANONICAL");return verify_receipt(obj,receipt,key)

HEALTH_PATH="/internal/v1/qt-stage-a-health"
def health_request(now,nonce,key):
    require(isinstance(nonce,str) and re.fullmatch(r"[a-f0-9]{32}",nonce),"NONCE")
    return signed({"schema":"QT_STAGE_A_HEALTH_REQUEST_V1","nonce":nonce,"issued_at":now,"expires_at":now+60},key)
def health_response(receiver,obj,now):
    v=verify(obj,receiver.request_key)
    require(set(v)=={"schema","nonce","issued_at","expires_at"} and v["schema"]=="QT_STAGE_A_HEALTH_REQUEST_V1" and re.fullmatch(r"[a-f0-9]{32}",v["nonce"]) and type(v["issued_at"]) is int and type(v["expires_at"]) is int and v["issued_at"]<=now<v["expires_at"]==v["issued_at"]+60,"HEALTH_REQUEST")
    p0=receiver.view(now);state=p0["freshness_state"] if p0 else "NOT_RECEIVED"
    return signed({"schema":"QT_STAGE_A_HEALTH_RECEIPT_V1","nonce":v["nonce"],"request_sha":p.digest(obj),"checked_at":now,"state":state,"generated_at":p0.get("generated_at"),"independent_monitor_verified":False,"trade_authorized":False},receiver.receipt_key)
def verify_health(obj,receipt,key):
    v=verify(receipt,key)
    require(set(v)=={"schema","nonce","request_sha","checked_at","state","generated_at","independent_monitor_verified","trade_authorized"} and v["schema"]=="QT_STAGE_A_HEALTH_RECEIPT_V1" and v["nonce"]==obj["nonce"] and v["request_sha"]==p.digest(obj) and obj["issued_at"]<=v["checked_at"]<obj["expires_at"] and v["state"] in ("RECENT_PROJECTION","STALE","NOT_RECEIVED") and v["independent_monitor_verified"] is False and v["trade_authorized"] is False,"HEALTH_RECEIPT")
    require((v["generated_at"] is None and v["state"]=="NOT_RECEIVED") or (type(v["generated_at"]) is int and 0<=v["generated_at"]<=v["checked_at"] and v["state"]==("STALE" if v["checked_at"]-v["generated_at"]>3600 else "RECENT_PROJECTION")),"HEALTH_FRESHNESS")
    return v
