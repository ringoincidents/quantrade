"""Bounded private research report transport, using existing HMAC primitives.
No broker permissions, trade, private data, public listener, or durable storage.
"""
import hashlib, hmac, http.client, json, re, secrets, time, threading
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from link_transport import key_bytes, mac, HEX, NONCE, SKEW, MAX_NONCES

HOST="f08-entry-monitor.railway.internal"
PORT=8080
PATH="/internal/v1/fundamental/005930"
LIMIT=8192
MAX_AGE=3600
FIELDS={"assets","liabilities","equity","revenue","operating_income","net_income"}
RATIOS={"operating_margin_pct","net_margin_pct","liabilities_to_equity_pct"}

def request_message(stamp,nonce):
    return ("qt-research-v1\nGET\n"+PATH+"\n"+stamp+"\n"+nonce).encode("ascii")

def response_message(stamp,nonce,body):
    return ("qt-research-response-v1\n"+stamp+"\n"+nonce+"\n"+hashlib.sha256(body).hexdigest()).encode("ascii")

class Verifier:
    def __init__(self,key,clock=time.time):
        self.key=key_bytes(key);self.clock=clock;self.used={};self.lock=threading.Lock()
    def verify(self,stamp,nonce,sig):
        if not self.key:return False
        if not re.fullmatch(r"[0-9]{1,12}",stamp or "") or not NONCE.fullmatch(nonce or "") or not HEX.fullmatch(sig or ""):return False
        now=int(self.clock())
        if abs(now-int(stamp))>SKEW or not hmac.compare_digest(mac(self.key,request_message(stamp,nonce)),sig):return False
        with self.lock:
            self.used={k:v for k,v in self.used.items() if v>=now}
            if nonce in self.used or len(self.used)>=MAX_NONCES:return False
            self.used[nonce]=int(stamp)+SKEW
        return True

def validate_cash_flow(cash,filing_ref,period):
    expected={"basis","metric_unit","filing_ref","period","metrics","full_fcf_verified","owner_cash_flow_verified","valuation_authorized"}
    if not isinstance(cash,dict) or set(cash)!=expected:raise ValueError("CASH_FLOW_SCHEMA")
    if (cash["basis"],cash["metric_unit"],cash["filing_ref"],cash["period"])!=("CFS_ANNUAL_EXACT_CFO_PPE_ONLY","KRW_TRILLION",filing_ref,period):raise ValueError("CASH_FLOW_IDENTITY")
    if any(cash[k] is not False for k in ("full_fcf_verified","owner_cash_flow_verified","valuation_authorized")):raise ValueError("CASH_FLOW_AUTHORITY")
    m=cash["metrics"]
    if not isinstance(m,dict) or set(m)!={"operating_cash_flow","ppe_cash_purchase"} or any(not isinstance(v,str) or not re.fullmatch(r"-?[0-9]{1,12}\.[0-9]{3}",v) for v in m.values()):raise ValueError("CASH_FLOW_NUMBER")
    if Decimal(m["ppe_cash_purchase"])<0:raise ValueError("CASH_FLOW_SIGN")
    return {**cash,"metrics":dict(m)}

def validate_comparative(c,filing_ref,period,published,*,current_assets=None):
    fields={"basis","metric_unit","filing_ref","period","prior_period","available_at","metrics","historical_pit_verified","industry_cycle_verified","valuation_authorized"}
    if not isinstance(c,dict) or set(c) not in (fields,fields|{"inventory_metrics"}):raise ValueError("COMPARATIVE_SCHEMA")
    if (c["basis"],c["metric_unit"],c["filing_ref"],c["period"],c["prior_period"],c["available_at"])!=("CFS_PRIOR_ANNUAL_COMPARATIVE_AS_REPORTED","KRW_TRILLION",filing_ref,period,"2024-12-31",published) or period!="2025-12-31":raise ValueError("COMPARATIVE_IDENTITY")
    if any(c[k] is not False for k in ("historical_pit_verified","industry_cycle_verified","valuation_authorized")):raise ValueError("COMPARATIVE_AUTHORITY")
    m=c["metrics"]
    if not isinstance(m,dict) or set(m)!={"revenue","operating_income","net_income"} or any(not isinstance(v,str) or not re.fullmatch(r"-?[0-9]{1,12}\.[0-9]{3}",v) for v in m.values()):raise ValueError("COMPARATIVE_NUMBER")
    if Decimal(m["revenue"])<=0:raise ValueError("COMPARATIVE_REVENUE")
    result={**c,"metrics":dict(m)}
    if "inventory_metrics" in c:
        inv=c["inventory_metrics"]
        if not isinstance(inv,dict) or set(inv)!={"current_year_end","prior_year_end"} or any(not isinstance(v,str) or not re.fullmatch(r"[0-9]{1,12}\.[0-9]{3}",v) for v in inv.values()):raise ValueError("INVENTORY_NUMBER")
        if current_assets is None or Decimal(inv["current_year_end"])>Decimal(current_assets):raise ValueError("INVENTORY_ASSETS")
        result["inventory_metrics"]=dict(inv)
    return result

def validate_owner_attribution(item,filing_ref,period,published,metrics):
    fields={"basis","metric_unit","filing_ref","period","available_at","metrics","share_class_verified","owner_cash_flow_verified","valuation_authorized"}
    if not isinstance(item,dict) or set(item)!=fields:raise ValueError("ATTRIBUTION_SCHEMA")
    if (item["basis"],item["metric_unit"],item["filing_ref"],item["period"],item["available_at"])!=("CFS_ANNUAL_PARENT_ATTRIBUTION_EXACT_KRW","KRW",filing_ref,period,published):raise ValueError("ATTRIBUTION_IDENTITY")
    if any(item[k] is not False for k in ("share_class_verified","owner_cash_flow_verified","valuation_authorized")):raise ValueError("ATTRIBUTION_AUTHORITY")
    keys={"equity","parent_equity","noncontrolling_equity","net_income","parent_profit","noncontrolling_profit"}
    m=item["metrics"]
    if not isinstance(m,dict) or set(m)!=keys or any(not isinstance(v,str) or not re.fullmatch(r"-?[0-9]{1,24}",v) for v in m.values()):raise ValueError("ATTRIBUTION_AMOUNT")
    from decimal import localcontext
    with localcontext() as ctx:
        ctx.prec=50
        v={k:Decimal(x) for k,x in m.items()}
        if v["parent_equity"]<=0:raise ValueError("ATTRIBUTION_EQUITY")
        for total,parent,minority in (("equity","parent_equity","noncontrolling_equity"),("net_income","parent_profit","noncontrolling_profit")):
            if v[total]!=v[parent]+v[minority] or abs(v[total]/Decimal(10**12)-Decimal(metrics[total]))>Decimal(".0005"):raise ValueError("ATTRIBUTION_RECONCILIATION")
    return {**item,"metrics":dict(m)}

def validate_share_count(item,filing_ref,period,published):
    flags=("current_share_count_verified","class_rights_verified","eps_denominator_verified","valuation_authorized")
    if not isinstance(item,dict) or set(item)!={"basis","filing_ref","period","available_at","classes",*flags}:raise ValueError("SHARE_SCHEMA")
    if (item["basis"],item["filing_ref"],item["period"],item["available_at"])!=("DART_ANNUAL_SHARE_COUNTS_AS_REPORTED",filing_ref,period,published):raise ValueError("SHARE_IDENTITY")
    if any(item[k] is not False for k in flags):raise ValueError("SHARE_AUTHORITY")
    classes=item["classes"];fields={"cumulative_issued","cumulative_reduced","issued","treasury","outstanding"}
    if not isinstance(classes,dict) or set(classes)!={"COMMON","PREFERRED","TOTAL"}:raise ValueError("SHARE_CLASSES")
    for row in classes.values():
        if not isinstance(row,dict) or set(row)!=fields or any(type(v) is not int or not 0<=v<10**18 for v in row.values()):raise ValueError("SHARE_COUNTS")
        if row["cumulative_issued"]-row["cumulative_reduced"]!=row["issued"] or row["issued"]-row["treasury"]!=row["outstanding"]:raise ValueError("SHARE_RECONCILIATION")
    if min(classes[k]["outstanding"] for k in ("COMMON","PREFERRED"))<=0 or any(classes["TOTAL"][k]!=classes["COMMON"][k]+classes["PREFERRED"][k] for k in fields):raise ValueError("SHARE_TOTAL")
    return {**item,"classes":{k:dict(v) for k,v in classes.items()}}

def validate(obj,clock=time.time):
    if not isinstance(obj,dict) or obj.get("state")!="REPORT_READY":raise ValueError("REPORT_NOT_READY")
    if obj.get("asset_id")!="KRX:005930" or obj.get("period")!="2025-12-31" or obj.get("metric_unit")!="KRW_TRILLION":raise ValueError("IDENTITY")
    if obj.get("independent_review")!="PENDING" or obj.get("accounting_identity_check")!="PASS_WITHIN_1000_KRW":raise ValueError("REVIEW_STATE")
    if any(obj.get(k) is not False for k in ("valuation_authority","portfolio_authority","trade_authority")):raise ValueError("AUTHORITY")
    if not re.fullmatch(r"[0-9]{14}",obj.get("filing_ref","")):raise ValueError("FILING")
    observed=obj.get("observed_at")
    dt=datetime.fromisoformat(observed)
    if dt.tzinfo is None or not 0<=clock()-dt.timestamp()<=MAX_AGE:raise ValueError("STALE")
    published=datetime.fromisoformat(obj["publication_date_eod"])
    if published.tzinfo is None or published>dt:raise ValueError("PUBLICATION")
    clean={k:obj[k] for k in ("state","asset_id","period","metric_unit","independent_review","accounting_identity_check","valuation_authority","portfolio_authority","trade_authority","filing_ref","publication_date_eod","observed_at")}
    for key,fields,places in (("metrics",FIELDS,3),("ratios",RATIOS,2)):
        values=obj.get(key)
        if not isinstance(values,dict) or set(values)!=fields:raise ValueError("SCHEMA")
        if any(not isinstance(v,str) or not re.fullmatch(r"-?[0-9]{1,12}\.[0-9]{"+str(places)+r"}",v) for v in values.values()):raise ValueError("NUMBER")
        clean[key]=dict(values)
    m={k:Decimal(v) for k,v in clean["metrics"].items()}
    if min(m["assets"],m["equity"],m["revenue"])<=0 or m["liabilities"]<0 or abs(m["assets"]-m["equity"]-m["liabilities"])>Decimal("0.002"):raise ValueError("BALANCE")
    # Rounded source amounts: verify reported ratios to bounded display tolerance.
    expected={"operating_margin_pct":m["operating_income"]/m["revenue"]*100,"net_margin_pct":m["net_income"]/m["revenue"]*100,"liabilities_to_equity_pct":m["liabilities"]/m["equity"]*100}
    if any(abs(Decimal(clean["ratios"][k])-v)>Decimal("0.02") for k,v in expected.items()):raise ValueError("RATIO")
    if "cash_flow_reference" in obj:clean["cash_flow_reference"]=validate_cash_flow(obj["cash_flow_reference"],clean["filing_ref"],clean["period"])
    if "comparative_reference" in obj:clean["comparative_reference"]=validate_comparative(obj["comparative_reference"],clean["filing_ref"],clean["period"],clean["publication_date_eod"],current_assets=clean["metrics"]["assets"])
    if "owner_attribution_reference" in obj:clean["owner_attribution_reference"]=validate_owner_attribution(obj["owner_attribution_reference"],clean["filing_ref"],clean["period"],clean["publication_date_eod"],clean["metrics"])
    if "share_count_reference" in obj:clean["share_count_reference"]=validate_share_count(obj["share_count_reference"],clean["filing_ref"],clean["period"],clean["publication_date_eod"])
    clean["handoff"]="AUTHENTICATED_INTERNAL_REPORT"
    clean["durable_storage"]=False
    clean["raw_retained"]=False
    return clean

def validate_work(w,clock=time.time):
    from work_lifecycle import STATES, FAILED, MAX_RUNS, COOLDOWN, digest
    if not isinstance(w,dict) or w.get("schema")!="qt-verification-work-v1":raise ValueError("WORK_SCHEMA")
    if w.get("department")!="FUNDAMENTAL_RESEARCH" or w.get("review_department")!="COUNTER_RESEARCH":raise ValueError("WORK_OWNER")
    if any(w.get(k) is not False for k in ("durable","approved","external_model_called","trade_authorized")):raise ValueError("WORK_AUTHORITY")
    if type(w.get("runs")) is not int or not 1<=w["runs"]<=MAX_RUNS or w.get("max_runs")!=MAX_RUNS or w.get("cooldown_seconds")!=COOLDOWN:raise ValueError("WORK_LIMIT")
    if not re.fullmatch(r"FUNDAMENTAL-005930-[0-9a-f]{16}",w.get("work_id") or ""):raise ValueError("WORK_ID")
    events=w["events"]
    if not isinstance(events,list) or not 3<=len(events)<=len(STATES):raise ValueError("WORK_EVENTS")
    actual=tuple(e["state"] for e in events)
    if actual not in (STATES[:3],STATES,FAILED):raise ValueError("WORK_SEQUENCE")
    stamps=[datetime.fromisoformat(e["at"]) for e in events]
    if any(d.tzinfo is None or d.timestamp()>clock()+SKEW for d in stamps) or stamps!=sorted(stamps):raise ValueError("WORK_CLOCK")
    state=w["state"]
    if state!=actual[-1] and not (state=="STALE" and actual==STATES):raise ValueError("WORK_STATE")
    expected_review="BLOCKED_NO_INDEPENDENT_REVIEW" if actual==STATES else "NOT_SUBMITTED"
    if w.get("review_status")!=expected_review:raise ValueError("WORK_REVIEW")
    clean={k:w[k] for k in ("schema","work_id","department","review_department","state","events","runs","max_runs","cooldown_seconds","review_status","report_sha256","durable","approved","external_model_called","trade_authorized")}
    if state=="REVIEW_BLOCKED":
        if not HEX.fullmatch(w.get("report_sha256") or "") or digest(w["report"])!=w["report_sha256"]:raise ValueError("WORK_HASH")
        r=validate(w["report"],clock)
        r["workflow"]=clean
        return r
    if w.get("report") is not None or w.get("report_sha256") is not None:raise ValueError("WORK_UNEXPECTED_REPORT")
    return {"state":state,"workflow":clean}

def fetch(key,*,connection_factory=http.client.HTTPConnection,clock=time.time):
    key=key_bytes(key)
    if not key:return {"state":"LINK_KEY_NOT_CONFIGURED"}
    nonce=secrets.token_hex(16);stamp=str(int(clock()));conn=None
    try:
        conn=connection_factory(HOST,PORT,timeout=5)
        conn.request("GET",PATH,headers={"X-QT-Time":stamp,"X-QT-Nonce":nonce,"X-QT-Signature":mac(key,request_message(stamp,nonce))})
        res=conn.getresponse()
        if res.status!=200:return {"state":"WORKER_PENDING_OR_REJECTED"}
        body=res.read(LIMIT+1)
        if len(body)>LIMIT:return {"state":"RESPONSE_TOO_LARGE"}
        sig=res.getheader("X-QT-Response-Signature","")
        if not HEX.fullmatch(sig) or not hmac.compare_digest(sig,mac(key,response_message(stamp,nonce,body))):return {"state":"INVALID_RESPONSE_AUTH"}
        obj=json.loads(body)
        report=validate_work(obj,clock)
        if "price_reference" in obj:
            try:
                from price_packet import validate as validate_price
                report["price_reference"]=validate_price(obj["price_reference"],datetime.fromtimestamp(clock(),timezone.utc))
            except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
                report["price_reference_state"]="INVALID_OR_STALE"
        if "price_partial_reference" in obj and "price_reference" in report:
            try:
                from price_packet import validate_short
                report["price_partial_reference"]=validate_short(obj["price_partial_reference"],report["price_reference"])
            except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
                report["price_partial_reference_state"]="INVALID_OR_UNBOUND"
        return report
    except (ValueError,TypeError,KeyError,InvalidOperation,OverflowError,AttributeError):
        return {"state":"REPORT_INVALID_OR_STALE"}
    except (OSError,http.client.HTTPException):
        return {"state":"WORKER_UNAVAILABLE"}
    finally:
        if conn is not None:conn.close()
