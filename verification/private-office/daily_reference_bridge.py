"""Bridge existing public-reference archives into daily analysis input inventory.

A bounded, opt-in verification boot only. No market session inference, no
SCENARIO relabeling, no actual portfolio, no recurring collector, no trade.
Archive readers authenticate raw/index consistency, not historical PIT.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from datetime import datetime, timezone
import treasury_archive
import bls_archive
import official_archive
from quantrade.institutional.daily_analysis_coverage import SLOTS, digest

ROUTES = (
    ("UST_PAR", "US", "rates_curve", "QT_TREASURY_ARCHIVE_DIR"),
    ("BLS_V1", "US", "economic_releases", "QT_BLS_REFERENCE_DB"),
    ("FED_H10", "KRX", "fx", "QT_FX_REFERENCE_DB"),
)

def inventory(results):
    """Public-reference attachment is not satisfaction of a daily coverage slot."""
    allowed={(venue,slot):source for source,venue,slot,_ in ROUTES}
    cells=[]
    for venue in ("KRX","US"):
        for slot in SLOTS["MARKET"]:
            source=allowed.get((venue,slot))
            row=results.get(source,{})
            state=("REFERENCE_ONLY" if row.get("state")=="ARCHIVE_VERIFIED"
                   else "BLOCKED" if source else "UNCONNECTED")
            cells.append({"venue":venue,"slot":slot,"source":source,
                          "state":state,"reference":row if state=="REFERENCE_ONLY" else None})
    report={"schema":"QT-PUBLIC-DAILY-INPUT-v0.1","environment":"PUBLIC_REFERENCE",
            "status":"INCOMPLETE","market_slots":len(cells),
            "reference_slots":sum(c["state"]=="REFERENCE_ONLY" for c in cells),
            "verified_daily_slots":0,"issuer_scope":"UNKNOWN",
            "portfolio_slots_unconnected":len(SLOTS["PORTFOLIO"]),
            "cells":cells,"session_verified":False,"scope_completeness_verified":False,
            "decision_authorized":False,"order_authorized":False}
    return {**report,"report_sha256":digest(report)}

def read_treasury(root):
    treasury_archive.capture(root)
    r=treasury_archive.read(root)
    d=r["data"]
    return {"state":r["state"],"source":r["source"],"capture_at":r["checked_at"],
            "sha256":r["raw_sha256"],"observation_date":d["observation_date"],
            "values":{"2y_pct":d["ust_par_2y_pct"],"10y_pct":d["ust_par_10y_pct"],
                      "10y_2y_bp":d["spread_10y_2y_bp"]},
            "age_days":d["age_calendar_days_et"]}

def read_bls(path):
    bls_archive.capture(path)
    r=bls_archive.read(path)
    return {"state":r["state"],"source":bls_archive.bls_direct.URL,
            "capture_at":r["checked_at"],"sha256":r["raw_sha256"],
            "rows":[{k:x[k] for k in ("source_series_id","observation_date","value","unit",
                    "mom_pct","yoy_pct","monthly_change_people","age_calendar_days")} for x in r["rows"]]}

def read_fx(path):
    official_archive.capture(path,"FED_H10","KRW_USD")
    r=official_archive.read(path,"FED_H10","KRW_USD")
    return {k:r[k] for k in ("state","source","series","capture_at","sha256",
            "latest_observation","latest_value","release_date","age_days")}

def collect(root, readers=(read_treasury,read_bls,read_fx)):
    """One call per approved source; no retry or fallback. Raw remains private."""
    root=Path(root)
    rates=root/"treasury";rates.mkdir(mode=0o700)
    paths=(rates,root/"bls.sqlite",root/"fx.sqlite")
    results={}; env={}
    for (source,venue,slot,var),path,reader in zip(ROUTES,paths,readers,strict=True):
        try:
            value=reader(path)
            if value.get("state")!="ARCHIVE_VERIFIED" or len(value.get("sha256",""))!=64:
                raise ValueError("ARCHIVE_CONTRACT")
            digest(value)
            results[source]=value
            env[var]=str(path)
        except Exception as e:
            results[source]={"state":"BLOCKED","error_type":type(e).__name__}
    return inventory(results),env,results

def launch():
    if os.getenv("QT_DAILY_PUBLIC_BRIDGE_ONCE")=="1":
        if (os.getenv("QT_STAGE_A_ENV")!="verification"
            or any(os.getenv(k)!="0" for k in ("QT_MANUAL_PORTFOLIO_ENABLED",
                "QT_STAGE_A_PULL_ENABLED","QT_STAGE_A_RECEIVER_ENABLED"))
            or any(os.getenv(k) for k in ("QT_TREASURY_ARCHIVE_DIR","QT_BLS_REFERENCE_DB",
                "QT_FX_REFERENCE_DB","QT_MANUAL_PORTFOLIO_DB","OFFICE_BROKER_LINK_KEY",
                "QT_PRIVATE_STORAGE_ACCEPTED","QT_PUBLIC_OFFICE_PROJECTION_FILE"))):
            raise ValueError("PUBLIC_BRIDGE_SCOPE")
        os.umask(0o077)
        root=Path(tempfile.mkdtemp(prefix="qt-public-reference-"))
        report,env,results=collect(root)
        # Ephemeral reference inventory is not a durable operating ledger.
        (root/"daily-input.json").write_text(json.dumps(report,ensure_ascii=False,allow_nan=False))
        from daily_engine_chain import preflight_inventory
        readiness=preflight_inventory(report,checked_at=datetime.now(timezone.utc).isoformat())
        (root/"daily-readiness.json").write_text(json.dumps(readiness,ensure_ascii=False,allow_nan=False))
        print(json.dumps({"event":"QT_DAILY_ENGINE_PREFLIGHT",
            "status":readiness["status"],"slot_types":readiness["slot_types"],
            "market_slots":30,"issuer_slot_templates":26,"portfolio_slots":17,
            "reference_slots":readiness["reference_slots"],"verified_daily_slots":0,
            "issuer_scope_verified":False,
            "departments":{k:{"status":v["status"],"blockers":[x["dependency_id"] for x in v["blockers"]]}
                           for k,v in readiness["departments"].items()},
            "report_sha256":readiness["report_sha256"],
            "order_authorized":False},allow_nan=False),flush=True)
        os.environ.update(env)
        print(json.dumps({"event":"QT_DAILY_PUBLIC_REFERENCE_BRIDGE",
            "status":report["status"],"environment":report["environment"],
            "market_slots":report["market_slots"],"reference_slots":report["reference_slots"],
            "verified_daily_slots":0,"report_sha256":report["report_sha256"],
            "sources":{k:{"state":v["state"],"sha256":v.get("sha256"),
                "capture_at":v.get("capture_at"),"error_type":v.get("error_type")} for k,v in results.items()},
            "persistent":False,"order_authorized":False},allow_nan=False),flush=True)
    os.execv(sys.executable,[sys.executable,"-B","/app/ui_authenticated.py"])

def selftest():
    # No network, no simulated values entering production; check wiring only.
    calls=[]
    def good(path):
        calls.append(path)
        return {"state":"ARCHIVE_VERIFIED","sha256":"a"*64}
    def bad(path):
        calls.append(path)
        raise ValueError("FIXTURE_FAILURE")
    with tempfile.TemporaryDirectory() as tmp:
        report,env,results=collect(tmp,(good,bad,good))
        assert len(calls)==3 and report["reference_slots"]==2
        assert report["market_slots"]==30 and report["verified_daily_slots"]==0
        assert report["status"]=="INCOMPLETE" and not report["order_authorized"]
        assert set(env)=={"QT_TREASURY_ARCHIVE_DIR","QT_FX_REFERENCE_DB"}
        assert results["BLS_V1"]["state"]=="BLOCKED"
        assert report==inventory(results)
    print("QT_PUBLIC_REFERENCE_BRIDGE_OFFLINE_PASS",flush=True)

if __name__=="__main__":
    if sys.argv[1:]==["selftest"]:selftest()
    elif not sys.argv[1:]:launch()
    else:raise SystemExit("unknown action")
