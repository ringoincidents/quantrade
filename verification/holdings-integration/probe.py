"""Actual canonical receipt/approval projection fixture, not operational acceptance."""
from scripts.qt_release_offline import restrict_network
restrict_network()
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from runtime.db import Base
from runtime.organization import ensure_organization,approve_proposal
from runtime.quantrade_hq_bridge import ingest_quantrade_ceo_proposal,quantrade_ceo_proposal_outcomes
from runtime.models import ExternalProposalReceipt,HoldingsInitiative
from quantrade.institutional.holdings_hq_projection import draft_defect,outcome
def main():
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    with Session(engine,expire_on_commit=False) as db:
        ensure_organization(db)
        feed=draft_defect(report_digest="a"*64,incident_scope="PUBLIC_HQ_OUTBOX",evidence_sha="b"*64,now="2026-11-29T04:00:00Z")
        p=feed["proposals"][0];ident=p["proposal_id"]
        first=ingest_quantrade_ceo_proposal(db,payload=p,source_url="https://example.invalid/fixture")
        second=ingest_quantrade_ceo_proposal(db,payload=p,source_url="https://example.invalid/fixture")
        assert second["duplicate"] and first["receipt_id"]==second["receipt_id"]
        assert db.query(ExternalProposalReceipt).count()==1 and db.query(HoldingsInitiative).count()==0
        v=outcome(feed,quantrade_ceo_proposal_outcomes(db),proposal_id=ident)
        assert v["reported_outcome"]=="HQ_REVIEW_PENDING" and not v["holdings_acceptance_verified"]
        approve_proposal(db,proposal_id=first["lab_proposal_id"],reviewed_by="hq",priority="high")
        v=outcome(feed,quantrade_ceo_proposal_outcomes(db),proposal_id=ident)
        assert v["reported_outcome"]=="INITIATIVE_ACTIVE" and v["work_count"]==2 and not v["defect_closed"]
    engine.dispose()
    print("HOLDINGS_CANONICAL_FIXTURE_RECEIPT_AND_INITIATIVE_PASS; WORK_ACCEPTANCE_NOT_PROVEN")
if __name__=="__main__":main()
