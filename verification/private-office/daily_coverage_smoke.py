"""Bounded deterministic startup probe: synthetic coverage, no network or account access."""
import json
import sqlite3
from quantrade.institutional.daily_analysis_coverage import SLOTS, audit_daily_case

def run():
    now="2026-12-05T03:00:00+00:00"
    session="2026-12-04"
    db=sqlite3.connect(":memory:")
    try:
        db.execute("CREATE TABLE evidence(evidence_id TEXT,case_id TEXT,source TEXT,observed_at TEXT,fact TEXT,provenance TEXT,created_at TEXT)")
        def audit():
            return audit_daily_case(db,"SMOKE",market_sessions={"KRX":session,"US":session},
                issuers={"FIXTURE-KR":"KRX","FIXTURE-US":"US"},portfolio_session=session,as_of=now)
        empty=audit()
        if empty["status"]!="INCOMPLETE" or empty["required"]!=99 or empty["declared_current"]!=0:
            raise RuntimeError("EMPTY_COVERAGE_FAILED")
        scopes=[("MARKET","KRX"),("MARKET","US"),("ISSUER","FIXTURE-KR"),("ISSUER","FIXTURE-US"),("PORTFOLIO","PORTFOLIO")]
        for scope,subject in scopes:
            for slot in SLOTS[scope]:
                tag={"scope":scope,"subject":subject,"slot":slot,"review_session":session,
                    "available_at":"2026-12-05T01:00:00+00:00","expires_at":"2026-12-06T00:00:00+00:00",
                    "method_version":"fixture","environment":"SCENARIO"}
                db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)",
                    (":".join((scope,subject,slot)),"SMOKE","synthetic fixture",
                    "2026-12-05T00:00:00+00:00",'{"value":0}',json.dumps({"daily_coverage":tag}),"2026-12-05T02:00:00+00:00"))
        complete=audit()
        if complete["status"]!="DECLARED_COVERAGE_COMPLETE" or complete["declared_current"]!=99 or complete!=audit():
            raise RuntimeError("COMPLETE_COVERAGE_FAILED")
        for key in ("source_authenticity_verified","scope_completeness_verified","analysis_quality_verified","independent_review_verified","order_authorized","policy_activated"):
            if complete[key] is not False:raise RuntimeError("AUTHORITY_BOUNDARY_FAILED")
        db.execute("DELETE FROM evidence WHERE evidence_id='ISSUER:FIXTURE-US:cash_flow'")
        missing=audit()
        if missing["status"]!="INCOMPLETE" or missing["declared_current"]!=98 or missing["report_sha256"]==complete["report_sha256"]:
            raise RuntimeError("OMISSION_FAILED")
        print(json.dumps({"event":"QT_DAILY_COVERAGE_STARTUP_SMOKE","status":"PASS","environment":"SCENARIO","checks":3,
            "required":99,"complete_fixture":99,"omission_fixture":98,"actual_data":False,"order_authorized":False}),flush=True)
    finally:
        db.close()

if __name__=="__main__":
    run()
