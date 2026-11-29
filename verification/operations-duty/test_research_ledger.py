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
