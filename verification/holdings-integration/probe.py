"""Actual canonical isolated Holdings workflow; no canonical feed or production.
The model is a deterministic fixture. Developer evidence derives from a real
temporary RepositoryWorkspace edit/test, never a fake published PR.
"""
from scripts.qt_release_offline import restrict_network
restrict_network()
import os,sys,tempfile,hashlib,json
from pathlib import Path
from unittest.mock import patch
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from runtime.db import Base
from runtime.organization import ensure_organization,approve_proposal,run_initiative,organization_labs
from runtime.quantrade_hq_bridge import ingest_quantrade_ceo_proposal,quantrade_ceo_proposal_outcomes,QuanTradeHQBridgeError
from runtime.models import ExternalProposalReceipt,HoldingsInitiative,HoldingsWorkLedgerEntry,LabMission,LabWork,Artifact,LabWorkAssignment,LabWorkResult
from runtime.authority import authority_state,resolve_authority
from runtime.delivery import ensure_delivery
from runtime.lab_missions import run_mission,mission_state
from tools.organizational_golden_workflows import _scripted_generation,_text,_brief,_result
from tools.developer_workspace import RepositoryWorkspace
from quantrade.institutional.holdings_hq_projection import draft_defect,outcome
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"operations-duty"))
import defect_reference as defect
import holdings_return
import sqlite3
AT="2026-11-29T04:00:00Z"
def workspace_fix(root):
    source=root/"source";(source/"runtime").mkdir(parents=True);(source/"tests").mkdir()
    (source/"pyproject.toml").write_text('[build-system]\nrequires=["setuptools>=68"]\nbuild-backend="setuptools.build_meta"\n')
    (source/"runtime/__init__.py").write_text("")
    (source/"runtime/example.py").write_text("VALUE = 1\n")
    (source/"tests/test_example.py").write_text("from runtime.example import VALUE\ndef test_example():\n    assert VALUE == 2\n")
    w=RepositoryWorkspace(repo="example/test-repo",base_ref="main",branch_name="holdings/qt-stage-a-fixture",root=root/"sandbox",source_path=source)
    try:
        w.prepare()
        assert w.run_check("backend")["exit_code"]!=0
        assert w.replace_text("runtime/example.py",old="VALUE = 1",new="VALUE = 2",expected_count=1)["status"]=="replaced"
        check=w.run_check("backend");assert check["exit_code"]==0
        diff=w.diff()["files"];assert "runtime/example.py" in diff
        evidence={"status":"verified_local_change","branch":"holdings/qt-stage-a-fixture","diff_files":diff,"passed_checks":["backend"],"pr_url":None,"pr_number":None}
        return evidence,hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
    finally:w.cleanup()
def witness(db,initiative,receipt):
    work=[]
    for entry in db.scalars(select(HoldingsWorkLedgerEntry).where(HoldingsWorkLedgerEntry.initiative_id==initiative.id)).all():
        m=db.get(LabMission,entry.mission_id);s=mission_state(db,lab_id=m.lab_id,mission_id=m.id)
        works=[db.get(LabWork,x.work_id) for x in s["work_links"]]
        for w in works:
            assert db.scalar(select(LabWorkAssignment).where(LabWorkAssignment.lab_id==m.lab_id,LabWorkAssignment.object_type=="work",LabWorkAssignment.object_id==w.id)) is not None
        artifacts=[]
        for w in works:
            for link in db.scalars(select(LabWorkResult).where(LabWorkResult.work_id==w.id,LabWorkResult.result_type=="artifact")).all():
                item=db.get(Artifact,link.result_id)
                assert item and hashlib.sha256(item.content.encode()).hexdigest()==item.content_hash
                artifacts.append(item.id)
        assert not m.final_artifact_id or m.final_artifact_id in artifacts
        work.append({"mission_id":m.id,"owner":authority_state(db,m)["owner"],"work_ids":[x.id for x in works],"artifact_ids":artifacts,"reviewed":any(x.work_type=="review" and x.status=="completed" for x in works),"completed":m.status=="completed"})
    return {"receipt_id":receipt["receipt_id"],"lab_proposal_id":receipt["lab_proposal_id"],"initiative_id":initiative.id,"work":work}
def main():
    engine=create_engine("sqlite://",poolclass=StaticPool,connect_args={"check_same_thread":False})
    Base.metadata.create_all(engine)
    local=sqlite3.connect(":memory:");defect.init(local)
    defect.discover(local,ident="qt-fixture",fingerprint="hq-fixture",severity="A2",scope="PUBLIC_HQ_OUTBOX",owner="fixture-owner",at=AT,evidence_sha="b"*64,environment="SCENARIO")
    try:
        with Session(engine,expire_on_commit=False) as db,tempfile.TemporaryDirectory() as tmp:
            ensure_organization(db)
            feed=draft_defect(report_digest="a"*64,incident_scope="PUBLIC_HQ_OUTBOX",evidence_sha="b"*64,now=AT)
            p=feed["proposals"][0];ident=p["proposal_id"]
            first=ingest_quantrade_ceo_proposal(db,payload=p,source_url="https://example.invalid/fixture")
            second=ingest_quantrade_ceo_proposal(db,payload=p,source_url="https://example.invalid/fixture")
            assert second["duplicate"] and first["receipt_id"]==second["receipt_id"]
            for bad in ({**p,"auto_apply":True},{**p,"summary":"conflict"}):
                try:ingest_quantrade_ceo_proposal(db,payload=bad,source_url="https://example.invalid/fixture")
                except QuanTradeHQBridgeError:db.rollback()
                else:raise AssertionError("PROPOSAL_BYPASS")
            assert db.query(ExternalProposalReceipt).count()==1 and db.query(HoldingsInitiative).count()==0
            assert holdings_return.record(local,"qt-fixture",feed,quantrade_ceo_proposal_outcomes(db),proposal_id=ident,at=AT,environment="SCENARIO")["state"]=="HQ_PROPOSAL_RECEIPT_REPORTED"
            initiative=approve_proposal(db,proposal_id=first["lab_proposal_id"],reviewed_by="hq",priority="high")
            assert holdings_return.record(local,"qt-fixture",feed,quantrade_ceo_proposal_outcomes(db),proposal_id=ident,at=AT,environment="SCENARIO")["state"]=="INITIATIVE_REPORTED"
            entries=list(db.scalars(select(HoldingsWorkLedgerEntry).where(HoldingsWorkLedgerEntry.initiative_id==initiative.id).order_by(HoldingsWorkLedgerEntry.sequence)).all())
            assert len(entries)==2
            # Explicitly choose local_verified for this isolated fixture only;
            # canonical default is deployed and must never be bypassed in production.
            evidence,fix_sha=workspace_fix(Path(tmp))
            for entry in entries:
                m=db.get(LabMission,entry.mission_id)
                assert resolve_authority(db,m,action="local_check",action_key="fixture-check") .status=="resolved"
                assert resolve_authority(db,m,action="change_policy",action_key="fixture-forbidden",data_allowed=False).status=="blocked"
                db.commit()
                if m.mode=="build":
                    ensure_delivery(db,m,target="local_verified");db.commit()
                    stop=_text(_brief("검토 반려: 수정 근거 필요"),{"action":"stop","reason_code":"AUTHORITY_AMBIGUITY","escalation_target":"mission_owner","message":"검토 근거 필요","evidence":"fixture"})
                    with _scripted_generation([stop]):
                        state=run_mission(db,lab_id=m.lab_id,mission_id=m.id,initial_spec={"to":"reviewer","request_type":"review","message":"Reject missing execution evidence","reason":"fixture"})
                    assert state["mission"].status=="review_required"
                    result=_result("DEV_EXECUTION: "+json.dumps(evidence)+"\n"+_text(_brief("실제 합성 파일 수정 및 시험 성공"),{"action":"delegate","to":"reviewer","request_type":"review","message":"Review local evidence","reason":"fixture"}))
                    review=_text(_brief("합성 수정 증거 수용"),{"action":"complete","summary":"fixture local review"})
                    with patch("runtime.lab_execution.executable_developer_enabled",return_value=True),patch("runtime.lab_execution.run_executable_developer",return_value=result),_scripted_generation([review]):
                        state=run_mission(db,lab_id=m.lab_id,mission_id=m.id,initial_spec={"to":"developer","request_type":"task","message":"Apply bounded fixture correction","reason":"fixture"})
                else:
                    review=_text(_brief("합성 원장 시정조치 확인"),{"action":"complete","summary":"fixture review"})
                    with _scripted_generation([review]):
                        state=run_mission(db,lab_id=m.lab_id,mission_id=m.id,initial_spec={"to":"reviewer","request_type":"review","message":"Review corrective evidence","reason":"fixture"})
                assert state["mission"].status=="completed" and state["final_artifact"] is not None
            run_initiative(db,initiative_id=initiative.id)
            projection=quantrade_ceo_proposal_outcomes(db);w=witness(db,initiative,first)
            v=holdings_return.record(local,"qt-fixture",feed,projection,proposal_id=ident,at=AT,environment="SCENARIO",canonical=w)
            assert v["state"]=="CANONICAL_WORK_COMPLETED_SCENARIO" and not v["effectiveness_verified"]
            defect.corrective(local,"qt-fixture",owner="fixture-owner",at=AT,root_cause_sha="b"*64,fix_sha=fix_sha,prevention_sha="c"*64)
            assert defect.close_fixture(local,"qt-fixture",reviewer="fixture-reviewer",at=AT,evidence_sha=fix_sha,scope="PUBLIC_HQ_OUTBOX",result="PASS",environment="SCENARIO")["state"]=="CLOSED_SCENARIO"
            print("HOLDINGS_CANONICAL_SCENARIO_CLOSURE_PASS; NO ACTUAL AUTHORITY OR EFFECTIVENESS")
    finally:local.close();engine.dispose()
if __name__=="__main__":main()
