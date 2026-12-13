"""Local daily review: actual broker + authenticated public reference archive.
No private data leaves host; incomplete facts remain blocked."""
import sys,os,json,hashlib,stat
from pathlib import Path
from datetime import datetime,timezone
from decimal import Decimal,localcontext,Context
import broker_archive as a
from ips_diagnostic import load
from daily_pull import LEGACY_ARCHIVE as PUBLIC
def require(ok):
    if not ok:raise ValueError("REVIEW_VALIDATION")
def read_private(p,key):
    x=json.loads(a.private_file(p).read_bytes())
    require(set(x)=={"sha256",key} and hashlib.sha256(a.canon(x[key])).hexdigest()==x["sha256"])
    return x
def public_root():
    from daily_pull import archive_root,v2_enabled
    return archive_root(PUBLIC,2 if v2_enabled() else 1)

def read_public_reference(path,version):
    from daily_pull import MAX, validate_v1_archive, validate_v2, canonical
    require(version in (1, 2))
    # Bind metadata and bytes to the same open descriptor; never follow symlinks.
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_uid == 0 and st.st_size <= MAX
                and st.st_nlink == 1 and stat.S_IMODE(st.st_mode) == 0o600
                and st.st_dev == path.parent.stat().st_dev)
        raw=f.read(MAX+1)
        after=os.fstat(f.fileno())
        require(len(raw)==st.st_size and after.st_mtime_ns==st.st_mtime_ns and after.st_size==st.st_size)
    require(hashlib.sha256(raw).hexdigest()==path.stem)
    x=json.loads(raw)
    require(canonical(x) == raw and isinstance(x, dict) and x.get("status") == "PARTIAL")
    validate = validate_v2 if version == 2 else validate_v1_archive
    validate(x, datetime.fromtimestamp(st.st_mtime, timezone.utc))
    return st.st_mtime_ns,path.stem,x

def checked_public_root(root):
    st=root.lstat()
    require(root.resolve() == root.absolute() and stat.S_ISDIR(st.st_mode)
            and st.st_uid == 0 and not st.st_mode & 0o077)

def public_today(day):
    from daily_pull import check_v2_layout, v2_enabled
    version=2 if v2_enabled() else 1
    root = check_v2_layout(PUBLIC) if version == 2 else PUBLIC
    checked_public_root(root)
    records=[]
    for p in root.iterdir():
        if p.suffix != ".json":
            continue
        item=read_public_reference(p,version)
        if datetime.fromtimestamp(item[0]/1e9,a.KST).date().isoformat()==day:records.append(item)
    return max(records,key=lambda x:x[0]) if records else None

def historical_public_reference(sha,day,as_of):
    """Exact previously recorded digest only, never a current-data fallback.
    Retain historical receipt access across flags without selecting new data
    from an inactive root. A pre-v2 executable still cannot read v2 receipts.
    """
    import re
    from daily_pull import archive_root, check_v2_layout
    require(isinstance(sha,str) and re.fullmatch("[a-f0-9]{64}",sha))
    require(as_of.utcoffset() is not None)
    require(datetime.fromisoformat(day).date().isoformat()==day)
    matches=[]
    for version in (1,2):
        root=archive_root(PUBLIC,version)
        try:checked_public_root(root)
        except FileNotFoundError:continue
        p=root/(sha+".json")
        try:p.lstat()
        except FileNotFoundError:continue
        # Any invalid exact match blocks instead of falling through.
        if version == 2:
            check_v2_layout(PUBLIC)
        item=read_public_reference(p,version)
        t=datetime.fromtimestamp(item[0]/1e9,timezone.utc)
        require(t<=as_of and t.astimezone(a.KST).date().isoformat()==day)
        matches.append(item)
    require(len(matches)==1)
    return matches[0]

def market_assessment(market,*,held_issuers=None):
    """Run the existing departmental analysis on the actual signed archive.
    The transfer envelope carries fundamental and price inputs, not an
    embedded assessment. Historical inputs remain dated references.
    """
    from reference_assessment import assessment
    from price_packet import validate
    if market is None:return assessment({},held_issuers=held_issuers)
    obj=market[2]
    from daily_pull import V1_SCHEMA,V2_SCHEMA,validate_v2
    require(obj["schema"] in (V1_SCHEMA,V2_SCHEMA))
    if obj["schema"]==V2_SCHEMA:validate_v2(obj,datetime.fromtimestamp(market[0]/1e9,timezone.utc))
    require(obj["decision_authorized"] is False and obj["order_authorized"] is False)
    raw=obj.get("price_reference")
    if raw:
        # Validate the underlying packet and recompute the transfer assessment.
        raw={k:v for k,v in raw.items() if k!="assessment"}
        validate(raw,datetime.fromisoformat(raw["captured_at"]))
    fundamental=obj.get("fundamental")
    report={**fundamental,"state":"REPORT_READY"} if fundamental else {}
    report["price_reference"]=raw
    if obj["schema"]==V2_SCHEMA:report["price_partial_reference"]=obj["price_partial_reference"]
    return assessment(report,held_issuers=held_issuers)

def review(day,broker,portfolio,market,policy):
    require(portfolio["source_sha256"]==broker["sha256"])
    require(portfolio["decision_authorized"] is False and portfolio["order_authorized"] is False)
    s=broker["observation"];r=portfolio
    p=market[2].get("price_reference") or {} if market else {}
    held=sorted({("KRX:" if h["currency"]=="KRW" else "US:")+h["symbol"]
                 for acc in s["accounts"] for h in acc["holdings"] if Decimal(h["quantity"])>0})
    rows=p.get("rows",{});research=market_assessment(market,held_issuers=held);facts=research["facts"]
    positions=[]
    with localcontext(Context(prec=80)):
        for acc in s["accounts"]:
            for h in acc["holdings"]:
                # Only exact provider symbol/currency matches, never guessed ISIN mappings.
                key=("KRX:" if h["currency"]=="KRW" else "US:")+h["symbol"]
                value=Decimal(h["market_value"])
                cost=None if h["average_purchase_price"] is None else Decimal(h["quantity"])*Decimal(h["average_purchase_price"])
                positions.append({"symbol":h["symbol"],"currency":h["currency"],"value":str(value),
                    "unrealized_pnl_provider":h["unrealized_pnl"],"price_cost_return":str(value/cost-1) if cost and cost>0 else None,
                    "public_reference":facts.get(key),"research_state":"REFERENCE_ONLY" if key in facts else "MISSING_MATCHED_RESEARCH"})
    blockers=["CASH_NAV_UNRECONCILED","PENDING_ORDERS_UNVERIFIED","VALUATION_AND_ALTERNATIVES_INCOMPLETE","INDEPENDENT_RISK_IC_PENDING"]
    if not market:blockers.append("DAILY_MARKET_ARCHIVE_MISSING")
    if any(x["research_state"]!="REFERENCE_ONLY" for x in positions):blockers.append("HOLDING_RESEARCH_INCOMPLETE")
    from local_department_review import build
    departmental_outputs=build(s,r,research,positions,facts,{k:v["state"] for k,v in rows.items()})
    report={"schema":"QT-LOCAL-DAILY-WORK-v1","date":day,"broker_sha256":broker["sha256"],
       "market_sha256":market[1] if market else None,"positions":positions,
       "market_source_states":{k:v["state"] for k,v in rows.items()},
       "market_facts":{k:v for k,v in facts.items() if k.startswith("MARKET:") or k in held},
       "coverage":{"scope_kind":research["scope_kind"],"issuer_count":research["issuer_count"],"reference_cells":research["reference_cells"],"required_cells":research["required_cells"],"verified_daily_cells":0,"scope_verified":False},
       "coverage_cells":research["cells"],
       "department_preflight":research["departments"],"departmental_outputs":departmental_outputs,
       "portfolio_concentration":r["top3_securities_weight_fraction"],"policy_target_bps":policy["allocation_bps"],
       "state":"REFERENCE_ONLY_BLOCKED_DECISION","blockers":blockers,"decision_authorized":False,"order_authorized":False}
    from reference_case_chain import build as build_cases,verify as verify_cases
    report["reference_case_chain"]=build_cases(report,facts)
    verify_cases(report["reference_case_chain"])
    return report

def read_extensions(day,broker,*,as_of=None):
    """Load only verified local extension archives bound to the same snapshot.
    No order identifiers or values leave the encrypted local archive.
    """
    as_of=as_of or datetime.now(timezone.utc)
    result={}
    for prefix,key,schema in (("held-candles-","candles","QT-HELD-CANDLES-v1"),
                              ("ordinary-orders-","orders","QT-ORDINARY-ORDER-OBSERVATION-v1")):
        path=a.ROOT/(prefix+day+".json")
        if not path.exists():continue
        obj=read_private(path,key);p=obj[key]
        require(p["schema"]==schema and p["broker_sha256"]==broker["sha256"])
        require(p["order_authorized"] is False and p["decision_authorized"] is False)
        at=datetime.fromisoformat(p["observed_at"])
        started=datetime.fromisoformat(broker["observation"]["finished_at"])
        require(at.utcoffset() is not None and started<=at<=as_of and at.astimezone(a.KST).date().isoformat()==day)
        # Both packets are collected after observed_at and become available on disk.
        require(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) <= as_of)
        if key=="candles":
            from held_candles import features
            universe={(h["currency"],h["symbol"]) for acc in broker["observation"]["accounts"] for h in acc["holdings"] if Decimal(h["quantity"])>0}
            rows=p["rows"]
            require(len(rows)==len(universe) and {(r["currency"],r["symbol"]) for r in rows}==universe and p["finality_verified"] is False)
            result[key]={"sha256":obj["sha256"],"reference":features(p)}
        else:
            require(p["conditional_orders_verified"] is False and p["cash_reconciled"] is False)
            require(len(p["accounts"])==len(broker["observation"]["accounts"]))
            result[key]={"sha256":obj["sha256"],"reference":p}
    return result

def extend_departments(report,extensions):
    departments=report["departmental_outputs"]
    if "candles" in extensions:
        c=extensions["candles"]["reference"];tech=departments["TECH"]
        observed=sum(bool(x["frames"]) for x in c["rows"])
        tech["facts"]["held_chart_reference"]=c
        tech["facts"]["held_symbols_with_bars"]=observed
        if observed:tech["state"]="PARTIAL_REFERENCE"
        from reference_case_chain import reconcile_held_coverage
        reconcile_held_coverage(report,c)
    if "orders" in extensions:
        p=extensions["orders"]["reference"];ex=departments["EXEC"]
        ex["facts"]={"ordinary_open_query_complete":p["ordinary_open_scope_complete"],
                     "closed_window_query_complete":p["closed_window_complete"],
                     "ordinary_open_count":sum(len(x["OPEN"]["orders"]) for x in p["accounts"]) if p["ordinary_open_scope_complete"] else None,
                     "conditional_orders_verified":False,"observed_at":p["observed_at"]}
        if p["ordinary_open_scope_complete"] or p["closed_window_complete"]:ex["state"]="PARTIAL_REFERENCE"
        departments["RISK"]["facts"]["ordinary_open_reference"]=ex["facts"].copy()
        departments["PERF"]["facts"]["closed_order_reference"]={"window_complete":p["closed_window_complete"],
          "basis":p["closed_window_basis"],"realized_pnl":None}
    report["read_extensions"]=extensions
    from reference_case_chain import refresh_held_cases
    refresh_held_cases(report)
    return report

def attach_sop_readback(organization,archive,now):
    """Local-only adapter for the existing institutional ledger, called by
    the reviewed host runtime. No new data acquisition or remote disclosure.
    Archive must be an actual readback on the private encrypted mount.
    """
    from quantrade.institutional import sop_schedule as sop
    a.check()
    sop.load_baseline()
    require(now.utcoffset() is not None)
    p=a.private_file(Path(archive))
    require(p.parent==a.ROOT and p.name.startswith("daily-work-"))
    obj=read_private(p,"review")
    r=obj["review"]
    day=datetime.fromisoformat(r["date"]).date()
    observed=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc)
    require(observed<=now and observed.astimezone(a.KST).date()==day)
    require(p.name=="daily-work-"+day.isoformat()+"-"+obj["sha256"]+".json")
    require(r["schema"]=="QT-LOCAL-DAILY-WORK-v1" and r["state"]=="REFERENCE_ONLY_BLOCKED_DECISION")
    require(r["order_authorized"] is False and r["decision_authorized"] is False)
    bp=a.ROOT/(day.isoformat()+".json")
    a.verify(bp)
    require(read_private(bp,"observation")["sha256"]==r["broker_sha256"])
    if r["market_sha256"] is not None:
        historical_public_reference(r["market_sha256"],day.isoformat(),observed)
    occurrence=next(x for x in sop.period_plan(day) if x["sop"]=="EVENING")
    require(observed>=datetime.fromisoformat(occurrence["window_start"]))
    wid=organization.stage_sop_reference(occurrence)
    aid=organization.record_sop_local_receipt(wid,{"schema":"QT-SOP-LOCAL-RECEIPT-v1",
        "review_sha256":obj["sha256"],"broker_sha256":r["broker_sha256"],
        "market_sha256":r["market_sha256"],"observed_at":observed.isoformat(),"state":r["state"]})
    return {"work_order_id":wid,"artifact_id":aid,"handoff_accepted":False,"order_authorized":False}

def attach_quantity_review(report, previous, broker, *, as_of):
    from local_department_review import compare_observed_securities
    from ordinary_quantity_review import quantity_review
    current = broker["observation"]
    require(datetime.fromisoformat(current["finished_at"]) <= as_of)
    movement = None
    opening = None
    if previous is not None:
        opening = previous["observation"]
        movement = compare_observed_securities(opening, current)
        movement["previous_broker_sha256"] = previous["sha256"]
    report["inventory_movement"] = movement
    orders = report["read_extensions"].get("orders")
    packet = orders["reference"] if orders else None
    if packet is not None:
        require(packet["broker_sha256"] == broker["sha256"])
    result = quantity_review(opening, current, movement, packet, as_of)
    result.update(previous_broker_sha256=previous["sha256"] if previous else None,
                  current_broker_sha256=broker["sha256"], orders_sha256=orders["sha256"] if orders else None)
    departments = report["departmental_outputs"]
    departments["EXEC"]["facts"]["quantity_comparison"] = result
    summary = {k:result[k] for k in ("state","reason","currencies","cash_reconciled","nav_reconciled",
                                     "realized_pnl","total_return","account_scope_reconciled")}
    for role in ("PERF", "RISK"):
        departments[role]["facts"]["quantity_comparison"] = summary.copy()


def main():
    os.umask(0o077);a.check()
    day=datetime.now(a.KST).date().isoformat()
    bp=a.ROOT/(day+".json");a.verify(bp)
    b=read_private(bp,"observation");p=read_private(a.ROOT/("portfolio-"+day+".json"),"report")
    m=public_today(day);r=review(day,b,p["report"],m,load())
    as_of=datetime.now(timezone.utc)
    r=extend_departments(r,read_extensions(day,b,as_of=as_of))
    # Compare only the immediately preceding available actual observation.
    # This is inventory movement, never reconciled flow-adjusted performance.
    prior=sorted(x for x in a.ROOT.glob("????-??-??.json") if x.stem<day)
    previous=None
    if prior:
        a.verify(prior[-1])
        require(datetime.fromtimestamp(prior[-1].stat().st_mtime, timezone.utc) <= as_of)
        previous=read_private(prior[-1],"observation")
    attach_quantity_review(r,previous,b,as_of=as_of)
    raw=a.canon(r);envelope=a.canon({"sha256":hashlib.sha256(raw).hexdigest(),"review":r})
    dst=a.ROOT/("daily-work-"+day+"-"+hashlib.sha256(raw).hexdigest()+".json")
    if not dst.exists():a.atomic(dst,envelope)
    require(a.private_file(dst).read_bytes()==envelope)
    print("QT_DAILY_WORK_ARCHIVED INTEGRITY_PASS market_present="+str(m is not None)+" order_authorized=false",flush=True)
if __name__=="__main__":
    try:main()
    except Exception:
        print("QT_DAILY_WORK_BLOCKED",flush=True);sys.exit(2)
