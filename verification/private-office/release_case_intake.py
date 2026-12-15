"""Release verification intake: use existing Kernel and research preflight.

The dated Samsung filing is a previously verified public report, not a new
provider call or canonical evidence. The E2E cases must stop before valuation
and approval when required current inputs are absent.
"""
from dataclasses import asdict
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import json

from quantrade.capabilities.research_preflight import (
    DependencyCheck, ResearchPreflightInput, evaluate_research_preflight)
from quantrade.institutional.service import InstitutionalKernel

SAMSUNG_RESEARCH="https://github.com/ringoincidents/quantrade/blob/a406418974e45819e51e2465254f4439423fc04c/research/samsung-171/LEDGER.md"
F08="https://github.com/ringoincidents/quantrade/issues/142"

def checks(case, filing=None, *, checked_at=None):
    at=checked_at or datetime.now(timezone.utc).isoformat()
    def d(key,status,detail,ref,required=True):
        return DependencyCheck(key,"RELEASE_INPUT",required,status,detail,ref,at)
    if case=="QT-E2E-001":
        if not isinstance(filing,dict) or filing.get("state")!="DATED_ACTUAL_PUBLIC_FILING_PILOT" or filing.get("asset_id")!="KRX:005930" or filing.get("filing_ref")!="20260310002820" or filing.get("raw_retained") is not False or filing.get("valuation_authority") is not False:
            raise ValueError("DATED_FILING_INVALID")
        m={k:Decimal(v) for k,v in filing["metrics"].items()}
        if abs(m["assets"]-m["liabilities"]-m["equity"])>Decimal("0.002"):
            raise ValueError("DATED_FILING_BALANCE")
        rows=[d("prior_filing","AVAILABLE","Dated FY2025 pilot; not refreshed and raw not retained",filing["source"],False),
              d("cycle_reference","AVAILABLE","Dated public research dossier; forecast and valuation held",SAMSUNG_RESEARCH,False),
              d("latest_close","MISSING","Same-session accepted KRX class closes absent",F08),
              d("current_filing_api","MISSING","Current normalized filing and revision provenance not accepted",SAMSUNG_RESEARCH),
              d("valuation_inputs","MISSING","WACC, normalized cashflows and capital bridge not accepted",SAMSUNG_RESEARCH)]
        asset="KRX:005930"
    elif case=="QT-E2E-002":
        rows=[d("latest_close","MISSING","Accepted latest close absent",F08),
              d("biotech_evidence","MISSING","Current filing and product/licensing evidence not acquired",F08),
              d("probabilities","MISSING","No admissible clinical or commercialization probability",F08)]
        asset="KRX:196170"
    elif case=="QT-E2E-003":
        rows=[d("latest_close","MISSING","Previous AAPL schema probe is not accepted current close",F08),
              d("sec_filing","MISSING","Current normalized SEC filing not acquired by this intake",F08),
              d("fx","MISSING","Accepted USD/KRW as-of value absent",F08)]
        asset="XNAS:AAPL"
    else:
        raise ValueError("UNKNOWN_E2E")
    rows.extend([d("technical_history","MISSING","Rights-cleared adjusted/raw history and actions absent",F08),
                 d("portfolio","MISSING","No reconciled actual portfolio",F08),
                 d("ips_activation","ACCESS_DENIED","Approved reference only, runtime activation not authorized","https://github.com/ringoincidents/quantrade/pull/174")])
    return asset,tuple(rows)

def record_blocked(kernel, case, filing=None, *, checked_at=None):
    asset,rows=checks(case,filing,checked_at=checked_at)
    result=asdict(evaluate_research_preflight(ResearchPreflightInput(case,rows)))
    if result["execute_allowed"] or result["status"]!="BLOCKED":
        raise ValueError("ONLY_BLOCKED_VERIFICATION_INTAKE")
    payload={"e2e_id":case,"mode":"VERIFICATION_ONLY","preflight":result,
             "valuation":None,"committee_entered":False,"founder_pending":False,
             "decision_authorized":False,"order_authorized":False}
    fingerprint=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
    event_id="E2E-"+fingerprint
    found=kernel.conn.execute("SELECT case_id FROM cases WHERE trigger_event_id=?",(event_id,)).fetchone()
    if found:
        cid=found["case_id"]
    else:
        cid=kernel.ingest_event("MATERIAL_REVIEW_REQUIRED","RELEASE_VERIFICATION",asset,payload,
            event_id=event_id,title=case+" / blocked preflight")["case_id"]
    if not any(row["event_type"]=="RELEASE_PREFLIGHT_BLOCKED" for row in kernel.ledger(cid)):
        kernel.record_activity("Case",cid,"RELEASE_PREFLIGHT_BLOCKED",payload)
    readiness=kernel.committee_readiness(cid)
    return {"case_id":cid,"e2e_id":case,"status":kernel.get_case(cid)["status"],
            "blocked":result["blockers"],"committee_ready":readiness["ready"],
            "founder_pending":cid in kernel.founder_desk(),"decision_authorized":False,
            "order_authorized":False,"ledger_valid":kernel.verify_ledger_chain()}
