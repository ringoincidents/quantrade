"""Public report receipt adapter, not a second Holdings work authority.

Only typed public HQ status. Separate directional keys. Durable idempotency in
the receiving SQLite ledger. HTTPS client; listener is loopback behind a
separately approved TLS ingress. Never exposed/activated by existing timers.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import sqlite3
import ssl
import time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler,ProxyHandler,HTTPSHandler
import command_contract as cc
import hq_bridge as hq

PATH="/internal/v1/qt-public-receipt"
SENDER="QT_VULTR_PUBLIC_DUTY"
RECEIVER="QT_RAILWAY_PUBLIC_INBOX"
LIMIT=8192
TTL=300
SCHEMA="""CREATE TABLE IF NOT EXISTS public_receipts(
 request_id TEXT PRIMARY KEY, request_sha TEXT NOT NULL,
 report_digest TEXT NOT NULL, received_at INTEGER NOT NULL,
 body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS public_reports_received(
 report_digest TEXT PRIMARY KEY, body TEXT NOT NULL, first_received INTEGER NOT NULL);
"""
def require(ok,code):
    if not ok:raise ValueError(code)
def sha(obj):return hashlib.sha256(cc.canonical(obj)).hexdigest()
def auth(obj,key):
    require(isinstance(key,bytes) and 32<=len(key)<=128,"KEY")
    return cc.sign(obj,key)
def verify(obj,key):
    require(isinstance(obj,dict) and isinstance(obj.get("signature"),str),"SIGNATURE")
    data={k:v for k,v in obj.items() if k!="signature"}
    require(hmac.compare_digest(auth(data,key),obj["signature"]),"SIGNATURE")
    return data
def signed(obj,key):return {**obj,"signature":auth(obj,key)}
def report_valid(report,now):
    require(isinstance(report,dict) and set(report)=={"schema","mode","hour","created_at","jobs","missed_last_24h","history_gap","decision_requested","llm_calls","trade_authorized"},"REPORT_SCHEMA")
    require(report["schema"]=="QT_HQ_STATUS_V1" and report["mode"]=="PUBLIC_REFERENCE_PILOT" and report["trade_authorized"] is False and type(report["llm_calls"]) is int and report["llm_calls"]==0,"REPORT_AUTHORITY")
    hour=hq.bounded(report["hour"],0,now);hq.bounded(report["created_at"],hour,min(hour+3599,now))
    require(hour%3600==0,"HOUR")
    require(type(report["history_gap"]) is bool and type(report["decision_requested"]) is bool,"REPORT_FLAGS")
    hq.bounded(report["missed_last_24h"],0,100000)
    jobs=report["jobs"]
    require(isinstance(jobs,list) and len(jobs)==2,"JOBS")
    seen=set()
    for j in jobs:
        require(isinstance(j,dict) and set(j)=={"sop","state","due","last_success_due"} and j["sop"] in ("UST_PAR","BLS_V1") and j["sop"] not in seen and j["state"] in hq.STATES,"JOB")
        seen.add(j["sop"])
        for k in ("due","last_success_due"):
            if j[k] is not None:hq.bounded(j[k],0,report["created_at"])
    return report
def envelope(report,request_id,now,key):
    report_valid(report,now)
    require(isinstance(request_id,str) and re.fullmatch(r"[a-f0-9]{32}",request_id),"REQUEST_ID")
    return signed({"schema":"QT_PUBLIC_RECEIPT_REQUEST_V1","sender":SENDER,"receiver":RECEIVER,"request_id":request_id,
      "issued_at":now,"expires_at":now+TTL,"report_digest":sha(report),"report":report},key)
def init(db):db.executescript(SCHEMA)
def receive(db,request,request_key,receipt_key,now):
    require(request_key!=receipt_key,"DIRECTIONAL_KEYS_REQUIRED")
    require(len(cc.canonical(request))<=LIMIT,"SIZE")
    v=verify(request,request_key)
    require(set(v)=={"schema","sender","receiver","request_id","issued_at","expires_at","report_digest","report"} and v["schema"]=="QT_PUBLIC_RECEIPT_REQUEST_V1" and v["sender"]==SENDER and v["receiver"]==RECEIVER,"SCOPE")
    require(isinstance(v["request_id"],str) and re.fullmatch(r"[a-f0-9]{32}",v["request_id"]),"REQUEST_ID")
    issued,expires=v["issued_at"],v["expires_at"]
    require(type(issued) is int and type(expires) is int and issued<=now<expires and 0<expires-issued<=TTL,"TTL")
    report_valid(v["report"],now);require(sha(v["report"])==v["report_digest"],"DIGEST")
    request_sha=sha(request)
    db.execute("BEGIN IMMEDIATE")
    try:
        old=db.execute("SELECT request_sha,body FROM public_receipts WHERE request_id=?",(v["request_id"],)).fetchone()
        if old:
            require(old[0]==request_sha,"REQUEST_ID_CONFLICT")
            receipt=json.loads(old[1]);verify_receipt(request,receipt,receipt_key)
            db.commit();return receipt
        previous=db.execute("SELECT body,first_received FROM public_reports_received WHERE report_digest=?",(v["report_digest"],)).fetchone()
        body=cc.canonical(v["report"]).decode()
        if previous:require(previous[0]==body and previous[1]<=now,"REPORT_CONFLICT")
        else:db.execute("INSERT INTO public_reports_received VALUES(?,?,?)",(v["report_digest"],body,now))
        receipt=signed({"schema":"QT_PUBLIC_RECEIPT_V1","receiver":RECEIVER,"sender":SENDER,
            "request_id":v["request_id"],"request_sha":request_sha,"report_digest":v["report_digest"],
            "received_at":now,"state":"DURABLY_RECEIVED","holdings_acceptance_verified":False,
            "execution_authorized":False,"trade_authorized":False},receipt_key)
        db.execute("INSERT INTO public_receipts VALUES(?,?,?,?,?)",(v["request_id"],request_sha,v["report_digest"],now,cc.canonical(receipt).decode()))
        db.commit();return receipt
    except BaseException:db.rollback();raise
def record_sender_receipt(db,request,receipt,receipt_key):
    """Persist verified directional receipt; never update GitHub or Holdings state."""
    v=verify_receipt(request,receipt,receipt_key)
    require(len(cc.canonical(receipt))<=LIMIT,"SIZE")
    db.execute("""CREATE TABLE IF NOT EXISTS public_sender_receipts(
        request_id TEXT PRIMARY KEY,report_digest TEXT NOT NULL,request_sha TEXT NOT NULL,receipt TEXT NOT NULL)""")
    db.execute("BEGIN IMMEDIATE")
    try:
        body=cc.canonical(receipt).decode()
        old=db.execute("SELECT report_digest,request_sha,receipt FROM public_sender_receipts WHERE request_id=?",(v["request_id"],)).fetchone()
        if old:require(tuple(old)==(v["report_digest"],v["request_sha"],body),"SENDER_RECEIPT_CONFLICT")
        else:db.execute("INSERT INTO public_sender_receipts VALUES(?,?,?,?)",(v["request_id"],v["report_digest"],v["request_sha"],body))
        db.commit();return v
    except BaseException:db.rollback();raise

def verify_receipt(request,receipt,key):
    v=verify(receipt,key)
    require(set(v)=={"schema","receiver","sender","request_id","request_sha","report_digest","received_at","state","holdings_acceptance_verified","execution_authorized","trade_authorized"},"RECEIPT_SCHEMA")
    require(v["schema"]=="QT_PUBLIC_RECEIPT_V1" and v["receiver"]==RECEIVER and v["sender"]==SENDER and v["request_id"]==request["request_id"] and v["request_sha"]==sha(request) and v["report_digest"]==request["report_digest"] and v["state"]=="DURABLY_RECEIVED","RECEIPT_BINDING")
    hq.bounded(v["received_at"],request["issued_at"],request["expires_at"]-1)
    require(all(v[k] is False for k in ("holdings_acceptance_verified","execution_authorized","trade_authorized")),"RECEIPT_AUTHORITY")
    return v
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def exchange(url,request,receipt_key,*,tls_context=None):
    u=urlsplit(url)
    require(u.scheme=="https" and u.hostname and u.path==PATH and not (u.query or u.fragment or u.username or u.password),"HTTPS_ENDPOINT_REQUIRED")
    raw=cc.canonical(request)
    require(len(raw)<=LIMIT,"SIZE")
    req=Request(url,data=raw,method="POST",headers={"Content-Type":"application/json"})
    ctx=tls_context or ssl.create_default_context()
    require(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,"TLS_VERIFICATION_REQUIRED")
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ctx)).open(req,timeout=8) as resp:
        require(resp.status==200 and resp.geturl()==url,"HTTP_RESPONSE")
        body=resp.read(LIMIT+1)
    require(len(body)<=LIMIT,"SIZE")
    receipt=json.loads(body)
    require(cc.canonical(receipt)==body,"NONCANONICAL_RECEIPT")
    verify_receipt(request,receipt,receipt_key)
    return receipt
def open_store(path):
    import stat
    p=Path(path).absolute()
    require(p==p.resolve() and p.parent.is_dir(),"PRIVATE_PATH")
    st=p.parent.stat()
    require(st.st_uid==os.getuid() and stat.S_IMODE(st.st_mode)==0o700,"PRIVATE_DIR")
    fd=os.open(p,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        s=os.fstat(fd)
        require(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1 and stat.S_IMODE(s.st_mode)==0o600,"PRIVATE_DB")
    finally:os.close(fd)
    db=sqlite3.connect(p,timeout=5);db.execute("PRAGMA journal_mode=DELETE");db.execute("PRAGMA synchronous=FULL");init(db);return db
def serve(db_path,request_key,receipt_key,port,*,tls_context=None,ready=None):
    require(request_key!=receipt_key,"DIRECTIONAL_KEYS_REQUIRED")
    db=open_store(db_path)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def setup(self):
            super().setup();self.connection.settimeout(8)
        def do_POST(self):
            try:
                require(self.path==PATH and self.headers.get("Content-Type")=="application/json" and not self.headers.get("Transfer-Encoding"),"REQUEST")
                size=int(self.headers.get("Content-Length","0"));require(0<size<=LIMIT,"SIZE")
                data=self.rfile.read(size);require(len(data)==size,"BODY")
                request=json.loads(data)
                require(cc.canonical(request)==data,"NONCANONICAL")
                out=cc.canonical(receive(db,request,request_key,receipt_key,int(time.time())))
                self.send_response(200)
            except (ValueError,TypeError,KeyError,OverflowError,sqlite3.Error,OSError):
                out=b'{"state":"REJECTED_OR_UNAVAILABLE"}';self.send_response(400)
            self.send_header("Content-Type","application/json");self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(out)));self.end_headers();self.wfile.write(out)
    try:
        with HTTPServer(("127.0.0.1",port),Handler) as server:
            if tls_context is not None:server.socket=tls_context.wrap_socket(server.socket,server_side=True)
            if ready:ready(server.server_port)
            server.serve_forever()
    finally:db.close()
def main():
    p=argparse.ArgumentParser();p.add_argument("--db",required=True);p.add_argument("--request-key-file",required=True);p.add_argument("--receipt-key-file",required=True);p.add_argument("--port",type=int,default=8091)
    a=p.parse_args()
    require(os.getenv("QT_RECEIPT_VERIFICATION_ENABLED")=="1","DISABLED")
    serve(a.db,cc.read_key(a.request_key_file),cc.read_key(a.receipt_key_file),a.port)
if __name__=="__main__":main()
