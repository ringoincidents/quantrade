import unittest,sqlite3
import research_ledger as l
import research_admission as a
class TerminalResearch(unittest.TestCase):
    def test_reserved_evaluator_terminal_and_projection(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close);l.init(db)
        m={k:"fixture" for k in ("provider","model_version","prompt_sha","training_cutoff","data_as_of","tool_version")}
        p={k:"fixture" for k in ("question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","holdout_ref")}
        at="2026-11-29T00:00:00Z";p.update(level="R1",registered_at=at,max_trials=2,max_seconds=10,max_derivatives=1,min_samples=20,max_complexity=2,evaluator_sha=a.sha(m))
        sha=l.register(db,"fixture",p,"core",environment="SCENARIO")
        l.reserve(db,"fixture","trial",5,at);l.finish(db,"fixture","trial","COMPLETED",2,"a"*64)
        l.reserve_holdout(db,"fixture",plan_sha=sha,evaluator_sha=a.sha(m),holdout_ref="fixture",now=at,environment="SCENARIO")
        kw=dict(now=at,sample_count=10,complexity=1,evidence_sha="b"*64,environment="SCENARIO")
        with self.assertRaises(ValueError):l.finalize_reference(db,"fixture",{**m,"model_version":"changed"},**kw)
        result=l.finalize_reference(db,"fixture",m,**kw);self.assertEqual(result["state"],"DEFERRED_UNDERPOWERED")
        self.assertFalse(result["adopted"]);self.assertEqual(l.projection(db,at)[0]["state"],"DEFERRED_UNDERPOWERED")
        with self.assertRaises(ValueError):l.finalize_reference(db,"fixture",m,**kw)
