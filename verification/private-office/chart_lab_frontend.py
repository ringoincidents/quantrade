"""Remote-only Chart Lab client for existing authenticated organization-board Office."""
import base64,hashlib,hmac,json,os,re,secrets,ssl,tempfile,time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler
from portfolio_projection import require
PREFIX="/chart-lab"
ASSETS=Path(__file__).resolve().parent/"chart-lab-assets"
MAX_BODY=20000
def canonical(obj):
    return json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()
def signed(body,key):
    require(isinstance(key,bytes) and 32<=len(key)<=128,"KEY")
    return {**body,"signature":hmac.new(key,canonical(body),hashlib.sha256).hexdigest()}
def verify(obj,key):
    require(isinstance(obj,dict) and isinstance(obj.get("signature"),str),"SIGNATURE")
    body={k:v for k,v in obj.items() if k!="signature"}
    require(hmac.compare_digest(signed(body,key)["signature"],obj["signature"]),"SIGNATURE")
    return body
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
auth=SimpleNamespace(signed=signed,verify=verify,NoRedirect=NoRedirect)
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
        return document(self.assets)
    def execute(self,op,d):
        try:
            obj=envelope(op,d,int(self.clock()),self.rk)
            return verify_reply(obj,self.call(self.url,obj,self.ctx),self.sk,int(self.clock()))
        except Exception as e:
            # No retry of writes; response may have been lost after the commit.
            raise RemoteUnavailable("CHART_BACKEND_UNAVAILABLE_OR_UNCERTAIN") from e


def document(assets):
    raw=(assets/"index.html").read_text(encoding="utf-8")
    marker='<script src="/renderer.bundle.js"></script><script>'
    head,js=raw.split(marker)
    code,end=js.split("</script>",1)
    code=code.replace("const token='__TOKEN__';","",1).replace(",\'X-Local-Token\':token","",1)
    code=code.replace("fetch(path,","fetch('/chart-lab'+path,",1).replace("qt_session_v03","qt_office_chart_session_v03")
    if "__TOKEN__" in code or "X-Local-Token" in code or "fetch('/chart-lab'+path," not in code:
        raise ValueError("UI_CONTRACT")
    return (head+
            '<script src="/chart-lab/renderer.bundle.js"></script><script src="/chart-lab/workspace.js"></script>'+end,code)

def configure(encoded):
    require(isinstance(encoded,str) and 0<len(encoded)<=32768,"CONFIG")
    d=json.loads(base64.b64decode(encoded,validate=True))
    require(set(d)=={"url","ca","cert","key","request","response"},"CONFIG_FIELDS")
    rk=base64.b64decode(d["request"],validate=True);sk=base64.b64decode(d["response"],validate=True)
    with tempfile.TemporaryDirectory(prefix="qt-chart-client-") as tmp:
        root=Path(tmp)
        for name in ("ca","cert","key"):
            require(isinstance(d[name],str) and len(d[name])<=12000,"PEM_SIZE")
            fd=os.open(root/name,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
            with os.fdopen(fd,"w") as f:f.write(d[name])
        ctx=client_context(str(root/"ca"),str(root/"cert"),str(root/"key"))
    return RemoteLab(d["url"],ctx,rk,sk,ASSETS)
def handle(h,method):
    if not h.preflight():return
    if not h.auth.active(h.session()):
        if method=="GET" and urlsplit(h.path).path==PREFIX:return h.send(303,location="/login")
        return h.send(401,b'{"error":"UNAUTHORIZED"}',"application/json")
    lab=getattr(h.server,"chart_lab",None)
    if lab is None or not lab.ready():return h.send(503,b'{"state":"CHART_LAB_LOCKED"}',"application/json")
    u=urlsplit(h.path)
    if u.query or u.fragment:return h.send(404,b"Not found","text/plain")
    try:
        if method=="GET":
            if u.path==PREFIX:return h.workspace_send(200,lab.document()[0],"text/html; charset=utf-8")
            if u.path==PREFIX+"/workspace.js":return h.workspace_send(200,lab.document()[1],"application/javascript")
            if u.path==PREFIX+"/renderer.bundle.js":
                return h.workspace_send(200,(lab.assets/"renderer.bundle.js").read_text(encoding="utf-8"),"application/javascript")
            return h.send(404,b"Not found","text/plain")
        if h.headers.get_all("Origin")!=[h.auth.origin]:return h.send(403,b'{"error":"ORIGIN"}',"application/json")
        lengths=h.headers.get_all("Content-Length") or []
        if len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,5}",lengths[0]) or h.headers.get("Transfer-Encoding") or h.headers.get_content_type()!="application/json":raise ValueError("BODY")
        n=int(lengths[0])
        if not 0<n<=MAX_BODY:raise ValueError("SIZE")
        raw=h.rfile.read(n)
        if len(raw)!=n:raise ValueError("BODY")
        op=u.path.removeprefix(PREFIX+"/")
        out=lab.execute(op,json.loads(raw))
        return h.workspace_send(200,lab.engine.canon(out),"application/json")
    except RemoteUnavailable:
        return h.send(503,b'{"state":"CHART_BACKEND_UNAVAILABLE_OR_UNCERTAIN"}',"application/json")
    except (ValueError,KeyError,TypeError,IndexError,AssertionError,OSError):
        # Never return arbitrary user text or storage paths in errors.
        return h.send(400,b'{"error":"RESEARCH_REQUEST_REJECTED"}',"application/json")

