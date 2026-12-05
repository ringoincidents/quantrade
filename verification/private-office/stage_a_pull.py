"""Stage A pull: Vultr is sole persistent authority; Railway never stores canonical state.
Separate HMAC directions, exact TLS peer, bounded request, persistent idempotent receipt.
No private data, broker, trading or policy authority.
"""
import json,os,re,secrets,sqlite3,ssl,stat,time,threading,tempfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPSHandler,ProxyHandler
import stage_a_transport as t
from public_duty_projection import canonical,digest,validate,read
from portfolio_projection import require
OFFER="/internal/v1/qt-stage-a-pull"
ACK="/internal/v1/qt-stage-a-ack"
MAX=65536
TTL=120
RESEARCH_PRS=(133,135,139,143,146,173)
def request(action,nonce,now,key,projection_sha=None):
    v={"schema":"QT_STAGE_A_PULL_V1","action":action,"nonce":nonce,"issued_at":now,"expires_at":now+TTL}
    if action=="ACK":v["projection_sha"]=projection_sha
    return t.signed(v,key)
def check_request(obj,key,now,action):
    v=t.verify(obj,key)
    fields={"schema","action","nonce","issued_at","expires_at"}|({"projection_sha"} if action=="ACK" else set())
    require(set(v)==fields and v["schema"]=="QT_STAGE_A_PULL_V1" and v["action"]==action and re.fullmatch(r"[a-f0-9]{32}",v["nonce"]),"PULL_SCOPE")
    require(type(v["issued_at"]) is int and type(v["expires_at"]) is int and v["issued_at"]<=now<v["expires_at"]==v["issued_at"]+TTL,"PULL_TTL")
    if action=="ACK":require(re.fullmatch(r"[a-f0-9]{64}",v["projection_sha"]),"PULL_DIGEST")
    return v
def calendar_checked(c,now):
    require(set(c)=={"state","checked_at","events","truncated"} and c["state"] in ("NOT_RUN","ATTEMPTED","FETCHED","BLOCKED") and type(c["truncated"]) is bool,"CALENDAR")
    require(c["checked_at"] is None or type(c["checked_at"]) is int and 0<=c["checked_at"]<=now,"CALENDAR_TIME")
    require(isinstance(c["events"],list) and len(c["events"])<=60,"CALENDAR_COUNT")
    require(c["state"]=="FETCHED" or not c["events"],"CALENDAR_UNVERIFIED")
    for x in c["events"]:
        require(set(x)=={"at_kst","summary","source"} and x["source"]=="https://www.bls.gov/schedule/news_release/bls.ics" and isinstance(x["summary"],str) and len(x["summary"])<=300,"CALENDAR_EVENT")
        require(datetime.fromisoformat(x["at_kst"]).utcoffset() is not None,"CALENDAR_EVENT_TIME")
    return c
def empty_calendar():
    return {"state":"NOT_RUN","checked_at":None,"events":[],"truncated":False}
def empty_research():
    return {"state":"NOT_RUN","checked_at":None,"prs":[]}
def research_checked(v,now):
    require(set(v)=={"state","checked_at","prs"} and v["state"] in ("NOT_RUN","ATTEMPTED","FETCHED","PARTIAL","BLOCKED"),"RESEARCH")
    require(v["checked_at"] is None or type(v["checked_at"]) is int and 0<=v["checked_at"]<=now,"RESEARCH_TIME")
    require(isinstance(v["prs"],list) and len(v["prs"])<=len(RESEARCH_PRS),"RESEARCH_COUNT")
    ids=set()
    for x in v["prs"]:
        require(set(x)=={"number","state","updated_at"} and x["number"] in RESEARCH_PRS and x["number"] not in ids and x["state"] in ("DRAFT","OPEN","CLOSED","MERGED"),"RESEARCH_ROW")
        ids.add(x["number"]);d=datetime.fromisoformat(x["updated_at"]);require(d.utcoffset() is not None and int(d.timestamp())<=now,"RESEARCH_TIME")
    return v
def payload_checked(v,now,environment):
    require(set(v)=={"body","audit","calendar","cycle_state","research","hourly"} and v["cycle_state"] in ("NOT_RUN","RECORDED","BLOCKED"),"PULL_PAYLOAD")
    validate(v["body"],now);require(v["body"]["environment"]==environment,"PULL_ENV")
    a=v["audit"];require(set(a)=={"state","at"} and a["state"] in ("PASS","EXCEPTION","UNKNOWN") and (a["at"] is None or type(a["at"]) is int and 0<=a["at"]<=now),"AUDIT")
    calendar_checked(v["calendar"],now);research_checked(v["research"],now)
    h=v["hourly"];require(set(h)=={"hour","created_at","state"} and h["state"] in ("RECORDED","UNKNOWN"),"HOURLY")
    require((h["state"]=="UNKNOWN" and h["hour"] is None and h["created_at"] is None) or (h["state"]=="RECORDED" and type(h["hour"]) is int and type(h["created_at"]) is int and 0<=h["hour"]<=h["created_at"]<=now and h["hour"]%3600==0 and h["created_at"]<h["hour"]+3600),"HOURLY_TIME")
    return v
class Source:
    def __init__(self,root,request_key,receipt_key,environment,metadata):
        self.root=Path(root);self.environment=environment;self.request_key=request_key;self.receipt_key=receipt_key;self.metadata=metadata
        require(self.root.is_absolute() and self.root==self.root.resolve() and self.root.name.startswith("qt-stage-a-") and self.root.stat().st_uid==os.getuid() and stat.S_IMODE(self.root.stat().st_mode)==0o700,"SOURCE_ROOT")
        require(request_key!=receipt_key and environment in ("PUBLIC_REFERENCE","SCENARIO"),"SOURCE_KEYS")
        t.signed({},request_key);t.signed({},receipt_key)
    def db(self):
        path=self.root/"pull.sqlite"
        fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            s=os.fstat(fd);require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and stat.S_IMODE(s.st_mode)==0o600 and s.st_nlink==1,"PULL_DB")
        finally:os.close(fd)
        db=sqlite3.connect(path,timeout=3)
        db.execute("PRAGMA synchronous=FULL")
        db.executescript("""CREATE TABLE IF NOT EXISTS offers(nonce TEXT PRIMARY KEY,sha TEXT NOT NULL,expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS receipts(sha TEXT PRIMARY KEY,first_received INTEGER NOT NULL,nonce TEXT NOT NULL,receipt TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS calendar(day TEXT PRIMARY KEY,body TEXT NOT NULL,sha TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS research(day TEXT PRIMARY KEY,body TEXT NOT NULL,sha TEXT NOT NULL);""")
        return db
    def offer(self,obj,now):
        q=check_request(obj,self.request_key,now,"PULL")
        v=read(self.root/"duty.json",os.getuid(),now)
        body={k:x for k,x in v.items() if k not in ("projection_age_seconds","freshness_state","independent_source_verified")}
        payload=payload_checked({"body":body,**self.metadata(now)},now,self.environment)
        sha=digest(payload)
        reply=t.signed({"schema":"QT_STAGE_A_OFFER_V1","nonce":q["nonce"],"projection_sha":sha,"payload":payload,"expires_at":q["expires_at"]},self.receipt_key)
        require(len(canonical(reply))<=MAX,"PULL_SIZE")
        db=self.db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE");db.execute("DELETE FROM offers WHERE expires<=?",(now,))
                require(db.execute("SELECT count(*) FROM offers").fetchone()[0]<256,"PULL_BUSY")
                require(not db.execute("SELECT 1 FROM offers WHERE nonce=?",(q["nonce"],)).fetchone(),"PULL_REPLAY")
                db.execute("INSERT INTO offers VALUES(?,?,?)",(q["nonce"],sha,q["expires_at"]))
        finally:db.close()
        return reply
    def ack(self,obj,now):
        q=check_request(obj,self.request_key,now,"ACK");db=self.db()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("SELECT sha,expires FROM offers WHERE nonce=?",(q["nonce"],)).fetchone()
                require(row is not None and row[0]==q["projection_sha"] and now<row[1],"ACK_BINDING")
                first=t.signed({"schema":"QT_STAGE_A_PULL_RECEIPT_V1","nonce":q["nonce"],"projection_sha":row[0],"recorded_at":now,"state":"DURABLY_ACKNOWLEDGED","trade_authorized":False},self.receipt_key)
                db.execute("INSERT OR IGNORE INTO receipts VALUES(?,?,?,?)",(row[0],now,q["nonce"],canonical(first).decode()))
                at,old_nonce,stored=db.execute("SELECT first_received,nonce,receipt FROM receipts WHERE sha=?",(row[0],)).fetchone()
                v=t.verify(json.loads(stored),self.receipt_key);require(v["recorded_at"]==at and v["nonce"]==old_nonce and v["projection_sha"]==row[0],"RECEIPT_INTEGRITY")
            return t.signed({"schema":"QT_STAGE_A_PULL_RECEIPT_V1","nonce":q["nonce"],"projection_sha":row[0],"recorded_at":at,"state":"DURABLY_ACKNOWLEDGED","trade_authorized":False},self.receipt_key)
        finally:db.close()
def https_call(base,path,obj,ca,*,client_cert=None,client_key=None):
    u=urlsplit(base)
    require(u.scheme=="https" and u.hostname and u.port and u.path=="" and not(u.username or u.password or u.query or u.fragment),"PULL_URL")
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT);ctx.minimum_version=ssl.TLSVersion.TLSv1_2;ctx.load_verify_locations(cadata=ca)
    if client_cert is not None or client_key is not None:
        require(isinstance(client_cert,str) and isinstance(client_key,str),"MTLS_MATERIAL")
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-tls-") as d:
            cert=Path(d)/"cert.pem";key=Path(d)/"key.pem"
            for material_path,data in ((cert,client_cert),(key,client_key)):
                fd=os.open(material_path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
                with os.fdopen(fd,"w") as out:out.write(data)
            ctx.load_cert_chain(cert,key)
    url=base+path
    with build_opener(ProxyHandler({}),t.NoRedirect(),HTTPSHandler(context=ctx)).open(Request(url,data=canonical(obj),headers={"Content-Type":"application/json"},method="POST"),timeout=4) as r:
        require(r.status==200 and r.geturl()==url,"PULL_HTTP");raw=r.read(MAX+1)
    require(len(raw)<=MAX,"PULL_SIZE");v=json.loads(raw);require(canonical(v)==raw,"PULL_CANONICAL");return v
class Client:
    def __init__(self,base,ca,request_key,receipt_key,environment,call=https_call):
        require(request_key!=receipt_key and environment in ("PUBLIC_REFERENCE","SCENARIO"),"CLIENT_SCOPE")
        t.signed({},request_key);t.signed({},receipt_key)
        self.base=base;self.ca=ca;self.rk=request_key;self.sk=receipt_key;self.env=environment;self.call=call
        self.lock=threading.Lock();self.last=None;self.last_attempt=-1e12
    def view(self,now):
        with self.lock:
            m=time.monotonic()
            if m-self.last_attempt>=60:
                self.last_attempt=m
                self.last=None
                nonce=secrets.token_hex(16)
                q=request("PULL",nonce,now,self.rk)
                r=t.verify(self.call(self.base,OFFER,q,self.ca),self.sk)
                require(set(r)=={"schema","nonce","projection_sha","payload","expires_at"} and r["schema"]=="QT_STAGE_A_OFFER_V1" and r["nonce"]==nonce and r["expires_at"]==q["expires_at"],"OFFER_BINDING")
                payload=payload_checked(r["payload"],int(time.time()),self.env)
                sha=digest(payload);require(sha==r["projection_sha"],"OFFER_HASH")
                a=request("ACK",nonce,int(time.time()),self.rk,sha)
                receipt=t.verify(self.call(self.base,ACK,a,self.ca),self.sk)
                require(set(receipt)=={"schema","nonce","projection_sha","recorded_at","state","trade_authorized"} and receipt["schema"]=="QT_STAGE_A_PULL_RECEIPT_V1" and receipt["nonce"]==nonce and receipt["projection_sha"]==sha and type(receipt["recorded_at"]) is int and 0<=receipt["recorded_at"]<=int(time.time()) and receipt["state"]=="DURABLY_ACKNOWLEDGED" and receipt["trade_authorized"] is False,"ACK_RECEIPT")
                self.last=payload
            if self.last is None:return {}
            v=self.last["body"];age=max(0,now-v["generated_at"])
            return {**v,"audit":self.last["audit"],"calendar":self.last["calendar"],"cycle_state":self.last["cycle_state"],"research_status":self.last["research"],"hourly":self.last["hourly"],"projection_age_seconds":age,"freshness_state":"STALE" if age>3600 else "RECENT_PROJECTION","independent_source_verified":False}
