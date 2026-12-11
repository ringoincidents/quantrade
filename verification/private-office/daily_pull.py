"""Read-only private reference-report transfer, no trade or account scope."""
import hashlib,hmac,json,os,re,secrets,threading,time
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import Request,build_opener,ProxyHandler,HTTPRedirectHandler,HTTPSHandler
import ssl
PATH="/internal/v1/daily-reference"
URL="https://private-office-auth-verification.up.railway.app"+PATH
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
def request_message(stamp,nonce):return ("qt-daily-pull-v1\nGET\n"+PATH+"\n"+stamp+"\n"+nonce).encode()
def reply_message(stamp,nonce,body):return ("qt-daily-pull-response-v1\n"+stamp+"\n"+nonce+"\n"+digest(body)).encode()
class Verifier:
    def __init__(self,key,clock=time.time):
        self.key=key_bytes(key);self.clock=clock;self.used={};self.lock=threading.Lock()
    def check(self,stamp,nonce,sig):
        if not re.fullmatch(r"[0-9]{1,12}",stamp or "") or not NONCE.fullmatch(nonce or "") or not HEX.fullmatch(sig or ""):return "HEADER_FORMAT"
        now=int(self.clock())
        if abs(now-int(stamp))>SKEW:return "CLOCK_WINDOW"
        if not hmac.compare_digest(mac(self.key,request_message(stamp,nonce)),sig):return "SIGNATURE_MISMATCH"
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

def envelope(report):
    # Strict allowlist; never forward account data, arbitrary prose or workflow contents.
    fund=None
    if report.get("state")=="REPORT_READY":
        fund={k:report[k] for k in ("asset_id","period","metric_unit","filing_ref","publication_date_eod","observed_at","metrics","ratios","independent_review","accounting_identity_check")}
    if fund is not None and "cash_flow_reference" in report:
        from research_link import validate_cash_flow
        fund["cash_flow_reference"]=validate_cash_flow(report["cash_flow_reference"],fund["filing_ref"],fund["period"])
    if fund is not None and "comparative_reference" in report:
        from research_link import validate_comparative
        fund["comparative_reference"]=validate_comparative(report["comparative_reference"],fund["filing_ref"],fund["period"],fund["publication_date_eod"],current_assets=fund["metrics"]["assets"])
    price=report.get("price_reference")
    return {"schema":"QT-DAILY-REFERENCE-TRANSFER-v1","status":"PARTIAL" if fund or price else "UNAVAILABLE",
        "fundamental":fund,"price_reference":price,"decision_authorized":False,"order_authorized":False,
        "independent_review_verified":False}
def archived_short_reference(price,core):
    """Optional versioned INPUT in the existing advisory assessment field.

    Legacy readers discard assessment before validating the v4 core.
    New readers independently validate the input, never its derived facts.
    Only exact target-session short rows may enter the archive.
    """
    from price_packet import validate_short
    advisory=price.get("assessment")
    if not isinstance(advisory,dict) or "short_reference_input" not in advisory:return None
    ext=validate_short(advisory["short_reference_input"],core)
    if any(row["last"]!=core["sessions"]["US"] for row in ext["rows"].values()):
        raise ValueError("ARCHIVE_SHORT_SESSION")
    return ext

def archive_envelope(report,*,now=None):
    """Keep old transfer/core shapes; embed optional short input in advisory metadata."""
    from price_packet import validate,validate_short,pack_short
    from reference_assessment import assessment
    legacy=legacy_archive_report(report)
    packet=envelope(legacy)
    core=packet["price_reference"]
    if core:
        advisory=assessment(legacy)
        extension=report.get("price_partial_reference")
        if extension is not None:
            try:
                original=report["price_reference"]
                validate(original,now)
                validated=validate_short(extension,original)
                matched={label:row for label,row in validated["rows"].items()
                    if row["last"]==core["sessions"]["US"]}
                if matched:advisory["short_reference_input"]=pack_short(matched,core)
            except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
                # Optional bad input cannot poison the valid legacy packet.
                pass
        packet["price_reference"]={**core,"assessment":advisory}
    return packet

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
def fetch(key):
    k=key_bytes(key);stamp=str(int(time.time()));nonce=secrets.token_hex(16)
    req=Request(URL,headers={"X-QT-Time":stamp,"X-QT-Nonce":nonce,"X-QT-Signature":mac(k,request_message(stamp,nonce))})
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=ssl.create_default_context())).open(req,timeout=20) as r:
        if r.status!=200 or r.geturl()!=URL:raise ValueError("HTTP")
        body=r.read(MAX+1);sig=r.headers.get("X-QT-Response-Signature","")
    if len(body)>MAX or not HEX.fullmatch(sig) or not hmac.compare_digest(mac(k,reply_message(stamp,nonce,body)),sig):raise ValueError("RESPONSE_AUTH")
    p=json.loads(body)
    if canonical(p)!=body or set(p)!={"schema","status","fundamental","price_reference","decision_authorized","order_authorized","independent_review_verified"} or p["schema"]!="QT-DAILY-REFERENCE-TRANSFER-v1" or any(p[k] is not False for k in ("decision_authorized","order_authorized","independent_review_verified")):raise ValueError("REPORT_SCHEMA")
    if p["status"]!="PARTIAL" or not(p["fundamental"] or p["price_reference"]):raise ValueError("NO_CURRENT_REFERENCE")
    price=p["price_reference"]
    if isinstance(price,dict) and isinstance(price.get("assessment"),dict) and "short_reference_input" in price["assessment"]:
        from price_packet import validate
        core={k:v for k,v in price.items() if k!="assessment"}
        validate(core)
        archived_short_reference(price,core)
    return body,p
def fetch_ready(key,*,reader=fetch,sleep=time.sleep):
    # Retry only an authenticated, schema-valid but not-yet-ready reply.
    # Each fetch signs a new nonce. Auth/network/schema errors fail closed.
    for attempt in range(3):
        try:return reader(key)
        except ValueError as exc:
            if str(exc)!="NO_CURRENT_REFERENCE" or attempt==2:raise
            sleep(5)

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
    body,p=fetch_ready(key.read_text().strip());sha,state=archive(root,body)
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
