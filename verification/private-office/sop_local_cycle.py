"""Local encrypted institutional work cycle, no network or external AI.

Uses the existing institutional kernel, scheduled obligations and actual
broker/public archives. Only deterministic reference analysis is permitted.
Official acceptance, order authority and independent review stay blocked.
"""
import fcntl,json,os,sys
from datetime import datetime,timedelta,timezone
from pathlib import Path
import broker_archive as a
import broker_daily_work as daily
from quantrade.institutional import sop_schedule as sop
from quantrade.institutional.organization import OrganizationRuntime
from quantrade.institutional.service import InstitutionalKernel

def cycle(org,now,*,run_daily,archive_dir,attach,market_today=daily.public_today,clock=lambda:datetime.now(timezone.utc)):
    day=now.astimezone(sop.KST).date()
    first=day-timedelta(days=1)
    sop.stage_due_references(org,first,day,now)
    # Preserve installed collection and portfolio cadence; run after 19:55.
    evening=next(x for x in sop.period_plan(day) if x["sop"]=="EVENING")
    status="AWAIT_EVENING"
    if now>=sop.local(day,19,55):
        if not (archive_dir/(day.isoformat()+".json")).exists() or not (archive_dir/("portfolio-"+day.isoformat()+".json")).exists():
            status="AWAIT_ACTUAL_ACCOUNT_AND_PORTFOLIO"
        elif market_today(day.isoformat()) is None:
            status="AWAIT_PUBLIC_ARCHIVE"
        else:
            # Immutable reports may be updated when new verified inputs arrive.
            # The existing daily work routine reuses archive bytes, not API calls.
            run_daily()
            status="LOCAL_REFERENCE_ANALYZED"
    checked_at=clock()
    if checked_at<now or checked_at.astimezone(sop.KST).date()!=day:raise ValueError("CYCLE_CLOCK_CHANGED")
    receipts_seen=0
    for d in (first,day):
        for p in sorted(archive_dir.glob("daily-work-"+d.isoformat()+"-*.json")):
            # No backdated manufactured events. An actual earlier local report
            # remains evidence; its timestamp and hash are validated by adapter.
            if datetime.fromtimestamp(p.stat().st_mtime,sop.KST).date()!=d:continue
            if datetime.fromtimestamp(p.stat().st_mtime,timezone.utc)<datetime.fromisoformat(next(x for x in sop.period_plan(d) if x["sop"]=="EVENING")["window_start"]):continue
            attach(org,p,checked_at)
            receipts_seen+=1
    report=sop.reconcile_schedule(org,first,day,now)
    return {"schema":"QT-SOP-LOCAL-CYCLE-v1","as_of":checked_at.isoformat(),"reference_analysis":status,
            "expected":report["expected_count"],"registration":report["registration_counts"],
            "local_reference_receipts":report["local_reference_receipts"],"archive_receipts_seen":receipts_seen,
            "verified_completed":0,"independent_review_verified":False,"order_authorized":False}

def main():
    os.umask(0o077)
    a.check()
    sop.load_baseline()
    fd=os.open(a.ROOT/"sop-cycle.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"r+") as lock:
        a.private_file(a.ROOT/"sop-cycle.lock")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        db=a.ROOT/"institutional-work.sqlite"
        if db.exists():a.private_file(db)
        else:
            new=os.open(db,os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_WRONLY,0o600);os.close(new)
        kernel=InstitutionalKernel(str(db))
        try:
            if not kernel.verify_ledger_chain():raise ValueError("LEDGER_INTEGRITY")
            result=cycle(OrganizationRuntime(kernel),datetime.now(timezone.utc),run_daily=daily.main,
                archive_dir=a.ROOT,attach=daily.attach_sop_readback)
            from sop_due_runner import run
            result["scheduled_attempts"]=run(OrganizationRuntime(kernel),datetime.now(timezone.utc),
                cycle_lock=lock,track_execution=os.environ.get("QT_SOP_EXECUTION_ENABLED")=="1")
            attempts = result["scheduled_attempts"]
            if attempts["input_failed"] or attempts.get("invalid_attempt_history") or attempts.get("execution_recovery", {}).get("unresolved"):
                if not kernel.verify_ledger_chain():raise ValueError("LEDGER_INTEGRITY")
                print("QT_SOP_LOCAL_CYCLE_DEGRADED",json.dumps(result,sort_keys=True),flush=True)
                raise SystemExit(2)
            # Reference admission is explicit opt-in, not runtime policy activation.
            # No new timer; reuse the existing lock, archive and ledger.
            if os.environ.get("QT_RESEARCH_HANDOFF_REFERENCE_ENABLED")=="1":
                if result["reference_analysis"]=="LOCAL_REFERENCE_ANALYZED":
                    from research_handoff_audit import run_archived
                    handoff=run_archived(OrganizationRuntime(kernel),datetime.now(timezone.utc),commit=True)
                    result["research_handoff"]={k:v for k,v in handoff.items() if k!="rows"}
                else:
                    result["research_handoff"]={"state":"AWAIT_CURRENT_ARCHIVE","accepted":0,"order_authorized":False}
            if not kernel.verify_ledger_chain():raise ValueError("LEDGER_INTEGRITY")
            # Status only; never holdings, account IDs, credentials or amounts.
            print("QT_SOP_LOCAL_CYCLE",json.dumps(result,sort_keys=True),flush=True)
        finally:kernel.close()
if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("QT_SOP_LOCAL_CYCLE_BLOCKED",type(exc).__name__,flush=True);sys.exit(2)
