import unittest
from quantrade.institutional.service import InstitutionalKernel
from quantrade.institutional.eval_harness import EmployeeEvalHarness
class FrozenEval(unittest.TestCase):
    def test_registration_version_and_no_self_review(self):
        k=InstitutionalKernel();self.addCleanup(k.close);e=EmployeeEvalHarness(k)
        task=e.create_task(suite="fixture",title="fixture",objective="fixture",fixture={},success_criteria={},hidden_checks={"secret":True})
        m={"provider":"fixture","model":"v1","harness":"fixture","treatment":"QUANTRADE_INSTITUTIONAL","prompt_sha":"a"*64,"tool_sha":"b"*64,"dataset_sha":"c"*64,"grader_sha":"d"*64,"registered_at":"2026-11-29T00:00:00Z"}
        sha=e.register_reference(task,manifest=m,author="a",evaluator="b",environment="SCENARIO")
        kw={x:m[x] for x in ("provider","model","harness","treatment")}
        with self.assertRaises(ValueError):e.start_trial(task,**kw)
        with self.assertRaises(ValueError):e.start_trial(task,**{**kw,"model":"v2"},reference_manifest_sha=sha)
        trial=e.start_trial(task,**kw,reference_manifest_sha=sha)
        e.finish_trial(trial)
        self.assertEqual(e.reference_result(trial,manifest_sha=sha,evaluator="b",environment="SCENARIO")["state"],"BLOCKED")
        with self.assertRaises(ValueError):e.reference_result(trial,manifest_sha=sha,evaluator="a",environment="SCENARIO")
        self.assertNotIn("secret",str(e.model_task_packet(task)))
