import unittest,tempfile,sqlite3
from pathlib import Path
import research_ledger as l
class ResearchLedger(unittest.TestCase):
    def test_restart_reservations_and_slot_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"db"
            p={k:"fixture" for k in ("question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","evaluator_sha","holdout_ref")}
            p.update(level="R1",registered_at="2026-11-29T00:00:00Z",max_trials=2,max_seconds=10,max_derivatives=2,min_samples=20,max_complexity=2)
            db=sqlite3.connect(path);l.init(db)
            l.register(db,"p",p,"core",environment="SCENARIO")
            l.reserve(db,"p","a",5,p["registered_at"]);db.close()
            db=sqlite3.connect(path)
            try:
                self.assertEqual(l.status(db,"p")["trial_states"],{"RESERVED":1})
                with self.assertRaises(ValueError):l.reserve(db,"p","b",6,p["registered_at"])
                l.finish(db,"p","a","ABORTED",1,"a"*64)
                l.reserve(db,"p","b",5,p["registered_at"])
                l.finish(db,"p","b","FAILED",6,"b"*64)
                self.assertEqual(l.status(db,"p")["state"],"BLOCKED")
                self.assertEqual(l.status(db,"p")["trial_states"],{"ABORTED":1,"FAILED":1})
                with self.assertRaises(ValueError):l.reserve(db,"p","c",1,p["registered_at"])
                l.register(db,"p2",{**p,"hypothesis":"other"},"core",environment="SCENARIO")
                self.assertFalse(l.status(db,"p2")["unattended_authorized"])
            finally:db.close()

    def test_derivative_cap_expiry_and_one_use(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close);l.init(db)
        p={k:"fixture" for k in ("question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","evaluator_sha","holdout_ref")}
        p.update(level="R1",registered_at="2026-11-29T00:00:00Z",max_trials=2,max_seconds=10,max_derivatives=1,min_samples=20,max_complexity=2)
        now=p["registered_at"];s=l.register(db,"p",p,"core",environment="SCENARIO")
        c={"question":"another","rationale":"fixture","inputs":"fixture","priority":3}
        self.assertEqual(l.derive(db,"p",c,now),l.derive(db,"p",c,now))
        with self.assertRaises(ValueError):l.derive(db,"p",{**c,"question":"other"},now)
        l.reserve(db,"p","a",5,now);l.finish(db,"p","a","COMPLETED",1,"a"*64)
        kw=dict(plan_sha=s,evaluator_sha="fixture",holdout_ref="fixture",now=now,environment="SCENARIO")
        self.assertFalse(l.reserve_holdout(db,"p",**kw)["actual_access_authorized"])
        with self.assertRaises(ValueError):l.reserve_holdout(db,"p",**kw)
        s2=l.register(db,"p2",{**p,"question":"other"},"core",environment="SCENARIO")
        l.reserve(db,"p2","a",5,now);l.finish(db,"p2","a","COMPLETED",1,"a"*64)
        with self.assertRaises(sqlite3.IntegrityError):l.reserve_holdout(db,"p2",**{**kw,"plan_sha":s2})
        self.assertEqual(l.expire(db,"2026-12-02T00:00:00Z"),["p2"])
