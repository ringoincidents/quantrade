"""Execute bounded read-only SOP research attempts against existing local
archives. Uses the canonical WorkOrder/Artifact ledger, not a parallel queue.
No historical observation is called live. No attempt is accepted investment work.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import json,uuid
import broker_archive as a
import broker_daily_work as daily
from broker_local_assessment import assess
from ips_diagnostic import load
from quantrade.institutional import sop_schedule as sop
from reference_assessment import assessment

PERIODS={"WEEKLY","MONTHLY","QUARTERLY","ANNUAL_TOPIC"}

def load_inputs(now):
    """Latest as-of inputs, up to seven calendar days old. Existing source
    ownership and archive hash checks remain mandatory; no new API requests."""
    a.check()
    broker=market=None
    day=now.astimezone(sop.KST).date()
    for i in range(8):
        d=(day-timedelta(days=i)).isoformat()
        if broker is None:
            p=a.ROOT/(d+".json")
            if p.exists():
                a.verify(p);x=daily.read_private(p,"observation")
                t=datetime.fromisoformat(x["observation"]["finished_at"])
                if t.utcoffset() is None or t.astimezone(sop.KST).date().isoformat()!=d or t>now:
                    raise ValueError("BROKER_ASOF")
                broker=x
        if market is None:
            m=daily.public_today(d)
            if m is not None:
                if datetime.fromtimestamp(m[0]/1e9,timezone.utc)>now:raise ValueError("MARKET_ASOF")
                p=m[2].get("price_reference")
                f=m[2].get("fundamental")
                for x,key in ((p,"captured_at"),(f,"observed_at")):
                    if x:
                        t=datetime.fromisoformat(x[key])
                        if t.utcoffset() is None or t>now:raise ValueError("MARKET_ASOF")
                market=m
        if broker is not None and market is not None:break
    return broker,market

def inputs_projection(broker,market,now,*,extension_loader=daily.read_extensions):
    evidence={};outputs={};as_of={}
    if broker is not None:
        s=broker["observation"];evidence["broker"]=broker["sha256"];as_of["broker"]=s["finished_at"]
        p=assess(s,load());p["source_sha256"]=broker["sha256"]
        report=daily.review(datetime.fromisoformat(s["finished_at"]).astimezone(sop.KST).date().isoformat(),
                            broker,p,market,load())
        day=datetime.fromisoformat(s["finished_at"]).astimezone(sop.KST).date().isoformat()
        extensions=extension_loader(day,broker,as_of=now)
        report=daily.extend_departments(report,extensions)
        for key,x in extensions.items():evidence[key]=x["sha256"]
        outputs=report["departmental_outputs"]
    if market is not None:
        evidence["market"]=market[1];as_of["market_archive"]=datetime.fromtimestamp(market[0]/1e9,timezone.utc).isoformat()
        if broker is None:
            r=daily.market_assessment(market)
            for role in ("MACRO","TECH","FUND","DATA"):
                d=r["departments"][role]
                outputs[role]={"state":"PARTIAL_REFERENCE" if d["reference_cells"] else "BLOCKED",
                    "facts":{"reference_cells":d["reference_cells"],"required_cells":d["required_cells"],
                             "market_facts":{k:v for k,v in r["facts"].items() if k.startswith("MARKET:")} if role=="MACRO" else {}},
                    "missing":d["blockers"]}
    return outputs,evidence,as_of

def evaluate(row,now,inputs):
    """One scheduled attempt. This is a distinct, actual deterministic
    computation of available reference evidence and blockers, not live advice."""
    end=datetime.fromisoformat(row["window_end"])
    period=row["scope"] in PERIODS
    slot=now.astimezone(sop.KST).date().isoformat() if period and now<end else "FINAL" if period else "SESSION"
    base={"schema":"QT-SOP-ATTEMPT-v1","slot":slot,"role":row["owner"],"receiver":row["receiver"],
          "sop_key":row["key"],"checked_at":now.isoformat(),"state":"BLOCKED","facts":{},
          "missing":list(row["requires"]),"evidence":{},"order_authorized":False,"decision_authorized":False,
          "handoff_accepted":False,"independent_review":False}
    if now>end+timedelta(minutes=5):
        return {**base,"state":"MISSED_WINDOW","missing":["SCHEDULE_WINDOW_ELAPSED",*row["requires"]]}
    if inputs is None:return base
    outputs,evidence,as_of=inputs
    role=row["owner"];out=outputs.get(role)
    if out:
        base["facts"]={"reference_output":out["facts"],"source_as_of":as_of}
        base["missing"]=sorted(set(base["missing"]+out["missing"]))
        base["state"]=out["state"]
        base["evidence"]=evidence
    if row["sop"]=="NO_NEW_ORDER":
        base["facts"]["automatic_order_disabled"]=True
        base["facts"]["actual_open_order_status"]=None
    # Close observation is not an official finality event. Intraday duties
    # cannot pass with daily/archive reference inputs. Period duties cannot
    # pass with one observation. Explicitly retain all material requirements.
    return base

def run(org,now,*,input_loader=load_inputs,track_execution=False):
    if type(track_execution) is not bool:raise ValueError("EXECUTION_FLAG")
    day=now.astimezone(sop.KST).date()
    rows=sop.due_inventory(day-timedelta(days=1),day,now)
    selected=[];projection=None;loaded=False;input_failed=False;deferred=0
    for row in rows:
        if row["trigger"]!="SCHEDULED" or row["window_start"] is None:continue
        if row["schedule_state"] not in ("DUE","WINDOW_ELAPSED"):continue
        end=datetime.fromisoformat(row["window_end"])
        period=row["scope"] in PERIODS
        slot=now.astimezone(sop.KST).date().isoformat() if period and now<end else "FINAL" if period else "SESSION"
        occ={k:v for k,v in row.items() if k!="schedule_state"}
        wid=org.stage_sop_reference(occ)
        existing=org.conn.execute("SELECT 1 FROM artifacts WHERE work_order_id=? AND artifact_type='SOP_REFERENCE_ATTEMPT' AND content_ref=?",(wid,"sop-attempt:"+slot)).fetchone()
        if existing:continue
        # Report is produced separately after the existing 19:55 batch.
        if row["sop"]=="EVENING" and now<sop.local(day,19,55) and now<=end:continue
        # Record actual computation boundaries, not scheduled windows.
        # Missed windows never become a fabricated execution.
        eligible=now<=end+timedelta(minutes=5)
        if input_failed and eligible:
            deferred+=1;continue
        run_id=uuid.uuid4().hex if track_execution and eligible else None
        if run_id:
            org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_STARTED",
                {"work_order_id":wid,"role":row["owner"]})
        try:
            if eligible and not loaded:
                try:projection=inputs_projection(*input_loader(now),now);loaded=True
                except (ValueError,OSError,KeyError,TypeError,ArithmeticError):
                    # Do not consume the attempt slot; eligible duties may retry
                    # next cycle. Missed windows still get their actual record.
                    input_failed=True;deferred+=1
                    if run_id:org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_FAILED",
                        {"work_order_id":wid,"role":row["owner"]})
                    continue
            result=evaluate(row,now,projection)
            aid=org.record_sop_attempt(wid,result)
        except Exception:
            if run_id:
                org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_FAILED",
                    {"work_order_id":wid,"role":row["owner"]})
            raise
        if run_id:
            org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_RECORDED",
                {"work_order_id":wid,"role":row["owner"],"artifact_id":aid,"state":result["state"]})
        selected.append(result["state"])
    return {"new_attempts":len(selected),"partial_reference":selected.count("PARTIAL_REFERENCE"),
            "blocked":selected.count("BLOCKED"),"missed_window":selected.count("MISSED_WINDOW"),
            "input_failed":input_failed,"deferred_input_failure":deferred,
            "accepted":0,"order_authorized":False}
