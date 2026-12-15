"""Existing Holdings CEO proposal/outcome contract adapter, not Work authority.

Reviewed Holdings runtime/quantrade_hq_bridge.py blob
b14870f7d6c00c6407c4459159e98b770fbad045 and its authenticated GET
/clients/quantrade/ceo/proposal-outcomes. An operational report is NOT a
proposal. Only a separately selected defect may become a draft improvement
proposal; no upload, ingest, approval, mission execution or closure here.
"""
import re
from .ceo_observer import QuanTradeCEOObserver,build_ceo_proposals_read_model
from .ic_reference import sha,clock,req
def digest(x):req(isinstance(x,str) and re.fullmatch(r"[a-f0-9]{64}",x),"EVIDENCE");return x
def draft_defect(*,report_digest,incident_scope,evidence_sha,now):
    digest(report_digest);digest(evidence_sha);clock(now)
    req(incident_scope in ("PUBLIC_HQ_OUTBOX","AUDIT_HQ_OUTBOX"),"SCOPE")
    p=QuanTradeCEOObserver._proposal(issue_type="HQ_DELIVERY_UNCERTAIN",
        title="QuanTrade HQ 전달 정합성 검토 요청",
        summary="고유 해시 기반 전달 증거와 실제 인수 여부를 대조한다. 자동 복구, 재발송, 활성화 및 종결을 승인하지 않는다.",
        evidence={"report_digest":report_digest,"incident_scope":incident_scope,"evidence_sha":evidence_sha},
        required_labs=["runtime","quantrade"])
    return build_ceo_proposals_read_model([p],generated_at=now)
def outcome(feed,projection,*,proposal_id):
    """Strict readback of source contract, input remains unauthenticated here."""
    out={"state":"BLOCKED","reason":"HOLDINGS_EVIDENCE_UNVERIFIED","canonical_receipt_verified":False,
         "holdings_acceptance_verified":False,"defect_closed":False,"execution_authorized":False}
    try:
        req(feed["schema"]=="quantrade_ceo_proposals_v1" and feed["source"]=="QUANTRADE_LLM_CEO","FEED")
        rows=[p for p in feed["proposals"] if p["proposal_id"]==proposal_id]
        req(len(rows)==1 and rows[0]["auto_apply"] is False and rows[0]["requires_hq_review"] is True,"PROPOSAL")
        req(projection["schema"]=="quantrade_hq_outcomes_v1" and projection["source"]=="LLM_HOLDINGS_HQ" and projection["privacy"]=="authenticated_private_projection","OUTCOMES")
        rows=[p for p in projection["proposals"] if p["external_proposal_id"]==proposal_id]
        req(len(rows)==1,"OUTCOME_MISSING_OR_DUPLICATE");row=rows[0]
        for k in ("receipt_id","lab_proposal_id"):
            req(isinstance(row[k],str) and 0<len(row[k])<=128,"RECEIPT_ID")
        state=row["outcome"]
        req(state in ("HQ_REVIEW_PENDING","REJECTED","CANCELLED","INITIATIVE_ACTIVE","INITIATIVE_COMPLETED","INITIATIVE_BLOCKED","INITIATIVE_FAILED","INITIATIVE_CANCELLED"),"STATE")
        req(isinstance(row["work"],list) and len(row["work"])<=500,"WORK")
        if state=="HQ_REVIEW_PENDING":req(row["initiative_id"] is None and row["proposal_status"]=="submitted","PENDING_CONFLICT")
        if state.startswith("INITIATIVE_"):req(bool(row["initiative_id"]) and row["reviewed_by"] is not None,"INITIATIVE_BINDING")
        req(row["effectiveness"]["status"]=="NOT_EVALUATED","EFFECTIVENESS_CONTRACT")
        # Do not equate canonical outcome strings with receipt authenticity,
        # accepted work, or actual remediation effectiveness.
        return {**out,"state":"OUTCOME_CONTRACT_CHECKED","reason":"AUTHENTICATED_RUNTIME_READBACK_REQUIRED",
                 "reported_outcome":state,"receipt_id":row["receipt_id"],"lab_proposal_id":row["lab_proposal_id"],
                 "outcome_sha":sha(row),"work_count":len(row["work"])}
    except (ValueError,TypeError,KeyError,AttributeError):return out
