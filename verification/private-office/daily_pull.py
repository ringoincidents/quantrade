"""Read-only private reference-report transfer, no trade or account scope."""
import hashlib,hmac,json,os,re,secrets,threading,time,stat
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler,HTTPSHandler
import ssl
PATH="/internal/v1/daily-reference"
PATH_V2="/internal/v2/daily-reference"
URL="https://private-office-auth-verification.up.railway.app"+PATH
V1_SCHEMA="QT-DAILY-REFERENCE-TRANSFER-v1"
V2_SCHEMA="QT-DAILY-REFERENCE-TRANSFER-v2"
def v2_enabled():return os.getenv("QT_DAILY_REFERENCE_V2_ENABLED")=="1"
def archive_root(root,version):
    if version not in (1,2):raise ValueError("VERSION")
    root=Path(root)
    return root if version==1 else root.with_name(root.name+"-v2")
MAX=32768
SKEW=60
HEX=re.compile(r"[0-9a-f]{64}")
NONCE=re.compile(r"[0-9a-f]{32}")
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
def digest(b):return hashlib.sha256(b).hexdigest()
def key_bytes(s):
    if not isinstance(s,str) or not HEX.fullmatch(s):raise ValueError("KEY")
    return bytes.fromhex(s)
def mac(k,b):return hmac.new(k,b,hashlib.sha256).hexdigest()
def request_message(stamp,nonce,*,version=1):
    if version not in (1,2):raise ValueError("VERSION")
    return ("qt-daily-pull-v"+str(version)+"\nGET\n"+(PATH if version==1 else PATH_V2)+"\n"+stamp+"\n"+nonce).encode()
def reply_message(stamp,nonce,body,*,version=1):
    if version not in (1,2):raise ValueError("VERSION")
    return ("qt-daily-pull-response-v"+str(version)+"\n"+stamp+"\n"+nonce+"\n"+digest(body)).encode()
class Verifier:
    def __init__(self,key,clock=time.time):
        self.key=key_bytes(key);self.clock=clock;self.used={};self.lock=threading.Lock()
    def check(self,stamp,nonce,sig,*,version=1):
        if not re.fullmatch(r"[0-9]{1,12}",stamp or "") or not NONCE.fullmatch(nonce or "") or not HEX.fullmatch(sig or ""):return "HEADER_FORMAT"
        now=int(self.clock())
        if abs(now-int(stamp))>SKEW:return "CLOCK_WINDOW"
        if not hmac.compare_digest(mac(self.key,request_message(stamp,nonce,version=version)),sig):return "SIGNATURE_MISMATCH"
        with self.lock:
            self.used={k:v for k,v in self.used.items() if v>=now}
            if nonce in self.used:return "REPLAY"
            if len(self.used)>=1024:return "NONCE_CAP"
            self.used[nonce]=int(stamp)+SKEW
        return "PASS"
    def verify(self,stamp,nonce,sig):
        return self.check(stamp,nonce,sig)=="PASS"
def legacy_archive_report(report):
    """Existing signed v1 archive readers require exact target session.
    Keep older observations available to the authenticated Office, but do not
    send them to an older local validator until its release is upgraded.
    """
    report={k:v for k,v in report.items() if k not in {"price_partial_reference","price_partial_reference_state"}}
    price=report.get("price_reference")
    if not price:return report
    target=price["sessions"]["US"]
    rows={k:({"state":"VALIDATION_BLOCKED"} if k.startswith("MASSIVE_") and
        r.get("state")=="OBSERVED_FEATURES" and r.get("last")!=target else r)
        for k,r in price["rows"].items()}
    return {**report,"price_reference":{**price,"rows":rows}}

def _envelope(report,*,extensions=False):
    # Strict allowlist; never forward account data, arbitrary prose or workflow contents.
    fund=None
    if report.get("state")=="REPORT_READY":
        fund={k:report[k] for k in ("asset_id","period","metric_unit","filing_ref","publication_date_eod","observed_at","metrics","ratios","independent_review","accounting_identity_check")}
    if extensions and fund is not None and "cash_flow_reference" in report:
        from research_link import validate_cash_flow
        fund["cash_flow_reference"]=validate_cash_flow(report["cash_flow_reference"],fund["filing_ref"],fund["period"])
    if extensions and fund is not None and "comparative_reference" in report:
        from research_link import validate_comparative
        fund["comparative_reference"]=validate_comparative(report["comparative_reference"],fund["filing_ref"],fund["period"],fund["publication_date_eod"],current_assets=fund["metrics"]["assets"])
    price=report.get("price_reference")
    return {"schema":"QT-DAILY-REFERENCE-TRANSFER-v1","status":"PARTIAL" if fund or price else "UNAVAILABLE",
        "fundamental":fund,"price_reference":price,"decision_authorized":False,"order_authorized":False,
        "independent_review_verified":False}
def envelope(report):
    """Frozen v1 nested field allowlist; extensions require v2."""
    return _envelope(report)

def validate_v2(p,now):
    from price_packet import validate,validate_short
    fields={"schema","status","fundamental","price_reference","price_partial_reference","decision_authorized","order_authorized","independent_review_verified"}
    if not isinstance(p,dict) or set(p)!=fields or p["schema"]!=V2_SCHEMA or any(p[k] is not False for k in ("decision_authorized","order_authorized","independent_review_verified")):raise ValueError("V2_SCHEMA")
    if now.utcoffset() is None:raise ValueError("V2_CLOCK")
    fund=p["fundamental"];core=p["price_reference"];partial=p["price_partial_reference"]
    if p["status"]!=("PARTIAL" if fund is not None or core is not None else "UNAVAILABLE"):raise ValueError("V2_STATUS")
    if fund is not None:
        from research_link import validate as validate_fund
        clean=validate_fund({**fund,"state":"REPORT_READY","valuation_authority":False,"portfolio_authority":False,"trade_authority":False},clock=now.timestamp)
        expected=_envelope(clean,extensions=True)["fundamental"]
        if "owner_attribution_reference" in clean:expected["owner_attribution_reference"]=clean["owner_attribution_reference"]
        if "share_count_reference" in clean:expected["share_count_reference"]=clean["share_count_reference"]
        if expected!=fund:raise ValueError("V2_FUNDAMENTAL")
    if core is not None:validate(core,now)
    if partial is not None:
        if core is None:raise ValueError("V2_CORE_MISSING")
        validate_short(partial,core)
    if len(canonical(p))>MAX:raise ValueError("V2_RESPONSE_SIZE")
    return p

def envelope_v2(report,now):
    p={**_envelope(report,extensions=True),"schema":V2_SCHEMA,"price_partial_reference":report.get("price_partial_reference")}
    if p["fundamental"] is not None and "owner_attribution_reference" in report:
        from research_link import validate_owner_attribution
        f=p["fundamental"]
        f["owner_attribution_reference"]=validate_owner_attribution(report["owner_attribution_reference"],f["filing_ref"],f["period"],f["publication_date_eod"],f["metrics"])
    if p["fundamental"] is not None and "share_count_reference" in report:
        from research_link import validate_share_count
        f=p["fundamental"]
        f["share_count_reference"]=validate_share_count(report["share_count_reference"],f["filing_ref"],f["period"],f["publication_date_eod"])
    return validate_v2(p,now)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def fetch(key,*,version=1):
    if version not in (1,2):raise ValueError("VERSION")
    url=URL if version==1 else URL.removesuffix(PATH)+PATH_V2
    k=key_bytes(key);stamp=str(int(time.time()));nonce=secrets.token_hex(16)
    req=Request(url,headers={"X-QT-Time":stamp,"X-QT-Nonce":nonce,"X-QT-Signature":mac(k,request_message(stamp,nonce,version=version))})
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context())).open(req,timeout=20) as r:
        if r.status!=200 or r.geturl()!=url:raise ValueError("HTTP")
        body=r.read(MAX+1);sig=r.headers.get("X-QT-Response-Signature","")
    if len(body)>MAX or not HEX.fullmatch(sig) or not hmac.compare_digest(mac(k,reply_message(stamp,nonce,body,version=version)),sig):raise ValueError("RESPONSE_AUTH")
    p=json.loads(body)
    if canonical(p)!=body:raise ValueError("REPORT_SCHEMA")
    if version==2:validate_v2(p,datetime.now(timezone.utc))
    elif set(p)!={"schema","status","fundamental","price_reference","decision_authorized","order_authorized","independent_review_verified"} or p["schema"]!="QT-DAILY-REFERENCE-TRANSFER-v1" or any(p[k] is not False for k in ("decision_authorized","order_authorized","independent_review_verified")):raise ValueError("REPORT_SCHEMA")
    if p["status"]!="PARTIAL" or not(p["fundamental"] or p["price_reference"]):raise ValueError("NO_CURRENT_REFERENCE")
    return body,p
def fetch_ready(key,*,reader=fetch,sleep=time.sleep):
    # Retry only an authenticated, schema-valid but not-yet-ready reply.
    # Each fetch signs a new nonce. Auth/network/schema errors fail closed.
    for attempt in range(3):
        try:return reader(key)
        except ValueError as exc:
            if str(exc)!="NO_CURRENT_REFERENCE" or attempt==2:raise
            sleep(5)

def check_v2_archive(root,*,owner=0):
    """Read-only prerequisite; reject symlink, unsafe mode or owner."""
    root=Path(root)
    if root.resolve()!=root.absolute():raise ValueError("V2_ARCHIVE_PATH")
    st=root.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid!=owner or stat.S_IMODE(st.st_mode)!=0o700:raise ValueError("V2_ARCHIVE_ROOT")
    return root

def provision_v2_archive(legacy,*,owner=0):
    """Explicit operator action only, never called by a timer or reader.
    Preserve existing paths; never chmod/chown an unexpected existing object.
    """
    if os.geteuid()!=owner:raise ValueError("V2_ARCHIVE_OWNER")
    legacy=check_v2_archive(legacy,owner=owner)
    check_v2_archive(legacy.parent,owner=owner)
    target=archive_root(legacy,2)
    try:target.mkdir(mode=0o700)
    except FileExistsError:pass
    check_v2_archive(target,owner=owner)
    fd=os.open(target.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(fd)
    finally:os.close(fd)
    return target

def archive(root,body):
    root=Path(root)
    if not root.is_dir() or root.is_symlink() or root.stat().st_mode & 0o077 or root.stat().st_uid!=os.getuid():raise ValueError("ARCHIVE_ROOT")
    sha=digest(body);dest=root/(sha+".json")
    if dest.exists():
        if dest.is_symlink() or dest.read_bytes()!=body:raise ValueError("ARCHIVE_COLLISION")
        return sha,"ALREADY_PRESENT"
    temp=root/("."+secrets.token_hex(16)+".tmp")
    try:
        fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as f:f.write(body);f.flush();os.fsync(f.fileno())
        try:os.link(temp,dest)
        except FileExistsError:
            if dest.is_symlink() or dest.read_bytes()!=body:raise ValueError("ARCHIVE_COLLISION")
        fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if temp.exists():temp.unlink()
    return sha,"ARCHIVED"
def main():
    os.umask(0o077)
    key=Path("/etc/quantrade-verify/daily-pull.key")
    root=Path("/var/lib/qt-operator-reports/daily-reference")
    if key.is_symlink() or key.stat().st_mode & 0o077 or key.stat().st_uid!=os.getuid():raise ValueError("KEY_FILE")
    version=2 if v2_enabled() else 1
    if version==2:check_v2_archive(archive_root(root,version))
    body,p=fetch_ready(key.read_text().strip(),reader=lambda k:fetch(k,version=version))
    sha,state=archive(archive_root(root,version),body)
    print("QT_DAILY_PULL",state,sha,"price",bool(p["price_reference"]),"filing",bool(p["fundamental"]),"decision_authorized=false",flush=True)
def selftest():
    import tempfile
    k="a"*64;v=Verifier(k,clock=lambda:1000);stamp="1000";nonce="b"*32;sig=mac(v.key,request_message(stamp,nonce))
    assert v.verify(stamp,nonce,sig) and not v.verify(stamp,nonce,sig)
    assert v.check("900","c"*32,sig)=="CLOCK_WINDOW"
    assert v.check("1000","c"*32,"0"*64)=="SIGNATURE_MISMATCH"
    assert v.check("1000","bad",sig)=="HEADER_FORMAT"
    assert v.check(stamp,nonce,sig)=="REPLAY"
    with tempfile.TemporaryDirectory() as t:
        b=canonical(envelope({}))
        assert archive(t,b)[1]=="ARCHIVED"
        assert archive(t,b)[1]=="ALREADY_PRESENT"
    calls=[];waits=[]
    def delayed(key):
        calls.append(key)
        if len(calls)<3:raise ValueError("NO_CURRENT_REFERENCE")
        return b"fixture",{}
    assert fetch_ready(k,reader=delayed,sleep=waits.append)==(b"fixture",{})
    assert len(calls)==3 and waits==[5,5]
    def invalid(key):raise ValueError("RESPONSE_AUTH")
    try:fetch_ready(k,reader=invalid,sleep=lambda _: (_ for _ in ()).throw(AssertionError("retry")))
    except ValueError as e:assert str(e)=="RESPONSE_AUTH"
    else:raise AssertionError("auth accepted")
    q={"price_reference":{"sessions":{"US":"2026-12-09"},"rows":{
        "MASSIVE_AAPL":{"state":"OBSERVED_FEATURES","last":"2026-12-08"},
        "MASSIVE_IBM":{"state":"OBSERVED_FEATURES","last":"2026-12-09"},
        "KRX_KOSPI":{"state":"OBSERVED_BREADTH"}}}}
    q["price_partial_reference"]={"fixture":True}
    x=legacy_archive_report(q)
    assert "price_partial_reference" not in x and "price_partial_reference" in q
    assert x["price_reference"]["rows"]["MASSIVE_AAPL"]=={"state":"VALIDATION_BLOCKED"}
    assert x["price_reference"]["rows"]["MASSIVE_IBM"]==q["price_reference"]["rows"]["MASSIVE_IBM"]
    assert q["price_reference"]["rows"]["MASSIVE_AAPL"]["last"]=="2026-12-08"
    print("QT_DAILY_PULL_OFFLINE_PASS",flush=True)
if __name__=="__main__":
    import sys
    try:
        if sys.argv[1:]==["--test"]:selftest()
        elif not sys.argv[1:]:main()
        else:raise ValueError("ARGUMENT")
    except Exception as e:
        print("QT_DAILY_PULL_BLOCKED",type(e).__name__,flush=True)
        raise SystemExit(1)
