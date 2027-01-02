import unittest,tempfile,json,os
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
import stage_a_cycle as s
import public_duty as pub
from test_public_duty import at
from archive_dispatch import modules
class StageA(unittest.TestCase):
    def test_archive_scheduler_projection_audit_restart(self):
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as tmp:
            root=Path(tmp);b,t=modules()
            from test_bls_direct import fixture
            raw=json.dumps(fixture()).encode()
            xml=b"<feed><entry><properties><NEW_DATE>2026-11-27</NEW_DATE><BC_2YEAR>4.69</BC_2YEAR><BC_10YEAR>4.94</BC_10YEAR></properties></entry></feed>"
            calls=[]
            def collect(sop,now):
                calls.append(sop)
                with patch.object(pub.bls,"fetch",return_value=raw),patch.object(pub.treasury,"fetch",return_value=(xml,t.vault.official_url(2026))):
                    return pub.collect(sop,now)
            # Fixture collection clock is fixed inside archive persistence too.
            import archive_dispatch
            original=archive_dispatch.persist
            now=at(19,10)
            with patch.object(archive_dispatch,"persist",side_effect=lambda config,sop,raw,url:original(config,sop,raw,url,datetime.fromtimestamp(now,timezone.utc))):
                r=s.cycle(root,now,"SCENARIO",loader=collect)
                self.assertEqual(r["state"],"STAGE_A_CYCLE_RECORDED")
                v=s.projection.contract.read(root/"duty.json",os.getuid(),now)
                self.assertEqual(v["jobs"]["UST_PAR"]["archive"],"VERIFIED_LOCAL_READBACK")
                self.assertEqual(v["jobs"]["BLS_V1"]["archive"],"VERIFIED_LOCAL_READBACK")
                import duty as core,research_ledger as l
                db=core.open_db(root/"public.sqlite",journal_mode="DELETE")
                try:
                    l.init(db);at0=datetime.fromtimestamp(now,timezone.utc).isoformat()
                    p={k:"fixture" for k in ("question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","evaluator_sha","holdout_ref")}
                    p.update(level="R1",registered_at=at0,max_trials=2,max_seconds=10,max_derivatives=1,min_samples=20,max_complexity=2)
                    l.register(db,"fixture-lab",p,"core",environment="SCENARIO")
                finally:db.close()
                s.cycle(root,now+1,"SCENARIO",loader=collect)
                v=s.projection.contract.read(root/"duty.json",os.getuid(),now+1)
                self.assertEqual(v["research"][0]["id"],"fixture-lab")
                self.assertEqual(len(calls),2)
            self.assertTrue((root/"audit.sqlite").exists())
            with self.assertRaises(ValueError):s.cycle(root,now+2,"PUBLIC_REFERENCE")
