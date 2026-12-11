"""Read-only research handoff admission and task-specific input audit.
Existing SOP WorkOrder/Artifact ledger only; no active dispatch or acceptance.
Run only under the existing local-cycle lock; dry-run is default.
"""
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
from quantrade.institutional import sop_schedule as sop

MANIFEST="governance/operations/QT_OPERATIONAL_RESEARCH_HANDOFF_20261209.reference.json"
IDS={f"HO-{i:02}" for i in range(1,22)}
# Only task-specific evidence, not a generic departmental success.
# Values are restricted to count/status fields, not account identifiers or amounts.

def portfolio_scenarios(positions):
    """Observed securities only: compare unmodified exposure to hypothetical
    proportional reductions, with symmetric price stress. Not a trade plan;
    no assumption that cash, NAV, liquidity, FX or transaction costs are known.
    """
    from decimal import Decimal, localcontext, Context
    if not isinstance(positions,list) or not positions:return None
    with localcontext(Context(prec=50)):
        by={}
        for p in positions:
            c=p["currency"];v=Decimal(p["value"])
            if c not in ("KRW","USD") or not v.is_finite() or v<0:raise ValueError("SCENARIO_VALUE")
            by[c]=by.get(c,Decimal(0))+v
        result={}
        for c,total in sorted(by.items()):
            if total<=0:continue
            rows=[]
            for fraction in (Decimal("0"),Decimal("0.10"),Decimal("0.20")):
                exposed=total*(1-fraction)
                rows.append({"hypothetical_removed_fraction":str(fraction),
                    "down20_native":str(-exposed*Decimal(".20")),
                    "up20_native":str(exposed*Decimal(".20")),
                    "exposure_removed_native":str(total*fraction)})
            result[c]=rows
        return result or None

def case_chain_reference(report):
    """Count task-specific reference outputs, not accepted independent work.
    Never copy asset identifiers, account values or arbitrary stage facts.
    """
    from reference_case_chain import verify,digest
    chain=(report or {}).get("reference_case_chain")
    if chain is None:return None
    verify(chain)
    if any(chain[k]!=report.get(k) for k in ("broker_sha256","market_sha256")):
        raise ValueError("HANDOFF_CASE_SOURCE_MISMATCH")
    return chain,digest(chain)

def audit_task(t, report, schedule):
    h=t["id"]
    facts={}
    missing=["ORIGINAL_RESEARCH_ARTIFACT_RECONCILIATION","TASK_SPECIFIC_INDEPENDENT_ACCEPTANCE"]
    d=(report or {}).get("departmental_outputs",{})
    cov=(report or {}).get("coverage",{})
    if h=="HO-11" and cov:
        required=cov["required_cells"];reference=cov["reference_cells"];verified=cov["verified_daily_cells"]
        if not 0<=verified<=reference<=required:raise ValueError("COVERAGE_COUNTS")
        facts={"required_cells":required,"reference_cells":reference,"verified_daily_cells":verified,
               "missing_reference_cells":required-reference,"issuer_count":cov["issuer_count"]}
        missing += ["OFFICIAL_CLOSE_FINALITY","SOURCE_PARITY","TEN_SESSIONS"]
    elif h=="HO-02":
        rotation = d.get("STR", {}).get("facts", {}).get("sector_rotation", {})
        if rotation.get("state") == "OBSERVED_REFERENCE" and rotation.get("mode") == "OBSERVED":
            facts = {"observed_sectors":rotation["sector_count"], "session":rotation["session"],
                     "sector_panel_sha256":rotation["source_sha256"], "capital_flows_verified":False}
        else:
            missing.append(rotation.get("reason") or "OBSERVED_SECTOR_PANEL_REQUIRED")
        missing += ["DIRECT_SECTOR_FLOWS", "FUNDED_ALTERNATIVES_AND_COSTS", "OUT_OF_SAMPLE_VALIDATION"]
    elif h in ("HO-08","HO-15"):
        bound=case_chain_reference(report)
        if bound:
            chain,sha=bound
            # Only the sample cases have the TECH/STR opportunity route.
            sample=chain["cases"]
            if h=="HO-08":
                comparisons=[n["facts"]["opportunity_comparison"] for c in sample for n in c["stages"]
                    if n["owner"]=="PORT" and "opportunity_comparison" in n["facts"]]
                if comparisons:
                    facts={"case_chain_sha256":sha,"reference_candidate_count":len(comparisons),
                        "cases_with_comparable_holdings":sum(x["comparable_count"]>0 for x in comparisons),
                        "expected_replacement_verified":False,"full_universe_verified":False}
            else:
                challenges=[n for c in sample+chain["held_cases"] for n in c["stages"]
                    if n["owner"]=="CTR" and n["state"]=="REFERENCE_ONLY" and "mechanical_challenge_flags" in n["facts"]]
                if challenges:
                    facts={"case_chain_sha256":sha,"mechanical_challenge_count":len(challenges),
                        "flagged_case_count":sum(bool(n["facts"]["mechanical_challenge_flags"]) for n in challenges),
                        "independent_challenge_count":0,"committee_accepted":False}
        missing += (["FULL_CANDIDATE_UNIVERSE","POINT_IN_TIME_DATA","OOS_NET_PERFORMANCE","FUNDED_ALTERNATIVES"] if h=="HO-08"
            else ["INDEPENDENT_COUNTER_REVIEW","EXACT_CASE_EVIDENCE","AUTHORIZED_COMMITTEE_DOCKET"])
    elif h=="HO-10" and (report or {}).get("positions"):
        scenarios=portfolio_scenarios(report["positions"])
        if scenarios:
            # Actual values remain in the encrypted report; only metadata in
            # the handoff receipt. No candidate, execution or expected return.
            facts={"securities_scenarios_computed":True,"currency_groups":len(scenarios),
                   "scenario_count_per_currency":3,"scenario_sha256":hashlib.sha256(json.dumps(scenarios,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
                   "nav_reconciled":False,"replacement_ranked":False}
        missing += ["RECONCILED_CASH_NAV","FUNDED_ALTERNATIVES","VALUATION","COSTS","INDEPENDENT_RISK"]
    elif h=="HO-12" and schedule:
        facts={"expected":schedule["expected_count"],"registration":schedule["registration_counts"],
               "verified_completed":schedule["verified_completed"]}
        missing += ["EIGHT_LIVE_DRILLS","24H_72H_7D_RECEIPTS"]
    elif h=="HO-13" and d.get("EXEC",{}).get("facts"):
        x=d["EXEC"]["facts"]
        facts={k:x[k] for k in ("ordinary_open_query_complete","closed_window_query_complete","conditional_orders_verified") if k in x}
        missing += ["BROKER_CASH","FILLS_RECONCILIATION","CONDITIONAL_ORDERS"]
    elif h in {"HO-03","HO-04","HO-05"}:
        chart=d.get("TECH",{}).get("facts",{}).get("held_chart_reference",{})
        key={"HO-03":"bollinger_percent_b","HO-04":"ma_width","HO-05":"ma25_deviation"}[h]
        frames=[f["research_features"] for row in chart.get("rows",[]) for f in row.get("frames",{}).values() if f.get("research_features")]
        daily_frames=[row["frames"]["daily"]["research_features"] for row in chart.get("rows",[]) if row.get("frames",{}).get("daily",{}).get("research_features")]
        # BNF25 denotes daily bars, not 25 minutes. Other two count
        # individual observed frame calculations, not issuer acceptance.
        selected=daily_frames if h=="HO-05" else frames
        observed=sum(f.get(key) is not None for f in selected)
        if observed:
            facts={"computed_reference_frames":observed,"metric":key,"finality_verified":False,"strategy_validated":False}
        if h == "HO-04":
            counts = {frame: 0 for frame in ("W", "M", "Y")}
            for row in chart.get("rows", []):
                daily = row.get("frames", {}).get("daily", {})
                for frame, summary in daily.get("multiframe", {}).get("frames", {}).items():
                    counts[frame] += len(summary["periods"])
            if any(counts.values()):
                facts.update(observed_period_counts=counts, calendar_verified=False,
                             corporate_actions_verified=False, finality_verified=False)
                missing += ["TRADING_SESSION_COVERAGE", "CORPORATE_ACTION_PARITY"]
        missing += {"HO-03":["ORIGINAL_FOUR_METHODS","FINAL_BARS","OOS_BACKTEST"],"HO-04":["FINAL_BARS","ALL_TIMEFRAMES","MA_PARITY","HOLDOUT"],"HO-05":["PIT_UNIVERSE","DELISTINGS","COSTS","OOS_BACKTEST"]}[h]
    elif h=="HO-14" and d.get("PERF",{}).get("facts"):
        x=d["PERF"]["facts"]
        facts={"unrealized_pnl_missing_count":sum(x["missing_pnl_positions"].values()),"total_return_available":x["total_return"] is not None}
        missing += ["CASH_FLOWS","DIVIDENDS","FILLS","FX","TWR_RECONCILIATION"]
    elif h=="HO-18" and d.get("CLI",{}).get("facts"):
        x=d["CLI"]["facts"]
        facts={"observed_accounts":x["accounts"],"observed_holdings":x["holdings"]}
        missing += ["EXPLICIT_FOUNDER_AVAILABILITY","MANDATE","RECONCILED_NAV"]
    elif h=="HO-20" and "securities_stress_native" in d.get("RISK",{}).get("facts",{}):
        x=d["RISK"]["facts"]
        facts={"securities_stress_computed":True,"nav_stress_available":x["actual_nav_stress"] is not None}
        missing += ["EXACT_PLAN","INDEPENDENT_RISK","LIQUIDITY","FULL_EXPOSURE"]
    else:
        missing += ["TASK_SPECIFIC_HANDLER_OR_INPUTS_NOT_VERIFIED"]
    return {"state":"PARTIAL_INPUT_AUDIT" if facts else "BLOCKED","facts":facts,
            "missing":missing,"required_inputs":t["inputs"],"required_method":t["work"],
            "acceptance_criteria":t["acceptance"],"independent_review":False,
            "handoff_accepted":False,"decision_authorized":False,"order_authorized":False}

def manifest(root):
    raw=(Path(root)/MANIFEST).read_bytes()
    obj=json.loads(raw);tasks=obj["tasks"]
    if obj["schema"]!="QT_OPERATIONAL_RESEARCH_HANDOFF_V1" or obj["status"]!="PROPOSED_REFERENCE_NOT_ACTIVE":
        raise ValueError("HANDOFF_MANIFEST")
    if len(tasks)!=21 or {t["id"] for t in tasks}!=IDS or {t["owner"] for t in tasks}!=set(sop.ROLES):
        raise ValueError("HANDOFF_SCOPE")
    for t in tasks:
        if t["receiver"] not in sop.ROLES or t["owner"]==t["receiver"] or any(t[k] is not False for k in ("independently_accepted","decision_authorized","order_authorized")):
            raise ValueError("HANDOFF_AUTHORITY")
    return obj,hashlib.sha256(raw).hexdigest()

def run(org,now,report=None,report_sha=None,*,root=sop.ROOT,commit=False):
    sop.load_baseline(root)
    if now.utcoffset() is None:raise ValueError("CLOCK")
    m,digest=manifest(root)
    if report is not None:
        if not isinstance(report_sha,str) or len(report_sha)!=64 or any(c not in "0123456789abcdef" for c in report_sha):
            raise ValueError("REPORT_HASH")
        if hashlib.sha256(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()!=report_sha:
            raise ValueError("REPORT_HASH_MISMATCH")
        if report["decision_authorized"] is not False or report["order_authorized"] is not False:
            raise ValueError("REPORT_AUTHORITY")
    day=now.astimezone(sop.KST).date()
    schedule=sop.reconcile_schedule(org,day-timedelta(days=1),day,now,root=root)
    rows=[]
    for t in m["tasks"]:
        result=audit_task(t,report,schedule)
        result.update({"package_id":t["id"],"manifest_sha256":digest,"report_sha256":report_sha,
                       "owner":t["owner"],"receiver":t["receiver"],"source":t["source"],
                       "broker_sha256":(report or {}).get("broker_sha256"),"market_sha256":(report or {}).get("market_sha256")})
        # Versioned reference only; not a second active queue or scheduled duty.
        occ=sop.occurrence("RESEARCH","HANDOFF",t["id"]+":"+digest,None,None,
            task=(t["title"],t["owner"],t["receiver"],(t["inputs"],)),
            trigger="EVENT_REFERENCE",source=t["source"])
        if commit:
            wid=org.stage_sop_reference(occ)
            ref="sha256:"+hashlib.sha256(json.dumps(result,sort_keys=True,separators=(",",":")).encode()).hexdigest()
            old=org.conn.execute("SELECT artifact_id,metadata_json FROM artifacts WHERE work_order_id=? AND artifact_type='RESEARCH_HANDOFF_INPUT_AUDIT' AND content_ref=?",(wid,ref)).fetchall()
            if old:
                if len(old)!=1 or json.loads(old[0]["metadata_json"])!=result:raise ValueError("HANDOFF_ARTIFACT_CONFLICT")
            else:
                org.create_artifact(wid,"RESEARCH_HANDOFF_INPUT_AUDIT",t["title"],content_ref=ref,metadata=result)
        rows.append(result)
    return {"schema":"QT-HANDOFF-INPUT-AUDIT-v1","manifest_sha256":digest,"packages":len(rows),
            "registered":len(rows) if commit else 0,"partial_input_audits":sum(r["state"]=="PARTIAL_INPUT_AUDIT" for r in rows),
            "blocked":sum(r["state"]=="BLOCKED" for r in rows),"accepted":0,
            "order_authorized":False,"decision_authorized":False,"rows":rows}

def run_archived(org,now,*,root=sop.ROOT,commit=False):
    """Select a same-day report bound to independently hash-checked local
    source archives. Called under the existing encrypted SOP cycle lock.
    Never fetches credentials, market quotes, or orders."""
    import broker_archive as a
    import broker_daily_work as daily
    from sop_due_runner import load_inputs
    a.check()
    broker,market=load_inputs(now)
    if broker is None or market is None:raise ValueError("HANDOFF_SOURCE_MISSING")
    day=now.astimezone(sop.KST).date().isoformat()
    candidates=[]
    for p in a.ROOT.glob("daily-work-"+day+"-*.json"):
        observed=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc)
        if observed>now or observed.astimezone(sop.KST).date().isoformat()!=day:continue
        candidates.append((observed,p))
    for observed,p in sorted(candidates,reverse=True):
        x=daily.read_private(p,"review");r=x["review"]
        if r["date"]!=day or r["schema"]!="QT-LOCAL-DAILY-WORK-v1":raise ValueError("HANDOFF_REPORT_SCHEMA")
        if p.name!="daily-work-"+day+"-"+x["sha256"]+".json":raise ValueError("HANDOFF_REPORT_FILENAME")
        if r["broker_sha256"]!=broker["sha256"] or r["market_sha256"]!=market[1]:continue
        if datetime.fromisoformat(broker["observation"]["finished_at"]).astimezone(sop.KST).date().isoformat()!=day:raise ValueError("HANDOFF_STALE_BROKER")
        return run(org,now,r,x["sha256"],root=root,commit=commit)
    raise ValueError("HANDOFF_MATCHED_ARCHIVE_MISSING")
