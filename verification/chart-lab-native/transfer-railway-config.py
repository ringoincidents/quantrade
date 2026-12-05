#!/usr/bin/env python3
"""One-shot scoped credential transfer from Vultr to the existing Railway Office.
No deployment, no credential logging, no token persistence, no server key upload.
Run from a root console with a temporary project token for the exact environment.
"""
import base64,getpass,ipaddress,json,os,ssl,subprocess,sys,warnings
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler
from urllib.error import HTTPError, URLError
STAGE='LOCAL_PREFLIGHT'
PROJECT="638b8687-7dd7-41d5-85ba-fafdbc89bd8c"
ENVIRONMENT="7716d6d3-1e0c-4d5d-aee5-e13fd5022a39"
SERVICE="c5833e8d-19ab-409d-99b2-909780be65df"
ENDPOINT="https://backboard.railway.com/graphql/v2"
MOUNT=Path("/mnt/qt-chart-lab")
ROOT=MOUNT/"provisioning"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def verify(condition):
    if not condition:raise ValueError("PRECONDITION")
def run(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.DEVNULL).strip()
def b64(x):return base64.b64encode(x).decode("ascii")
def secret(name):
    p=ROOT/name
    s=p.stat()
    verify(p.is_file() and not p.is_symlink() and s.st_uid==0 and (s.st_mode&0o077)==0 and s.st_size<=12000)
    return p.read_bytes()
def main():
    global STAGE
    verify(os.geteuid()==0 and sys.stdin.isatty())
    verify(run("findmnt","-rn","-M",str(MOUNT),"-o","SOURCE,FSTYPE")=="/dev/mapper/qt-chart-lab ext4")
    verify(run("systemctl","is-active","qt-chart-lab-backend.service")=="active")
    verify(ROOT.is_dir() and ROOT.stat().st_uid==0 and (ROOT.stat().st_mode&0o077)==0)
    route=run("ip","-4","route","get","1.1.1.1").split()
    ip=ipaddress.ip_address(route[route.index("src")+1])
    verify(ip.version==4 and ip.is_global)
    run("openssl","verify","-purpose","sslserver","-verify_ip",str(ip),"-CAfile",str(ROOT/"ca.crt"),str(ROOT/"server.crt"))
    run("openssl","verify","-purpose","sslclient","-CAfile",str(ROOT/"ca.crt"),str(ROOT/"client.crt"))
    d={"url":f"https://{ip}:18443/internal/v1/qt-chart-lab","ca":secret("ca.crt").decode("ascii"),
       "cert":secret("client.crt").decode("ascii"),"key":secret("client.key").decode("ascii"),
       "request":b64(secret("request.key")),"response":b64(secret("response.key"))}
    verify(len(base64.b64decode(d["request"]))==32 and len(base64.b64decode(d["response"]))==32 and d["request"]!=d["response"])
    STAGE="TOKEN_INPUT"
    warnings.simplefilter("error",getpass.GetPassWarning)
    token=getpass.getpass("Temporary Railway project token (hidden): ").strip()
    verify(10<=len(token)<=512 and token.isascii() and not any(c.isspace() for c in token))
    STAGE="TOKEN_SCOPE_QUERY"
    opener=build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context()))
    def call(q,v):
        data=json.dumps({"query":q,"variables":v}).encode()
        with opener.open(Request(ENDPOINT,data=data,headers={"Project-Access-Token":token,"Content-Type":"application/json","Accept":"application/json","User-Agent":"QuanTrade-ChartLab/0.3"}),timeout=20) as r:
            verify(r.status==200 and r.geturl()==ENDPOINT)
            raw=r.read(262145)
        verify(len(raw)<=262144)
        out=json.loads(raw)
        verify(isinstance(out,dict))
        if out.get("errors"):
            # Never emit server-provided messages or extensions; classify locally.
            msg=" ".join(str(e.get("message","")).lower() for e in out["errors"] if isinstance(e,dict))
            kind=("AUTHORIZATION" if any(x in msg for x in ("unauthoriz","forbidden","not authorized","permission","token not found","access denied","authentication")) else
                  "SCHEMA_OR_INPUT" if any(x in msg for x in ("unknown field","cannot query field","validation","invalid","not defined","expected type","not provided")) else "OTHER")
            raise RuntimeError("GRAPHQL_"+kind)
        verify(isinstance(out.get("data"),dict))
        return out["data"]
    scope=call("query { projectToken { projectId environmentId } }",{})["projectToken"]
    STAGE="TOKEN_SCOPE_MATCH"
    verify(isinstance(scope,dict) and scope.get("projectId")==PROJECT and scope.get("environmentId")==ENVIRONMENT)
    print("TOKEN SCOPE PASS",flush=True)
    STAGE="VARIABLE_UPSERT"
    value=b64(json.dumps(d,separators=(",",":")).encode())
    verify(len(value)<=32768)
    result=call("mutation($input: VariableUpsertInput!) { variableUpsert(input:$input) }",
                {"input":{"projectId":PROJECT,"environmentId":ENVIRONMENT,"serviceId":SERVICE,
                 "name":"QT_CHART_LAB_REMOTE_CONFIG","value":value,"skipDeploys":True}})
    STAGE="VARIABLE_ACK"
    verify(result.get("variableUpsert") is True)
    print("CHART LAB CONFIG TRANSFER PASS (NO DEPLOY)")
    print("Revoke the temporary project token in Railway now.")
if __name__=="__main__":
    try:main()
    except BaseException as e:
        # Report only fixed labels, status number and exception class, never values.
        if isinstance(e,HTTPError):
            kind="HTTP_"+str(e.code)
            if e.code==403:
                try:
                    body=e.read(4096).lower()
                    if b"error code: 1010" in body:kind="HTTP_403_EDGE_1010"
                except Exception:pass
        elif isinstance(e,URLError):kind="NETWORK_OR_TLS"
        elif isinstance(e,RuntimeError) and str(e) in {"GRAPHQL_AUTHORIZATION","GRAPHQL_SCHEMA_OR_INPUT","GRAPHQL_OTHER"}:kind=str(e)
        elif isinstance(e,(TimeoutError,ssl.SSLError)):kind="NETWORK_OR_TLS"
        elif isinstance(e,ValueError):kind="CHECK_FAILED"
        elif isinstance(e,(KeyboardInterrupt,EOFError)):kind="INPUT_INTERRUPTED"
        else:kind="OTHER_ERROR"
        print("CONFIG TRANSFER NOT CONFIRMED; STAGE="+STAGE+"; RESULT="+kind,file=sys.stderr)
        sys.exit(1)
