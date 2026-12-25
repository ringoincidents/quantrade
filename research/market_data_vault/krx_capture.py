"""One-session KRX raw capture candidate; not an approved live collector.
No auto-ingestion, original publication timestamp, or G0 attestation.
"""
import hashlib,json,os,re,stat
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler

VERSION="krx_capture.v1"
ROOT="https://data-dbg.krx.co.kr/svc/apis/sto/"
SERVICES={"KOSPI":"stk_bydd_trd","KOSDAQ":"ksq_bydd_trd"}
LIMIT=20*1024*1024
FIELDS={"open":"TDD_OPNPRC","high":"TDD_HGPRC","low":"TDD_LWPRC","close":"TDD_CLSPRC","volume":"ACC_TRDVOL"}

def check(ok,reason):
    if not ok:raise ValueError(reason)

def sha(raw):return hashlib.sha256(raw).hexdigest()

def day_key(day):
    check(isinstance(day,str),"INVALID_DAY")
    d=date.fromisoformat(day)
    check(d.isoformat()==day and d>=date(2010,1,4),"INVALID_DAY")
    return d.strftime("%Y%m%d")

def parse(raw,market,day):
    check(market in SERVICES,"INVALID_MARKET")
    expected=day_key(day)
    check(isinstance(raw,bytes) and 0<len(raw)<=LIMIT,"INVALID_SIZE")
    obj=json.loads(raw)
    check(isinstance(obj,dict) and isinstance(obj.get("OutBlock_1"),list),"INVALID_RESPONSE")
    rows=obj["OutBlock_1"]
    check(0<len(rows)<=10000,"EMPTY_OR_OVERSIZE_RESPONSE")
    out=[];seen=set()
    for r in rows:
        check(isinstance(r,dict) and r.get("BAS_DD")==expected,"SESSION_MISMATCH")
        code=r.get("ISU_CD")
        check(isinstance(code,str) and re.fullmatch(r"[0-9A-Z]{6}",code) and code not in seen,"INVALID_OR_DUPLICATE_CODE")
        seen.add(code)
        check(r.get("MKT_NM")==market,"MARKET_MISMATCH")
        vals={}
        for k,f in FIELDS.items():
            s=r.get(f)
            check(isinstance(s,str),"MISSING_FIELD")
            if s in ("","-"):vals[k]=None;continue
            check(re.fullmatch(r"(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)",s),"INVALID_NUMBER")
            vals[k]=int(s.replace(",",""))
        p=[vals[k] for k in ("open","high","low","close")]
        # Keep halted/zero/missing rows, do not manufacture OHLC or discard universe members.
        state="QUARANTINED"
        if all(x is not None and x>0 for x in p) and vals["volume"] is not None:
            check(vals["low"]<=min(vals["open"],vals["close"])<=max(vals["open"],vals["close"])<=vals["high"],"INVALID_OHLC")
            state="RAW_VALID" if vals["volume"]>0 else "QUARANTINED"
        out.append({"market":market,"session":day,"code":code,"state":state,**vals})
    return out

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError("REDIRECT_BLOCKED")

def request_one(market,day,*,approval_ref,rights_ref,storage_ref,method,private_dir):
    """Explicit operator gate; refs are declarations, not independent proof.
    Caller verifies official method/service entitlement, date and remaining key quota.
    One request only, no retries, no key in URL/log. No network in CI.
    """
    check(all(isinstance(x,str) and x.strip() for x in (approval_ref,rights_ref,storage_ref)),"MISSING_APPROVAL")
    check(market in SERVICES and method in ("GET","POST"),"INVALID_SERVICE")
    key=os.environ.get("QT_KRX_AUTH_KEY","")
    check(bool(key.strip()) and "\r" not in key and "\n" not in key,"KEY_NOT_CONFIGURED")
    p=Path(private_dir)
    check(p.is_absolute() and p.exists() and p.is_dir() and not p.is_symlink(),"PRIVATE_DIRECTORY_REQUIRED")
    p=p.resolve()
    check(not any((q/".git").exists() for q in (p,*p.parents)),"REPOSITORY_PATH_FORBIDDEN")
    st=p.stat()
    from permissions_qt import private_permissions
    check(private_permissions(p),"PRIVATE_DIRECTORY_PERMISSIONS")
    params={"basDd":day_key(day)}
    url=ROOT+SERVICES[market]
    if method=="GET":url+="?"+urlencode(params)
    req=Request(url,data=json.dumps(params).encode() if method=="POST" else None,
                headers={"AUTH_KEY":key,"Accept":"application/json","Content-Type":"application/json"},method=method)
    try:
        with build_opener(NoRedirect()).open(req,timeout=20) as response:
            raw=response.read(LIMIT+1)
    except Exception:
        raise ValueError("CAPTURE_FAILED_NO_RETRY") from None
    captured=datetime.now(timezone.utc).isoformat()
    rows=parse(raw,market,day)
    digest=sha(raw)
    manifest={"version":VERSION,"market":market,"session":day,"source":ROOT+SERVICES[market],
              "captured_at":captured,"original_available_at":None,"availability_verified":False,
              "raw_sha256":digest,"rows":len(rows),"quarantined":sum(r["state"]!="RAW_VALID" for r in rows),
              "approval_ref":approval_ref,"rights_ref":rights_ref,"storage_ref":storage_ref,
              "g0_approved":False}
    # No overwrite. Manifest written last; incomplete capture remains non-admitted.
    name=f"{market}-{day}-{digest}"
    for suffix,data in ((".json",raw),(".manifest.json",json.dumps(manifest,sort_keys=True).encode())):
        fd=os.open(p/(name+suffix),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"wb") as f:f.write(data);f.flush();os.fsync(f.fileno())
    return {"state":"CAPTURED_NOT_ADMITTED","manifest":manifest}
