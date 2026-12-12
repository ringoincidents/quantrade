"""Daily dependency routing and bounded existing-engine replay.

No provider permissions, scope attestation or investment authority granted.
Reference inputs never count as verified daily data. Synthetic replay never
enters public reference storage. No automatic execution of investment actions.
"""
from dataclasses import asdict
from datetime import datetime, timezone
from quantrade.institutional.daily_analysis_coverage import SLOTS, digest
from quantrade.capabilities.research_preflight import (
    DependencyCheck, ResearchPreflightInput, evaluate_research_preflight,
)
from quantrade.capabilities.investment_case import evaluate_investment_case
from quantrade.capabilities.valuation_crosscheck import evaluate_valuation_crosscheck
from quantrade.capabilities.portfolio_opportunity import (
    PortfolioOpportunityInput, assess_portfolio_opportunity,
)
from quantrade.capabilities.risk_opinion import RiskOpinionInput, create_risk_opinion
from feature_bridge import build_bundle
from multiframe import build_multiframe, Blocked

from daily_routing import GROUPS, owner_map, REQUIREMENTS, DENIED, F08

def preflight_inventory(reference_report, *, checked_at):
    routes=owner_map()
    if reference_report["environment"]!="PUBLIC_REFERENCE" or reference_report["verified_daily_slots"]!=0:
        raise ValueError("REFERENCE_BOUNDARY")
    cells=reference_report["cells"]
    by={(x["venue"],x["slot"]):x for x in cells}
    expected={(venue,slot) for venue in ("KRX","US") for slot in SLOTS["MARKET"]}
    if len(cells)!=len(expected) or set(by)!=expected:
        raise ValueError("MARKET_SCOPE_INVENTORY")
    results={}
    for owner,deps in REQUIREMENTS.items():
        checks=tuple(DependencyCheck(dep,"DAILY_INPUT",True,
                  "ACCESS_DENIED" if dep in DENIED else "MISSING",
                  "Not independently accepted in verification runtime",F08,checked_at)
                     for dep in deps)
        results[owner]=asdict(evaluate_research_preflight(
            ResearchPreflightInput("DAILY-"+owner,checks)))
    rows=[]
    for (scope,slot),owner in sorted(routes.items()):
        subjects=("KRX","US") if scope=="MARKET" else (
            ("UNKNOWN_ISSUER_SCOPE",) if scope=="ISSUER" else ("PORTFOLIO",))
        for subject in subjects:
            reference=by.get((subject,slot),{})
            rows.append({"scope":scope,"subject":subject,"slot":slot,"owner":owner,
                         "state":"REFERENCE_ONLY" if reference.get("state")=="REFERENCE_ONLY" else "BLOCKED",
                         "source":reference.get("source"),
                         "blockers":[x["dependency_id"] for x in results[owner]["blockers"]]})
    report={"schema":"QT-DAILY-EXECUTION-PREFLIGHT-v0.1","checked_at":checked_at,
            "environment":"PUBLIC_REFERENCE","status":"BLOCKED",
            "scope_verified":False,"issuer_count":None,"slot_types":len(routes),
            "market_slots":30,"issuer_slot_templates":26,"portfolio_slots":17,
            "reference_slots":sum(x["state"]=="REFERENCE_ONLY" for x in rows),
            "verified_daily_slots":0,"rows":rows,
            "departments":results,"decision_authorized":False,"order_authorized":False,
            "input_sha256":reference_report["report_sha256"]}
    return {**report,"report_sha256":digest(report)}

def scenario_replay(db,dataset_id,as_of,plan,case_input,valuation_input,
                    alternatives,constraints,candidate,policy,state):
    """Existing engines in one synthetic-only chain. Missing history blocks.
    No writes, no actual recommendation, no promotion to committee.
    """
    if not case_input.asset_id.startswith("FIXTURE:"):
        raise ValueError("FIXTURE_SCOPE")
    if (case_input.case_id!=valuation_input.case_id
            or case_input.asset_id!=candidate.asset_id):
        raise ValueError("CASE_BINDING")
    chart={"D":build_bundle(db,dataset_id,as_of,plan,mode="SYNTHETIC")}
    for frame in ("W","M","Y"):
        try: chart[frame]=build_multiframe(db,dataset_id,as_of,plan,frame,mode="SYNTHETIC")
        except Blocked as exc: chart[frame]={"state":"BLOCKED","reason":str(exc)}
    valuation=evaluate_valuation_crosscheck(valuation_input)
    economics=evaluate_investment_case(case_input)
    portfolio=assess_portfolio_opportunity(PortfolioOpportunityInput(
        economics,alternatives,constraints,valuation))
    risk=create_risk_opinion(RiskOpinionInput(portfolio,candidate,policy,state))
    return {"environment":"SCENARIO","chart":chart,"valuation":asdict(valuation),
            "economics":asdict(economics),"portfolio":asdict(portfolio),"risk":asdict(risk),
            "minute_state":"BLOCKED","decision_authorized":False,"order_authorized":False}

def selftest():
    from datetime import date,timedelta
    from pathlib import Path
    import csv,tempfile
    from vault import connect,register_dataset,ingest_csv
    from quantrade.capabilities.investment_case import InvestmentCaseInput,ScenarioAssumption
    from quantrade.capabilities.valuation_crosscheck import ValuationCrossCheckInput,ValuationMethodSnapshot,ValuationScenarioSnapshot
    from quantrade.capabilities.portfolio_opportunity import CapitalAlternative,PortfolioConstraintSnapshot
    from quantrade.capabilities.risk_opinion import CandidateRiskProfile,RiskPolicySnapshot,RiskStateSnapshot
    from daily_reference_bridge import inventory
    at="2026-12-05T03:00:00+00:00"
    report=preflight_inventory(inventory({}),checked_at=at)
    assert report["slot_types"]==58 and len(report["rows"])==73
    assert report["status"]=="BLOCKED" and len(report["departments"])==10
    assert all(not x["execute_allowed"] for x in report["departments"].values())
    assert not report["order_authorized"]
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);db=connect(root/"vault.sqlite")
        try:
            register_dataset(db,"DEMO","FIXTURE:DEMO","SyntheticTestProvider","USD","fixture")
            sessions=[]
            with (root/"bars.csv").open("w",newline="") as f:
                w=csv.writer(f);w.writerow(["session","open","high","low","close","volume","first_available_at_utc"])
                d=date(2024,1,1);end=date(2025,12,31)
                while d<=end:
                    if d.weekday()<5:
                        s=d.isoformat();p=100+len(sessions)/10
                        sessions.append({"session":s,"close_at":s+"T21:00:00Z"})
                        w.writerow([s,p,p+2,p-1,p+1,100,s+"T21:01:00Z"])
                    d+=timedelta(days=1)
            ingest_csv(db,root/"bars.csv",dataset_id="DEMO",source_uri="fixture:test",
                       usage_rights_confirmed=True,availability_verified=True)
            plan={"dataset_id":"DEMO","timezone":"America/New_York","coverage_start":"2024-01-01",
                  "coverage_end":"2025-12-31","calendar_ref":"fixture:calendar",
                  "corporate_action_ref":"fixture:actions","corporate_action_state":"NO_ACTIONS_IN_WINDOW",
                  "sessions":sessions}
            case=InvestmentCaseInput("FIXTURE","FIXTURE:DEMO",at,100.0,"USD",365,10.0,
                 (ScenarioAssumption("bear","Bear",.25,80),ScenarioAssumption("base","Base",.5,130),
                  ScenarioAssumption("bull","Bull",.25,180)))
            vs=(ValuationScenarioSnapshot("bear",.25,80),ValuationScenarioSnapshot("base",.5,130),
                ValuationScenarioSnapshot("bull",.25,180))
            val=ValuationCrossCheckInput("FIXTURE",(
                 ValuationMethodSnapshot("PE","PE","fixture:pe",100,10,vs),
                 ValuationMethodSnapshot("DCF","DCF","fixture:dcf",100,10,vs)))
            alt=(CapitalAlternative("CASH","CASH",3,0,("fixture:cash",)),)
            con=PortfolioConstraintSnapshot("PORT",at,True,"fixture:mandate",2,15,25,10,4,("fixture:port",))
            cand=CandidateRiskProfile("FIXTURE:DEMO",-40,.4,2,False,("fixture:risk",))
            policy=RiskPolicySnapshot("FIXTURE",at,10,2,-20,.8,5,False,True,True,("fixture:policy",))
            state=RiskStateSnapshot("PORT",at,2,-5,("fixture:state",))
            result=scenario_replay(db,"DEMO",at,plan,case,val,alt,con,cand,policy,state)
            assert all("features" in result["chart"][k] for k in ("D","W","M","Y"))
            assert result["minute_state"]=="BLOCKED" and result["order_authorized"] is False
            assert result["economics"]["metrics"]["weighted_fair_value"]==130
            assert result["risk"]["case_id"]=="FIXTURE"
        finally:db.close()
    print("QT_DAILY_ENGINE_CHAIN_SCENARIO_PASS",flush=True)

if __name__=="__main__":
    selftest()
