"""Read-only operational telemetry, isolated from synthetic Chart Lab commands.
Default profile carries fixed summaries only. Work trace is separately gated.
Existing mTLS client identity is reused, HMAC keys domain-separated.
"""
import os,hashlib,hmac,json,re,secrets,time,ssl,threading
from datetime import datetime,timezone
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,ProxyHandler,HTTPSHandler,HTTPRedirectHandler

PATH="/internal/v1/qt-sop-status"
SCHEMA="QT-SOP-STATUS-v1"
ROLES=("HQ","CLI","STR","DATA","MACRO","FUND","TECH","CTR","PORT","RISK","IC","DEC","EXEC","PERF","AUD")
STATES={"PARTIAL_REFERENCE","BLOCKED","UNAVAILABLE"}
MAX=8192
TTL=60
# Network, codec and contract errors are recoverable at the Office boundary.
# Do not catch arbitrary application exceptions as a successful empty receipt.
FETCH_ERRORS=(OSError,HTTPException,ValueError,KeyError,TypeError,OverflowError)
class StatusFailure(ValueError):
    """Only fixed codes may cross the authenticated diagnostics boundary."""
    CODES = frozenset({"CONFIG_REJECTED", "ROUTE_REJECTED", "MALFORMED_RESPONSE",
                       "SIGNATURE_REJECTED", "BINDING_REJECTED", "FRESHNESS_REJECTED",
                       "SCHEMA_REJECTED"})
    def __init__(self, code):
        self.code = code if code in self.CODES else "CONTRACT_REJECTED"
        super().__init__(self.code)


def require(v):
    if not v:raise ValueError("SOP_STATUS_CONTRACT")
def canon(x):return json.dumps(x,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
def decode(raw):
    require(len(raw)<=MAX)
    try:
        value=json.loads(raw)
        require(isinstance(value,dict))
        # Python's JSON recursion limit varies by runtime. The deepest
        # permitted response is a departmental missing-code list (< 10).
        pending=[(value,1)]
        while pending:
            node,depth=pending.pop()
            require(depth<=10)
            if isinstance(node,dict):
                pending.extend((v,depth+1) for v in node.values())
            elif isinstance(node,list):
                pending.extend((v,depth+1) for v in node)
        require(canon(value)==raw)
    except RecursionError as exc:
        raise ValueError("SOP_STATUS_DEPTH") from exc
    return value
def key(k,direction):return hmac.new(k,b"qt-sop-status-v1:"+direction,hashlib.sha256).digest()
def sign(x,k):return {**x,"signature":hmac.new(k,canon(x),hashlib.sha256).hexdigest()}
def check(x,k):
    require(isinstance(x,dict) and isinstance(x.get("signature"),str))
    require(re.fullmatch(r"[0-9a-f]{64}",x["signature"]))
    p={a:b for a,b in x.items() if a!="signature"}
    require(hmac.compare_digest(sign(p,k)["signature"],x["signature"]))
    return p
def counter(x,limit=100000):return type(x) is int and 0<=x<=limit
def validate(body,now):
    require(isinstance(body,dict) and set(body)=={"schema","generated_at","report_at","issuer_count","reference_cells","required_cells","roles","attempt_count","accepted","order_authorized"})
    require(body["schema"]==SCHEMA and body["order_authorized"] is False and body["accepted"]==0 and type(body["accepted"]) is int)
    require(counter(body["generated_at"],2**40) and 0<=now-body["generated_at"]<=900)
    require(body["report_at"] is None or counter(body["report_at"],2**40) and body["report_at"]<=body["generated_at"])
    require(all(counter(body[k]) for k in ("issuer_count","reference_cells","required_cells","attempt_count")))
    require(body["reference_cells"]<=body["required_cells"])
    require(isinstance(body["roles"],dict) and set(body["roles"])==set(ROLES) and all(isinstance(v,str) and v in STATES for v in body["roles"].values()))
    if body["report_at"] is None:
        require(body["issuer_count"]==body["reference_cells"]==body["required_cells"]==0 and all(v=="UNAVAILABLE" for v in body["roles"].values()))
    return body
def request(now,k):
    return sign({"schema":SCHEMA,"nonce":secrets.token_hex(16),"issued_at":now},key(k,b"request"))
def respond(obj,now,rk,sk,loader):
    v=check(obj,key(rk,b"request"))
    require(set(v)=={"schema","nonce","issued_at"} and v["schema"]==SCHEMA and isinstance(v["nonce"],str) and re.fullmatch(r"[a-f0-9]{32}",v["nonce"]))
    require(type(v["issued_at"]) is int and 0<=now-v["issued_at"]<TTL)
    b=validate(loader(),now)
    return sign({"schema":SCHEMA,"nonce":v["nonce"],"request_sha":hashlib.sha256(canon(obj)).hexdigest(),"checked_at":now,"body":b},key(sk,b"response"))
def verify(obj, reply, now, sk):
    # Classify contents only after verifying their signature. Never echo them.
    try:
        v = check(reply, key(sk, b"response"))
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise StatusFailure("SIGNATURE_REJECTED") from None
    if set(v) != {"schema","nonce","request_sha","checked_at","body"} or v["schema"] != SCHEMA:
        raise StatusFailure("SCHEMA_REJECTED")
    if v["nonce"] != obj["nonce"] or v["request_sha"] != hashlib.sha256(canon(obj)).hexdigest():
        raise StatusFailure("BINDING_REJECTED")
    if type(v["checked_at"]) is not int or not obj["issued_at"] <= v["checked_at"] <= now < obj["issued_at"] + TTL:
        raise StatusFailure("FRESHNESS_REJECTED")
    body = v["body"]
    generated = body.get("generated_at") if isinstance(body, dict) else None
    if counter(generated, 2**40) and not 0 <= now - generated <= 900:
        raise StatusFailure("FRESHNESS_REJECTED")
    try:
        return validate(body, now)
    except (TypeError, ValueError, KeyError):
        raise StatusFailure("SCHEMA_REJECTED") from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kw):return None


def fetch(lab):
    try:
        u = urlsplit(lab.url)
        require(u.scheme=="https" and u.hostname and u.port and not(u.username or u.password or u.query or u.fragment)
                and u.path=="/internal/v1/qt-chart-lab")
        require(lab.ctx.check_hostname and lab.ctx.verify_mode==ssl.CERT_REQUIRED)
        require(lab.rk != lab.sk and all(isinstance(k,bytes) and 32 <= len(k) <= 128 for k in (lab.rk,lab.sk)))
    except (ValueError, AttributeError, TypeError):
        raise StatusFailure("CONFIG_REJECTED") from None
    obj=request(int(time.time()),lab.rk)
    url=u._replace(path=PATH).geturl()
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=lab.ctx)).open(
            Request(url,data=canon(obj),headers={"Content-Type":"application/json"},method="POST"),timeout=5) as r:
        if r.status != 200 or r.geturl() != url:
            raise StatusFailure("ROUTE_REJECTED")
        raw=r.read(MAX+1)
    try:
        packet = decode(raw)
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise StatusFailure("MALFORMED_RESPONSE") from None
    return verify(obj,packet,int(time.time()),lab.sk)


def summary(b):
    if b is None:return "실제 업무 기록 미연결"
    t=datetime.fromtimestamp(b["generated_at"],timezone.utc).astimezone(__import__("zoneinfo").ZoneInfo("Asia/Seoul")).strftime("%H:%M")
    p=sum(v=="PARTIAL_REFERENCE" for v in b["roles"].values())
    return f"실제 원장 {t} · 참고분석 {p}/15부서 · 정식 인수 {b['accepted']}건"
def selftest():
    now=1800000000;rk=b"a"*32;sk=b"b"*32
    b={"schema":SCHEMA,"generated_at":now,"report_at":now-5,"issuer_count":2,"reference_cells":4,"required_cells":99,"roles":{r:"BLOCKED" for r in ROLES},"attempt_count":3,"accepted":0,"order_authorized":False}
    obj=request(now,rk);reply=respond(obj,now,rk,sk,lambda:b)
    assert verify(obj,reply,now,sk)==b
    for bad in ({**b,"account_id":"secret"},{**b,"generated_at":now-901},{**b,"order_authorized":True}):
        try:respond(obj,now,rk,sk,lambda:bad)
        except ValueError:continue
        raise AssertionError("unsafe projection")
    try:verify(request(now,rk),reply,now,sk)
    except ValueError:pass
    else:raise AssertionError("reply binding")
    print("QT_SOP_STATUS_CONTRACT_PASS")

SCHEMA_V2="QT-SOP-STATUS-v2"
PATH_V2="/internal/v2/qt-sop-status"
# Earlier v2 clients do not recognize quality counters or the stale state.
# Bind the extended contract to the request HMAC and reply request_sha.
V2_PROFILE="QUALITY_AND_STALE_V1"
ATTEMPT_STATES={"PARTIAL_REFERENCE","BLOCKED","MISSED_WINDOW"}
REPORT_CODES=frozenset("CASH_NAV_UNRECONCILED PENDING_ORDERS_UNVERIFIED VALUATION_AND_ALTERNATIVES_INCOMPLETE INDEPENDENT_RISK_IC_PENDING DAILY_MARKET_ARCHIVE_MISSING HOLDING_RESEARCH_INCOMPLETE CASH INVESTABLE_NAV COMMITTED_LIQUIDITY SOURCE_PARITY COMPLETE_MARKET_SCOPE CURRENT_VINTAGES SECTOR_FLOW CURRENT_FILINGS VALUATION_ASSUMPTIONS INTRADAY FULL_HISTORY CORPORATE_ACTION_PARITY CASH_NAV LOOKTHROUGH ALTERNATIVES COSTS FULL_EXPOSURE CORRELATION DRAWDOWN PENDING_ORDERS INDEPENDENT_OPINION CASH_FLOWS FILLS DIVIDENDS TAX BENCHMARK VALIDATED_STRATEGY UNIVERSE OBSERVED_SECTOR_PANEL_REQUIRED EXACT_CASE INDEPENDENT_CHALLENGE INDEPENDENT_RISK COUNTER_REVIEW CASE ACCEPTED_IC_DIRECTION EXACT_PLAN_RISK ACTUAL_ORDER_STATUS FOUNDER_MANUAL_EXECUTION INDEPENDENT_AUDIT RECOVERY_TEST RECEIVER_ACCEPTANCE FULL_SOP_ACTIVATION".split())
def validate_report(report,base):
    require(isinstance(report,dict) and set(report)=={"report_at","date","state","broker_observation_at","market_archive_present","blockers","departments","decision_authorized","order_authorized"})
    require(counter(report["report_at"],2**40) and report["report_at"]==base["report_at"] and report["state"]=="REFERENCE_ONLY_BLOCKED_DECISION")
    require(report["decision_authorized"] is False and report["order_authorized"] is False)
    require(isinstance(report["date"],str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",report["date"]))
    from zoneinfo import ZoneInfo
    require(datetime.fromtimestamp(report["report_at"],ZoneInfo("Asia/Seoul")).date().isoformat()==report["date"])
    at=report["broker_observation_at"]
    require(counter(at,2**40) and at<=report["report_at"] and datetime.fromtimestamp(at,ZoneInfo("Asia/Seoul")).date().isoformat()==report["date"])
    require(type(report["market_archive_present"]) is bool)
    def blockers(x):
        require(isinstance(x,dict) and set(x)=={"codes","other_count"})
        require(isinstance(x["codes"],list) and all(isinstance(k,str) and k in REPORT_CODES for k in x["codes"]) and x["codes"]==sorted(set(x["codes"])))
        require(counter(x["other_count"],100000))
    blockers(report["blockers"])
    require(isinstance(report["departments"],dict) and set(report["departments"])==set(ROLES))
    for role,row in report["departments"].items():
        require(isinstance(row,dict) and set(row)=={"state","missing"} and row["state"]==base["roles"][role] and row["state"] in {"PARTIAL_REFERENCE","BLOCKED"})
        blockers(row["missing"])
    return report
# The existing local oneshot is capped at 60 seconds; allow a conservative
# 15-minute observation interval before marking missing terminal evidence stale.
# This is NOT a lease expiry, terminal event, or liveness assertion.
UNRESOLVED_AFTER=900
EXECUTION_STATES={"START_ONLY","END_UNCONFIRMED_STALE","FAILED","PARTIAL_REFERENCE","BLOCKED"}
TRACE_PROFILE="WORK_TRACE_V1"
REQUEST_PROFILE="WORK_REQUEST_V1"
OFFICES=ROLES+("SPMG","IID-CHART","CCO","IPRO","IID","OTHER")

def validate_requests(value):
    require(isinstance(value,dict) and set(value)=={"rows","rejected"})
    rows=value["rows"]
    require(isinstance(rows,list) and counter(value["rejected"],6) and len(rows)+value["rejected"]<=6)
    children=set()
    for row in rows:
        require(isinstance(row,dict) and set(row)=={"sender","receiver","parent","child","state","artifact"})
        require(row["sender"] in OFFICES and row["receiver"] in OFFICES)
        require(type(row["artifact"]) is bool and row["state"] in ("OPEN","ASSIGNED","COMPLETED"))
        require(isinstance(row["parent"],str) and re.fullmatch("[0-9a-f]{16}",row["parent"]))
        child=row["child"]
        if row["state"]=="OPEN":
            require(child is None and not row["artifact"])
        else:
            require(isinstance(child,str) and re.fullmatch("[0-9a-f]{16}",child))
            require(child!=row["parent"] and child not in children)
            children.add(child)

REQUIRES=frozenset("""calendar event_calendar market_reference current_holdings cash open_orders risk_policy current_quotes intraday research_case committee_decision risk_opinion broker_orders fills close_finality department_receipts coverage blockers period_evidence actual_last_sessions reconciliation quarter_evidence mandate reconciled_nav policy alternatives independent_risk annual_evidence""".split())
def validate_trace(t,state):
    require(isinstance(t,dict) and set(t)=={"work","receiver","requires","cause","missing"})
    require(isinstance(t["work"],str) and re.fullmatch("[0-9a-f]{16}",t["work"]))
    require(t["receiver"] in ROLES+("FOUNDER",))
    for key,allowed in (("requires",REQUIRES),("missing",REQUIRES|REPORT_CODES)):
        items=t[key]
        require(isinstance(items,list) and len(items)<=8 and all(isinstance(x,str) and x in allowed for x in items))
        require(len(set(items))==len(items))
    if state=="FAILED":require(t["cause"] in ("INPUT","PROCESS","UNKNOWN"))
    elif state in ("PARTIAL_REFERENCE","BLOCKED"):require(t["cause"] in ("GAPS","UNKNOWN"))
    else:require(t["cause"]=="UNCONFIRMED")
    require(bool(t["missing"])==(t["cause"]=="GAPS"))

def validate_execution(rows,base):
    require(isinstance(rows,list) and len(rows)<=10)
    previous=base["generated_at"]
    for x in rows:
        require(isinstance(x,dict) and set(x)-{"trace"}=={"role","state","started_at","ended_at"} and x["role"] in ROLES and isinstance(x["state"],str) and x["state"] in EXECUTION_STATES)
        require(counter(x["started_at"],2**40) and x["started_at"]<=previous)
        if "trace" in x:validate_trace(x["trace"],x["state"])
        previous=x["started_at"]
        if x["state"] in ("START_ONLY","END_UNCONFIRMED_STALE"):
            require(x["ended_at"] is None)
            require((base["generated_at"]-x["started_at"]>UNRESOLVED_AFTER)==(x["state"]=="END_UNCONFIRMED_STALE"))
        else:require(counter(x["ended_at"],2**40) and x["started_at"]<=x["ended_at"]<=base["generated_at"])
    return rows
def validate_v2(body,now):
    require(isinstance(body,dict) and {"schema","base","attempts"}<=set(body)<={"schema","base","attempts","report","execution","quality","requests"} and body["schema"]==SCHEMA_V2)
    base=validate(body["base"],now)
    rows=body["attempts"]
    require(isinstance(rows,list) and len(rows)<=20 and len(rows)<=base["attempt_count"])
    previous=base["generated_at"]
    for x in rows:
        require(isinstance(x,dict) and set(x)=={"role","state","checked_at"} and x["role"] in ROLES and isinstance(x["state"],str) and x["state"] in ATTEMPT_STATES)
        require(counter(x["checked_at"],2**40) and 0<=x["checked_at"]<=previous)
        previous=x["checked_at"]
    if "report" in body and body["report"] is not None:validate_report(body["report"],base)
    if "requests" in body:
        require("execution" in body and "quality" in body)
        validate_requests(body["requests"])
    if "execution" in body:validate_execution(body["execution"],base)
    if "quality" in body:
        q=body["quality"]
        require(isinstance(q,dict) and set(q)=={"attempts_rejected","execution_rejected","report_rejected"})
        require(counter(q["attempts_rejected"],20) and len(rows)+q["attempts_rejected"]==min(base["attempt_count"],20))
        require(counter(q["execution_rejected"],10) and len(body.get("execution",[]))+q["execution_rejected"]<=10)
        require("execution" in body or q["execution_rejected"]==0)
        require(type(q["report_rejected"]) is bool and (not q["report_rejected"] or "report" in body and body["report"] is None))
    require(len(canon(body))<=MAX-512)
    return body
def key_v2(k,direction):return hmac.new(k,b"qt-sop-status-v2:"+direction,hashlib.sha256).digest()
def request_v2(now,k,*,profile=None):
    obj={"schema":SCHEMA_V2,"nonce":secrets.token_hex(16),"issued_at":now}
    if profile is not None:
        require(profile in (V2_PROFILE,TRACE_PROFILE,REQUEST_PROFILE))
        obj["profile"]=profile
    return sign(obj,key_v2(k,b"request"))

def wire_v2(body,now,request):
    """The original request identifies only the shared attempts contract."""
    validate_v2(body,now)
    if "profile" in request:
        require(request["profile"] in (V2_PROFILE,TRACE_PROFILE,REQUEST_PROFILE) and "quality" in body)
        if request["profile"]!=REQUEST_PROFILE and "requests" in body:
            body={k:v for k,v in body.items() if k!="requests"}
        if request["profile"]==V2_PROFILE and "execution" in body:
            return {**body,"execution":[{k:v for k,v in row.items() if k!="trace"} for row in body["execution"]]}
        return body
    # Never erase a gap, downgrade stale to START_ONLY, or silently discard
    # an enabled extension. Incompatible peers must use the explicit v1 path.
    require("report" not in body and "execution" not in body)
    require(not any(body.get("quality",{}).values()))
    require(len(body["attempts"])==min(body["base"]["attempt_count"],20))
    return {k:body[k] for k in ("schema","base","attempts")}

class ReplayGuard:
    """Single backend process, bounded authenticated nonce admission.

    Requests issued in or before the startup second are rejected, including
    prior-process requests, assuming a trusted nondecreasing host clock.
    Observed rollback latches closed until operator restart/review. Multiple
    processes/replicas or untrusted clocks require a different durable design.
    Reserve before loading, including failures. No eviction of live nonces.
    """
    def __init__(self,started_at,capacity=4096):
        require(counter(started_at,2**40) and type(capacity) is int and 1<=capacity<=4096)
        self.started_at=started_at
        self.last_now=started_at
        self.capacity=capacity
        self.seen={}
        self.lock=threading.Lock()
        self.closed=False
    def reserve(self,nonce,issued_at,now=None):
        with self.lock:
            # The threaded backend samples *inside* the lock. Handler
            # scheduling across a second boundary must not look like a
            # clock rollback. Integer injection is for deterministic tests.
            if now is None:now=int(time.time())
            require(counter(now,2**40) and counter(issued_at,2**40))
            if now<self.last_now:self.closed=True
            require(not self.closed)
            self.last_now=now
            require(self.started_at<issued_at<=now<issued_at+TTL)
            self.seen={n:t for n,t in self.seen.items() if t>now}
            require(nonce not in self.seen and len(self.seen)<self.capacity)
            self.seen[nonce]=issued_at+TTL
            return now

def respond_v2(obj,now,rk,sk,loader,*,replay_guard):
    v=check(obj,key_v2(rk,b"request"))
    keys={"schema","nonce","issued_at"}
    require(set(v) in (keys,keys|{"profile"}) and v["schema"]==SCHEMA_V2 and isinstance(v["nonce"],str) and re.fullmatch(r"[a-f0-9]{32}",v["nonce"]))
    require("profile" not in v or v["profile"] in (V2_PROFILE,TRACE_PROFILE,REQUEST_PROFILE))
    require(isinstance(replay_guard,ReplayGuard))
    now=replay_guard.reserve(v["nonce"],v["issued_at"],now)
    b=wire_v2(loader(),now,v)
    return sign({"schema":SCHEMA_V2,"nonce":v["nonce"],"request_sha":hashlib.sha256(canon(obj)).hexdigest(),"checked_at":now,"body":b},key_v2(sk,b"response"))
def verify_v2(obj,reply,now,sk):
    v=check(reply,key_v2(sk,b"response"))
    require(set(v)=={"schema","nonce","request_sha","checked_at","body"} and v["schema"]==SCHEMA_V2 and v["nonce"]==obj["nonce"] and v["request_sha"]==hashlib.sha256(canon(obj)).hexdigest())
    require(type(v["checked_at"]) is int and obj["issued_at"]<=v["checked_at"]<=now<obj["issued_at"]+TTL)
    body=wire_v2(v["body"],now,obj)
    require(body==v["body"])
    return body
def fetch_v2(lab):
    u=urlsplit(lab.url)
    require(u.scheme=="https" and u.hostname and u.port and not(u.username or u.password or u.query or u.fragment) and u.path=="/internal/v1/qt-chart-lab")
    require(lab.ctx.check_hostname and lab.ctx.verify_mode==ssl.CERT_REQUIRED)
    profile=V2_PROFILE
    if os.getenv("QT_SOP_WORK_TRACE_ENABLED")=="1" and os.getenv("QT_SOP_EXECUTION_ENABLED")=="1":
        profile=REQUEST_PROFILE if os.getenv("QT_SOP_REQUESTS_ENABLED")=="1" else TRACE_PROFILE
    obj=request_v2(int(time.time()),lab.rk,profile=profile)
    url=u._replace(path=PATH_V2).geturl()
    with build_opener(ProxyHandler({}),NoRedirect(),HTTPSHandler(context=lab.ctx)).open(Request(url,data=canon(obj),headers={"Content-Type":"application/json"},method="POST"),timeout=5) as r:
        require(r.status==200 and r.geturl()==url)
        raw=r.read(MAX+1)
    return verify_v2(obj,decode(raw),int(time.time()),lab.sk)
if __name__=="__main__":selftest()

