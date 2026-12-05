"""Separate synthetic-only Chart Lab transport. No Stage A data or authority.

Reuse the existing HMAC envelope primitives, not Stage A's keys or endpoint.
Vultr owns all research persistence. A durable nonce is claimed before executing;
on uncertain delivery there is deliberately no automatic retry of mutations.
"""
import json,os,re,secrets,ssl,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,HTTPServer
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler
import stage_a_transport as auth
from public_duty_projection import canonical,digest
from portfolio_projection import require

PATH="/internal/v1/qt-chart-lab"
SCHEMA="QT_CHART_LAB_SYNTHETIC_V1"
OPS={"new","read","command","mock","route"}
TTL=60
MAX_REQUEST=32768
MAX_RESPONSE=2*1024*1024
MAX_NONCES=256

class RemoteUnavailable(OSError):
    pass

def check_keys(request_key,response_key):
    require(request_key!=response_key,"SEPARATE_KEYS")
    auth.signed({},request_key);auth.signed({},response_key)

def envelope(op,body,now,key,nonce=None):
    require(op in OPS and isinstance(body,dict),"OP_SCOPE")
    return auth.signed({"schema":SCHEMA,"nonce":nonce or secrets.token_hex(16),
                        "issued_at":now,"expires_at":now+TTL,"op":op,"body":body},key)

def checked(obj,key,now):
    require(len(canonical(obj))<=MAX_REQUEST,"REQUEST_SIZE")
    v=auth.verify(obj,key)
    require(set(v)=={"schema","nonce","issued_at","expires_at","op","body"} and v["schema"]==SCHEMA,"REQUEST_SCHEMA")
    require(isinstance(v["nonce"],str) and re.fullmatch(r"[0-9a-f]{32}",v["nonce"]),"NONCE")
    require(type(v["issued_at"]) is int and type(v["expires_at"]) is int
            and v["issued_at"]<=now<v["expires_at"]==v["issued_at"]+TTL,"TTL")
    require(v["op"] in OPS and isinstance(v["body"],dict),"OP_SCOPE")
    return v

class Endpoint:
    def __init__(self,lab,request_key,response_key):
        check_keys(request_key,response_key)
        self.lab=lab;self.rk=request_key;self.sk=response_key
    def call(self,obj,now):
        v=checked(obj,self.rk,now)
        with self.lab.lock:
            require(self.lab.ready(),"STORAGE_LOCKED")
            with self.lab.store.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS chart_remote_nonces(nonce TEXT PRIMARY KEY, expires INTEGER NOT NULL)")
                db.execute("DELETE FROM chart_remote_nonces WHERE expires<=?",(now,))
                require(db.execute("SELECT COUNT(*) FROM chart_remote_nonces").fetchone()[0]<MAX_NONCES,"BUSY")
                require(not db.execute("SELECT 1 FROM chart_remote_nonces WHERE nonce=?",(v["nonce"],)).fetchone(),"REPLAY")
                db.execute("INSERT INTO chart_remote_nonces VALUES(?,?)",(v["nonce"],v["expires_at"]))
            body=self.lab.execute(v["op"],v["body"])
            reply=auth.signed({"schema":SCHEMA,"nonce":v["nonce"],"request_sha":digest(obj),
                              "checked_at":now,"body":body,"trade_authorized":False,
                              "external_ai_authorized":False},self.sk)
            require(len(canonical(reply))<=MAX_RESPONSE,"RESPONSE_SIZE")
            return reply

def verify_reply(obj,reply,key,now):
    require(len(canonical(reply))<=MAX_RESPONSE,"RESPONSE_SIZE")
    v=auth.verify(reply,key)
    require(set(v)=={"schema","nonce","request_sha","checked_at","body","trade_authorized","external_ai_authorized"},"RESPONSE_SCHEMA")
    require(v["schema"]==SCHEMA and v["nonce"]==obj["nonce"] and v["request_sha"]==digest(obj),"RESPONSE_BINDING")
    require(type(v["checked_at"]) is int and obj["issued_at"]<=v["checked_at"]<=now<obj["expires_at"],"RESPONSE_TTL")
    require(v["trade_authorized"] is False and v["external_ai_authorized"] is False and isinstance(v["body"],dict),"RESPONSE_SCOPE")
    body=v["body"]
    if obj["op"]!="route":
        require(body.get("order_authorized") is False and body.get("external_ai_authorized") is False
                and body.get("snapshot",{}).get("mode")=="SYNTHETIC","BODY_SCOPE")
    return body

def client_context(ca,cert,key):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cafile=ca)
    ctx.load_cert_chain(cert,key)
    return ctx

def exchange(url,obj,ctx):
    u=urlsplit(url)
    require(u.scheme=="https" and u.hostname and u.port and u.path==PATH and not(u.username or u.password or u.query or u.fragment),"HTTPS_SCOPE")
    require(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,"TLS_REQUIRED")
    raw=canonical(obj);require(len(raw)<=MAX_REQUEST,"REQUEST_SIZE")
    with build_opener(ProxyHandler({}),auth.NoRedirect(),HTTPSHandler(context=ctx)).open(
        Request(url,data=raw,headers={"Content-Type":"application/json"},method="POST"),timeout=8) as r:
        require(r.status==200 and r.geturl()==url,"HTTP")
        data=r.read(MAX_RESPONSE+1)
    require(len(data)<=MAX_RESPONSE,"RESPONSE_SIZE")
    out=json.loads(data);require(canonical(out)==data,"CANONICAL")
    return out

class RemoteLab:
    def __init__(self,url,ctx,request_key,response_key,assets,call=exchange,clock=time.time):
        check_keys(request_key,response_key)
        require(ctx.check_hostname and ctx.verify_mode==ssl.CERT_REQUIRED,"TLS_REQUIRED")
        u=urlsplit(url);require(u.scheme=="https" and u.hostname and u.port and u.path==PATH and not(u.username or u.password or u.query or u.fragment),"HTTPS_SCOPE")
        self.url=url;self.ctx=ctx;self.rk=request_key;self.sk=response_key;self.assets=Path(assets)
        self.call=call;self.clock=clock
        self.engine=SimpleNamespace(canon=lambda v:canonical(v).decode())
    def ready(self):
        # Configured, not a live reachability assertion; operations fail closed.
        return True
    def document(self):
        from chart_lab_office import Lab
        return Lab.document(self)
    def execute(self,op,d):
        try:
            obj=envelope(op,d,int(self.clock()),self.rk)
            return verify_reply(obj,self.call(self.url,obj,self.ctx),self.sk,int(self.clock()))
        except Exception as e:
            # No retry of writes; response may have been lost after the commit.
            raise RemoteUnavailable("CHART_BACKEND_UNAVAILABLE_OR_UNCERTAIN") from e

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        try:
            require(self.path==PATH and self.headers.get_content_type()=="application/json" and not self.headers.get("Transfer-Encoding"),"REQUEST")
            lengths=self.headers.get_all("Content-Length") or []
            require(len(lengths)==1 and re.fullmatch(r"[0-9]{1,5}",lengths[0]),"SIZE")
            n=int(lengths[0]);require(0<n<=MAX_REQUEST,"SIZE")
            raw=self.rfile.read(n);require(len(raw)==n,"BODY")
            obj=json.loads(raw);require(canonical(obj)==raw,"CANONICAL")
            body=canonical(self.server.endpoint.call(obj,int(time.time())));status=200
        except Exception:
            body=b'{"state":"REJECTED_OR_UNAVAILABLE"}';status=503
        self.send_response(status);self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
        self.end_headers();self.wfile.write(body)

class TLSServer(HTTPServer):
    def get_request(self):
        sock,addr=super().get_request()
        try:
            sock.settimeout(8)
            return self.context.wrap_socket(sock,server_side=True),addr
        except BaseException:
            sock.close();raise

def make_server(address,endpoint,ca,cert,key):
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cafile=ca);ctx.load_cert_chain(cert,key);ctx.verify_mode=ssl.CERT_REQUIRED
    server=TLSServer(address,Handler);server.context=ctx;server.endpoint=endpoint
    return server

def main():
    # Explicit configuration; no mount, certificate or key provisioning here.
    from chart_lab_office import Lab
    from storage_layout import runtime_gate
    from command_contract import read_key
    require(os.environ.get("QT_CHART_LAB_BACKEND_ENABLED")=="1","DISABLED")
    os.umask(0o077)
    path=os.environ["QT_CHART_LAB_DB"]
    lab=Lab(path,runtime_gate(os.environ,path))
    endpoint=Endpoint(lab,read_key(os.environ["QT_CHART_LAB_REQUEST_KEY_FILE"]),
                      read_key(os.environ["QT_CHART_LAB_RESPONSE_KEY_FILE"]))
    with make_server((os.environ["QT_CHART_LAB_BIND"],int(os.environ["QT_CHART_LAB_PORT"])),
                     endpoint,os.environ["QT_CHART_LAB_CA_FILE"],os.environ["QT_CHART_LAB_CERT_FILE"],
                     os.environ["QT_CHART_LAB_TLS_KEY_FILE"]) as server:
        server.serve_forever()
if __name__=="__main__":main()
