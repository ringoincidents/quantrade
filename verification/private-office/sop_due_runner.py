"""Execute bounded read-only SOP research attempts against existing local
archives. Uses the canonical WorkOrder/Artifact ledger, not a parallel queue.
No historical observation is called live. No attempt is accepted investment work.
"""
from datetime import datetime,timedelta,timezone
from pathlib import Path
from contextlib import contextmanager, nullcontext
import fcntl, json, os, stat, time, uuid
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

@contextmanager
def _writer(conn, cycle_lock):
    """Reuse the local service's existing writer lock, including direct reruns."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    if not path:  # Private in-memory test kernel.
        yield
        return
    lock_path = Path(path).with_name("sop-cycle.lock")
    if cycle_lock is None:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        stream = os.fdopen(fd, "r+")
    else:
        stream = nullcontext(cycle_lock)
    with stream as lock:
        info = os.fstat(lock.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or info.st_nlink != 1 or stat.S_IMODE(info.st_mode) != 0o600
                or not os.path.samestat(info, lock_path.lstat())):
            raise ValueError("SOP_WRITER_LOCK")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _reconcile(org, enabled):
    """Classify abandoned starts under the exclusive cycle lock, including
    those outside today's inventory or the publisher's ten-row window.
    Recovery time is not an execution end. No result is fabricated.
    """
    from sop_execution import check_start, recovery_record
    from sop_status_transport import UNRESOLVED_AFTER
    pending = set()
    counts = {"result_on_file": 0, "no_linked_result": 0, "unresolved": 0}
    with org.conn:
        org.conn.execute("BEGIN IMMEDIATE")
        if not org.kernel.verify_ledger_chain():
            raise ValueError("LEDGER_INTEGRITY")
        starts = org.conn.execute("""WITH runs AS (
                SELECT aggregate_id, count(*) AS n,
                       sum(event_type='SOP_EXECUTION_STARTED') AS starts,
                       sum(event_type IN ('SOP_EXECUTION_RECORDED','SOP_EXECUTION_FAILED',
                                          'SOP_EXECUTION_RECONCILED')) AS ends
                FROM ledger_events WHERE aggregate_type='SOPExecution' GROUP BY aggregate_id
            ) SELECT ledger_id, e.aggregate_id, payload, occurred_at, n
            FROM ledger_events e JOIN runs r ON e.aggregate_id=r.aggregate_id
            WHERE e.aggregate_type='SOPExecution' AND e.event_type='SOP_EXECUTION_STARTED'
              AND (r.n!=2 OR r.starts!=1 OR r.ends!=1)
            ORDER BY ledger_id""").fetchall()
        now = int(time.time())
        for start_id, run_id, raw, at, size in starts:
            start = json.loads(raw)
            occurrence = check_start(org.conn, start, at)
            stamp = datetime.fromisoformat(at)
            if stamp.utcoffset() is None or not 0 <= int(stamp.timestamp()) <= now:
                raise ValueError("EXECUTION_TIME")
            wid = start["work_order_id"]
            if size != 1 or not enabled or now - int(stamp.timestamp()) <= UNRESOLVED_AFTER:
                pending.add(wid)
                counts["unresolved"] += 1
                continue
            recovery = recovery_record(org.conn, start, occurrence, start_id, at)
            counts[recovery["resolution"].lower()] += 1
            org.kernel._ledger("SOPExecution", run_id, "SOP_EXECUTION_RECONCILED", recovery)
    return pending, counts


def entry_reference_status(loader, now):
    """Admit only the closed-schema owner-local receipt, not report data.

    The caller must separately authorize the local reader and its identity.
    No provider call, no new duty, no change to accepted/decision states.
    """
    try:
        p=loader(now)
        fields={"schema","state","storage_verified","report_verified","reference_only",
                "backup_verified","deployment_authorized","trade_authorized"}
        states={"BLOCKED","FEATURE_DISABLED","STAGE_A_PRIVATE_DATA_PROHIBITED",
                "MOUNT_GATE_UNAVAILABLE","NO_REPORT","STORE_BUSY_OR_WAL",
                "STORE_FORMAT_UNVERIFIED","STORE_CHANGED","FUTURE_REPORT",
                "SYNTHETIC_NOT_ADMITTED","STALE_REPORT","REFERENCE_ONLY"}
        if (type(p) is not dict or set(p)!=fields or p["schema"]!="QT_F08_LOCAL_PREFLIGHT_V1"
                or p["state"] not in states
                or type(p["storage_verified"]) is not bool
                or type(p["report_verified"]) is not bool
                or p["reference_only"] is not True
                or any(p[k] is not False for k in ("backup_verified","deployment_authorized","trade_authorized"))
                or p["report_verified"]!=(p["state"]=="REFERENCE_ONLY")
                or (p["report_verified"] and not p["storage_verified"])):
            raise ValueError("ENTRY_RECEIPT")
        return {"state":p["state"],"report_integrity_checked":p["report_verified"],
                "actual_finality_verified":False,"decision_authorized":False}
    except (OSError,ValueError,KeyError,TypeError,AttributeError,ArithmeticError,RecursionError):
        return {"state":"BLOCKED","report_integrity_checked":False,
                "actual_finality_verified":False,"decision_authorized":False}


def run(org, now, *, input_loader=load_inputs, track_execution=False, cycle_lock=None,
        entry_reference_loader=None):
    if type(track_execution) is not bool:
        raise ValueError("EXECUTION_FLAG")
    with _writer(org.conn, cycle_lock):
        pending, recovery = _reconcile(org, track_execution)
        result = _run_due(org, now, input_loader, track_execution, pending, entry_reference_loader)
        if track_execution or pending:
            result["execution_recovery"] = recovery
        return result


def _run_due(org, now, input_loader, track_execution, pending, entry_reference_loader=None):
    day=now.astimezone(sop.KST).date()
    rows=sop.due_inventory(day-timedelta(days=1),day,now)
    from sop_execution import used_slots
    staged = []
    for row in rows:
        if row["trigger"]!="SCHEDULED" or row["window_start"] is None:continue
        if row["schedule_state"] not in ("DUE","WINDOW_ELAPSED"):continue
        occ={k:v for k,v in row.items() if k!="schedule_state"}
        staged.append((org.stage_sop_reference(occ), row))
    slots, invalid = used_slots(org.conn, {wid for wid, _ in staged})
    selected=[];projection=None;loaded=False;input_failed=False;deferred=0
    for wid, row in staged:
        if wid in pending or wid in invalid:continue
        end=datetime.fromisoformat(row["window_end"])
        period=row["scope"] in PERIODS
        slot=now.astimezone(sop.KST).date().isoformat() if period and now<end else "FINAL" if period else "SESSION"
        ref = "sop-attempt:" + slot
        if (wid, ref) in slots:continue
        # Report is produced separately after the existing 19:55 batch.
        if row["sop"]=="EVENING" and now<sop.local(day,19,55) and now<=end:continue
        # Record actual computation boundaries, not scheduled windows.
        # Missed windows never become a fabricated execution.
        eligible=now<=end+timedelta(minutes=5)
        if input_failed and eligible:
            deferred+=1;continue
        run_id=uuid.uuid4().hex if track_execution and eligible else None
        if run_id:
            start = {"work_order_id": wid, "role": row["owner"], "slot": slot, "checked_at": now.isoformat()}
            org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_STARTED",start)
        try:
            if eligible and not loaded:
                try:projection=inputs_projection(*input_loader(now),now);loaded=True
                except (ValueError,OSError,KeyError,TypeError,ArithmeticError,AttributeError,IndexError,RecursionError):
                    # Do not consume the attempt slot; eligible duties may retry
                    # next cycle. Missed windows still get their actual record.
                    input_failed=True;deferred+=1
                    if run_id:org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_FAILED",
                        dict(start, failure_code="INPUT") if os.getenv("QT_SOP_WORK_TRACE_ENABLED")=="1" else start)
                    continue
            result=evaluate(row,now,projection)
            if entry_reference_loader is not None and row["sop"]=="EVENING" and eligible:
                result["facts"]["entry_reference"]=entry_reference_status(entry_reference_loader,now)
            slots[wid, ref] = org.record_sop_attempt(wid,result,execution_id=run_id)
        except Exception:
            if run_id:
                # A writer may already have committed before a caller failed.
                if org.conn.execute("""SELECT count(*) FROM ledger_events
                        WHERE aggregate_type='SOPExecution' AND aggregate_id=?""", (run_id,)).fetchone()[0] == 1:
                    org.kernel.record_activity("SOPExecution",run_id,"SOP_EXECUTION_FAILED",
                        dict(start, failure_code="PROCESS") if os.getenv("QT_SOP_WORK_TRACE_ENABLED")=="1" else start)
            raise
        selected.append(result["state"])
    return {"new_attempts":len(selected),"partial_reference":selected.count("PARTIAL_REFERENCE"),
            "blocked":selected.count("BLOCKED"),"missed_window":selected.count("MISSED_WINDOW"),
            "input_failed":input_failed,"deferred_input_failure":deferred,
            **({"invalid_attempt_history":len(invalid)} if invalid else {}),
            "accepted":0,"order_authorized":False}
