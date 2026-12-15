import unittest
import research_admission as r
class ResearchAdmission(unittest.TestCase):
    def test_frozen_plan_counts_failed_and_unknown_cutoff(self):
        p={k:"fixture" for k in ("question","hypothesis","universe","rights_ref","pit_ref","baseline","mechanism","metric","criteria","evaluator_sha","holdout_ref")}
        p.update(level="R1",registered_at="2026-01-01T00:00:00Z",max_trials=2,max_seconds=10,max_derivatives=3,min_samples=20,max_complexity=2)
        sha=r.freeze(p)
        trials=[{"id":"a","state":"FAILED","seconds":1},{"id":"b","state":"COMPLETED","seconds":2}]
        m={k:"fixture" for k in ("provider","model_version","prompt_sha","data_as_of","tool_version")};m["training_cutoff"]="UNKNOWN"
        v=r.evaluate(p,sha,trials,m,sample_count=10,complexity=1)
        self.assertEqual(v["attempted_trials"],2);self.assertEqual(v["failed_trials"],1)
        self.assertFalse(v["unattended_authorized"])
        self.assertEqual(v["state"],"RETROSPECTIVE_CONTAMINATION_UNRESOLVED")
        m["training_cutoff"]="2025-01-01"
        self.assertEqual(r.evaluate(p,sha,trials,m,sample_count=10,complexity=1)["state"],"DEFERRED_UNDERPOWERED")
        with self.assertRaisesRegex(ValueError,"TRIAL_BUDGET"):r.evaluate(p,sha,trials+[{"id":"c","state":"ABORTED","seconds":1}],m,sample_count=20,complexity=1)
        with self.assertRaisesRegex(ValueError,"PLAN_CHANGED"):r.evaluate({**p,"criteria":"after seeing results"},sha,trials,m,sample_count=20,complexity=1)
