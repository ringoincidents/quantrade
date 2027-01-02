"""QT-REG/SOP v0.4 schedule compiler and admission inventory.

Reference schedule only. Uses the existing exchange-relative review_windows
contract. Does not change policy, authorize execution, run a model, or claim
exchange finality. Weekly/monthly/quarterly/annual tasks use period windows
where the approved text does not specify an hour.
"""
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path
from quantrade.workbench import session_calendar as cal

ROOT=Path(__file__).resolve().parents[2]
INDEX="governance/QT_DEC_20261129_01_06.index.reference.json"
INDEX_BLOB="5b061bc143d11a4aab1a2ff0e422efe896905165"
VISION="QUANTRADE_CANONICAL_VISION.md"
VISION_BLOB="625207f92c8f2c1da5bcacfc9b89a9aca82c1daa"
SOP="QT-DEC-20261129-02"
POLICY_BLOB="f22dd0536f65899bd66ff7935fdbd41528b6a6f8"
KST=cal.KR_ZONE
ROLES=("HQ","CLI","STR","DATA","MACRO","FUND","TECH","CTR","PORT","DEC","EXEC","RISK","PERF","AUD","IC")

def git_blob(raw):
    return hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()

def load_baseline(root=ROOT):
    root=Path(root)
    raw=(root/INDEX).read_bytes()
    if git_blob(raw)!=INDEX_BLOB:raise ValueError("INDEX_DRIFT")
    index=json.loads(raw)
    if index["reference_only"] is not True or index["runtime_activation_authorized"] is not False:
        raise ValueError("POLICY_AUTHORITY_CHANGED")
    if git_blob((root/VISION).read_bytes())!=VISION_BLOB:raise ValueError("VISION_DRIFT")
    if len(index["decisions"])!=6:raise ValueError("POLICY_SET")
    for d in index["decisions"]:
        if git_blob((root/d["path"]).read_bytes())!=d["blob_sha"]:raise ValueError("POLICY_DRIFT")
        if d["status"]!="FOUNDER_APPROVED_IMPLEMENTATION_PENDING":raise ValueError("POLICY_STATE")
    if not any(d["id"]==SOP and d["blob_sha"]==POLICY_BLOB for d in index["decisions"]):raise ValueError("SOP_DRIFT")
    if index["execution"]["live_order_enabled"] or index["execution"]["auto_cancel_enabled"] or index["resource"]["authorized_monthly_usd_cents"]!=0:
        raise ValueError("AUTHORITY_CHANGED")
    return index

# Objective, producing role, receiving role, required evidence.
# Routing is implementation mapping; not an approved amendment to SOP.
TASKS={
 "PRECHECK":("Session and material events precheck","MACRO","HQ",("calendar","event_calendar","market_reference")),
 "FINAL_PRECHECK":("Final evidence and portfolio precheck","RISK","HQ",("calendar","current_holdings","cash","open_orders","risk_policy")),
 "OPEN":("Opening market observation","DATA","TECH",("calendar","current_quotes")),
 "FIRST_REVIEW":("First market and entry-condition review","TECH","PORT",("calendar","intraday","research_case")),
 "INTRADAY":("Intraday market and portfolio review","MACRO","RISK",("calendar","intraday","current_holdings")),
 "SECOND_REVIEW":("Second market and decision-plan review","DEC","RISK",("calendar","intraday","committee_decision","risk_opinion")),
 "RECONCILE":("Reconcile actual open orders","EXEC","RISK",("broker_orders","fills","current_holdings")),
 "NO_NEW_ORDER":("Review no-new-order boundary","RISK","EXEC",("calendar","broker_orders")),
 "CLOSE":("Observe scheduled close, await verified finality","DATA","PERF",("calendar","close_finality")),
 "CLOSE_DATA":("Collect and validate confirmed regular close","DATA","PERF",("close_finality","source_parity","scope")),
 "CLOSE_PERF":("Reconcile accounting and outcomes","PERF","PORT",("close_data","cash","flows","fills","fx")),
 "CLOSE_PORT":("Review allocation and alternatives","PORT","RISK",("close_data","reconciled_nav","valuation","alternatives")),
 "CLOSE_RISK":("Independent portfolio risk review","RISK","HQ",("close_data","portfolio_proposal","open_orders","risk_policy","independent_review")),
 "MORNING_KR":("Morning KR review","HQ","MACRO",("calendar","previous_close","event_calendar")),
 "EVENING":("Founder evening report","HQ","FOUNDER",("department_receipts","coverage","blockers")),
 "RELEASE":("Official economic release or filing","DATA","MACRO",("official_event","source_provenance")),
 "MATERIAL_EVENT":("Material news or thesis change","FUND","CTR",("event_evidence","affected_case")),
 "THRESHOLD":("Risk or investment threshold review","RISK","HQ",("event_evidence","affected_scope")),
 "RESEARCH":("Bounded preregistered research","HQ","CTR",("research_plan","rights","budget","review_capacity")),
 "IC":("Conditional material case hearing","IC","DEC",("case_evidence","portfolio_proposal","independent_risk","counter_review")),
}
WEEKLY=(
 ("WEEK_PLAN","Calendar and weekly plan","HQ","STR"),
 ("WEEK_FUND","Fundamentals","FUND","CTR"),
 ("WEEK_INDUSTRY","Industry research","MACRO","FUND"),
 ("WEEK_PORT","Portfolio review","PORT","RISK"),
 ("WEEK_KR_PRELIM","KR preliminary review","PERF","HQ"),
 ("WEEK_COMBINED","Combined weekly review and research validation","PERF","AUD"),
 ("WEEK_NEXT","Next-week management review","HQ","STR"),
)
MONTHLY=(
 ("MONTH_ACCOUNT","Prior close, flows, costs","PERF","AUD"),
 ("MONTH_VALUE","Company valuations","FUND","CTR"),
 ("MONTH_OPPORTUNITY","Investment opportunities","PORT","RISK"),
 ("MONTH_ALLOCATION","Allocation review","STR","PORT"),
)
QUARTERLY=(
 ("Q1","Annual policy and previous results","STR","HQ"),
 ("Q2","Industry and earnings","FUND","MACRO"),
 ("Q3","Capital and risk","PORT","RISK"),
 ("Q4","Year-end tax and planning","PERF","HQ"),
)
ANNUAL=(
 ("JAN","Policy","STR","HQ"),("FEB","Prior earnings","FUND","CTR"),
 ("MAR","Annual filings","FUND","CTR"),("APR","Q1 review","PERF","HQ"),
 ("MAY","Q1 earnings and tax calendar","FUND","PERF"),("JUN","Allocation","STR","PORT"),
 ("JUL","Half-year review","PERF","AUD"),("AUG","Q2 earnings","FUND","CTR"),
 ("SEP","Long thesis and strategy","STR","FUND"),("OCT","Q3 review","PERF","HQ"),
 ("NOV","Q3 earnings and next candidates","FUND","PORT"),("DEC","Year-end prep","HQ","PERF"),
)
def local(day,hour=0,minute=0):return datetime.combine(day,time(hour,minute),KST)
def stamp(x):return x.astimezone(timezone.utc).isoformat()
def month_end(day):
    return (day.replace(day=28)+timedelta(days=4)).replace(day=1)
def occurrence(code,scope,period,start,end,*,task=None,calendar_state="NOT_APPLICABLE",trigger="SCHEDULED",source=None):
    objective,owner,receiver,deps=task or TASKS[code]
    key="SOP04:"+code+":"+scope+":"+period
    return {"key":key,"sop":code,"scope":scope,"period":period,"objective":objective,
            "owner":owner,"receiver":receiver,"trigger":trigger,
            "window_start":stamp(start) if start else None,"window_end":stamp(end) if end else None,
            "calendar_state":calendar_state,"calendar_source":source,
            "requires":list(deps),"policy_blob":POLICY_BLOB,"policy_decision":SOP,
            "admission":"BLOCKED_REFERENCE_ONLY","order_authorized":False,"paid_ai_authorized":False}

def session_reference(market,day):
    if day.year not in (2026,2027):raise ValueError("CALENDAR_OUTSIDE_COVERAGE")
    if day.year==2026:
        r=cal.annual_reference(market,day)
        if r["state"]!="UNKNOWN":return r,"SOURCE_REVIEWED_SCHEDULE_ONLY"
    elif market in ("XNYS","XNAS"):
        closed=day.weekday()>=5 or day in cal.US_2027_CLOSED
        return {"market":market,"session_date":day.isoformat(),"state":"CLOSED" if closed else "SCHEDULED",
                "source":cal.NY_SOURCE if market=="XNYS" else cal.NASDAQ_SOURCE,"version":cal.PRICE_REFERENCE_VERSION,
                "open_at":datetime.combine(day,time(9,30),cal.US_ZONE).isoformat(),
                "close_at":datetime.combine(day,time(13 if day in cal.US_2027_EARLY else 16),cal.US_ZONE).isoformat()},"SOURCE_REVIEWED_SCHEDULE_ONLY"
    # KR ordinary-day reference is not an official calendar attestation.
    # Provisional holiday candidates remain visible rather than disappearing.
    closed=day.weekday()>=5
    return {"market":market,"session_date":day.isoformat(),"state":"CLOSED" if closed else "SCHEDULED",
            "source":cal.KR_SOURCE,"version":cal.PRICE_REFERENCE_VERSION,
            "open_at":local(day,9).isoformat(),"close_at":local(day,15,30).isoformat()},"CALENDAR_UNVERIFIED"

def session_plan(market,day):
    r,quality=session_reference(market,day)
    w=cal.review_windows(market,day,official_session=r)
    if w["state"]=="CLOSED_REFERENCE":return []
    period=day.isoformat()
    result=[]
    mapping={"precheck":"PRECHECK","final_precheck":"FINAL_PRECHECK","open":"OPEN","intraday":"INTRADAY",
             "reconcile_open_orders":"RECONCILE","no_new_order_review":"NO_NEW_ORDER","close":"CLOSE"}
    for k,v in w["points"].items():
        at=datetime.fromisoformat(v)
        result.append(occurrence(mapping[k],market,period,at,at,calendar_state=quality,source=r["source"]))
    for i,code in enumerate(("FIRST_REVIEW","SECOND_REVIEW")):
        if w["windows"]:
            row=w["windows"][i]
            result.append(occurrence(code,market,period,datetime.fromisoformat(row["start"]),datetime.fromisoformat(row["end"]),calendar_state=quality,source=r["source"]))
        else:
            result.append(occurrence(code,market,period,None,None,calendar_state="DEFER_SHORT_OR_OVERLAPPING",source=r["source"]))
    if "intraday" not in w["points"]:
        result.append(occurrence("INTRADAY",market,period,None,None,calendar_state="REPLACED_BY_CLOSE_REVIEW",source=r["source"]))
    for code in ("CLOSE_DATA","CLOSE_PERF","CLOSE_PORT","CLOSE_RISK"):
        result.append(occurrence(code,market,period,None,None,calendar_state=quality,trigger="VERIFIED_CLOSE",source=r["source"]))
    return result

def period_plan(day):
    p=day.isoformat();start=local(day);end=local(day+timedelta(days=1))
    rows=[occurrence("EVENING","OFFICE",p,local(day,19),local(day,20))]
    if day.weekday()<5:rows.append(occurrence("MORNING_KR","OFFICE",p,None,None,trigger="KR_SESSION_DEPENDENT"))
    def periodic(t,scope,period,start,end,deps):
        code,obj,owner,receiver=t
        rows.append(occurrence(code,scope,period,start,end,task=(obj,owner,receiver,deps)))
    periodic(WEEKLY[day.weekday()],"WEEKLY",p,start,end,("period_evidence","actual_last_sessions"))
    first=day.replace(day=1);last=month_end(day);m=day.strftime("%Y-%m")
    for i,t in enumerate(MONTHLY):
        a=first+timedelta(days=7*i);b=first+timedelta(days=7*(i+1)) if i<3 else last
        if a<=day<b:periodic(t,"MONTHLY",m,local(a),local(b),("period_evidence","reconciliation"))
    q=(day.month-1)//3
    qstart=day.replace(month=q*3+1,day=1)
    qend=date(day.year+1,1,1) if q==3 else date(day.year,q*3+4,1)
    periodic(QUARTERLY[q],"QUARTERLY",str(day.year)+"Q"+str(q+1),local(qstart),local(qend),("quarter_evidence","mandate"))
    periodic(("QUARTER_REBALANCE","Formal rebalance review","PORT","RISK"),"QUARTERLY",str(day.year)+"Q"+str(q+1),local(qstart),local(qend),("reconciled_nav","policy","alternatives","independent_risk"))
    periodic(ANNUAL[day.month-1],"ANNUAL_TOPIC",m,local(first),local(last),("annual_evidence","mandate"))
    return rows

def plan(day):
    if not isinstance(day,date) or isinstance(day,datetime):raise ValueError("DATE")
    return session_plan("XKRX",day)+session_plan("XNYS",day)+period_plan(day)

def event_candidate(code,scope,event_id,at,source):
    if code not in ("RELEASE","MATERIAL_EVENT","THRESHOLD","RESEARCH","IC"):raise ValueError("EVENT_KIND")
    cal.require_aware(at)
    if not isinstance(event_id,str) or not 1<=len(event_id)<=128 or not isinstance(source,str) or not source:raise ValueError("EVENT_EVIDENCE")
    # Stable identity; source must still be authenticated before admission.
    key=hashlib.sha256((scope+"\0"+event_id).encode()).hexdigest()
    return occurrence(code,scope,key,at,None,trigger="EVENT_REFERENCE",source=source)


# Ten-stage IC reference sequence. Never a committee decision or permission.
# Reuse canonical investment_case, portfolio_opportunity, risk_opinion, IC and
# governed plan gates; no new decision engine or model provider.
CASE_STAGES=(
 ("INTAKE","HQ","CLI",("event_evidence","case_dedupe")),
 ("MANDATE","CLI","STR",("client_facts","mandate","authority")),
 ("EVIDENCE","FUND","CTR",("filings","macro","technical","source_rights")),
 ("COUNTER","CTR","PORT",("contrary_evidence","independent_review")),
 ("ALLOCATION","PORT","RISK",("reconciled_nav","alternatives","costs")),
 ("RISK","RISK","IC",("exposures","stress","independent_risk")),
 ("HEARING","IC","DEC",("exact_case","risk_opinion","counter_review")),
 ("PLAN","DEC","RISK",("committee_decision","price","quantity","expiry")),
 ("FINAL_VALIDATION","RISK","FOUNDER",("exact_plan","risk_clearance","availability","founder_approval")),
 ("RECONCILE_LEARN","EXEC","PERF",("manual_execution_evidence","fills","ledger","postmortem")),
)
def case_reference(case_id,at):
    cal.require_aware(at)
    if not isinstance(case_id,str) or not 1<=len(case_id)<=128:raise ValueError("CASE_ID")
    key=hashlib.sha256(case_id.encode()).hexdigest()
    result=[]
    for stage,owner,receiver,deps in CASE_STAGES:
        code="IC_"+stage
        r=occurrence(code,"CASE",key,at,None,task=(stage,owner,receiver,deps),trigger="CASE_STAGE_REFERENCE")
        r["predecessor_key"]=result[-1]["key"] if result else None
        result.append(r)
    return result

def due_inventory(start_day,end_day,now):
    """Expected obligations; bounded date range, stable IDs, explicit event
    dependencies. Does not invent a verified close or an actual receipt."""
    cal.require_aware(now)
    if not 0<=(end_day-start_day).days<=31:raise ValueError("PLAN_RANGE")
    rows={}
    for i in range((end_day-start_day).days+1):
        for row in plan(start_day+timedelta(days=i)):
            if row["key"] in rows and rows[row["key"]]!=row:raise ValueError("SCHEDULE_CONFLICT")
            rows[row["key"]]=row
    out=[]
    for row in rows.values():
        start=row["window_start"];end=row["window_end"]
        if start is None:state="AWAIT_EVENT_OR_CALENDAR"
        elif now<datetime.fromisoformat(start):state="FUTURE"
        elif end is not None and now>datetime.fromisoformat(end):state="WINDOW_ELAPSED"
        else:state="DUE"
        out.append({**row,"schedule_state":state})
    return sorted(out,key=lambda x:x["key"])

def stage_due_references(organization,start_day,end_day,now,*,root=ROOT):
    """Populate existing WorkOrder ledger with due obligations, not runnable
    tasks. Expired work remains visible; event-based entries await evidence.
    No synthetic completions or assumption of runtime policy activation."""
    load_baseline(root)
    rows=due_inventory(start_day,end_day,now)
    staged=[]
    for row in rows:
        if row["schedule_state"] not in ("DUE","WINDOW_ELAPSED"):continue
        occurrence={k:v for k,v in row.items() if k!="schedule_state"}
        wid=organization.stage_sop_reference(occurrence)
        staged.append({"key":row["key"],"work_order_id":wid,"state":"BLOCKED","schedule_state":row["schedule_state"]})
    return {"policy":SOP,"reference_only":True,"expected":len(rows),"registered":len(staged),"work":staged,
            "verified_completed":0,"runtime_activated":False,"order_authorized":False}


def reconcile_schedule(organization,start_day,end_day,now,*,root=ROOT):
    """Compare the approved reference inventory with actual durable WorkOrder
    records. A registered reference or elapsed window is never a completion.
    No private positions or market facts included in this diagnostic."""
    from collections import Counter
    load_baseline(root)
    rows=due_inventory(start_day,end_day,now)
    actual={}
    for r in organization.conn.execute("""SELECT work_order_id,status,
        constraints_json FROM work_orders WHERE issuer_type='SOP_REFERENCE'"""):
        constraints=json.loads(r["constraints_json"])
        key=constraints["sop_key"]
        actual.setdefault(key,[]).append((r,constraints))
    receipts={r["work_order_id"]:r["n"] for r in organization.conn.execute(
        """SELECT work_order_id,count(*) n FROM artifacts
           WHERE artifact_type='SOP_LOCAL_REFERENCE_RECEIPT'
           GROUP BY work_order_id""")}
    attempts={}
    for a in organization.conn.execute("""SELECT work_order_id,metadata_json FROM artifacts
        WHERE artifact_type='SOP_REFERENCE_ATTEMPT' ORDER BY created_at,artifact_id"""):
        item=json.loads(a["metadata_json"])
        attempts.setdefault(a["work_order_id"],[]).append(item)
    result=[]
    for row in rows:
        matches=actual.get(row["key"],[])
        expected={k:v for k,v in row.items() if k!="schedule_state"}
        if not matches:state="NOT_REGISTERED"
        elif len(matches)!=1 or matches[0][0]["status"]!="BLOCKED" or matches[0][1]["occurrence"]!=expected:
            state="REFERENCE_CONFLICT"
        else:state="REGISTERED_BLOCKED"
        wid=matches[0][0]["work_order_id"] if len(matches)==1 else None
        history=attempts.get(wid,[]) if state=="REGISTERED_BLOCKED" else []
        latest=max(history,key=lambda x:datetime.fromisoformat(x["checked_at"])) if history else None
        result.append({"key":row["key"],"owner":row["owner"],"receiver":row["receiver"],
                       "schedule_state":row["schedule_state"],"registration_state":state,
                       "local_reference_receipts":receipts.get(wid,0) if state=="REGISTERED_BLOCKED" else 0,
                       "attempt_count":len(history),"last_attempt":None if latest is None else {k:latest[k] for k in ("state","checked_at","missing")},
                       "work_order_id":wid})
    return {"policy":SOP,"expected_count":len(result),
        "schedule_counts":dict(Counter(r["schedule_state"] for r in result)),
        "registration_counts":dict(Counter(r["registration_state"] for r in result)),
        "work":result,"local_reference_receipts":sum(r["local_reference_receipts"] for r in result),
        "reference_attempt_count":sum(r["attempt_count"] for r in result),
        "verified_completed":0,"independent_review_verified":False,
        "runtime_activated":False,"order_authorized":False}
