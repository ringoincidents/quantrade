import unittest
from host_preflight import evaluate
class Preflight(unittest.TestCase):
    def test_full_concurrency_budget(self):
        kw=dict(available_mib=790,free_mib=13*1024,cpu_count=1,python_version=(3,12),existing_active=True,verify_active=False)
        v=evaluate(**kw);self.assertEqual(v["required_available_mib"],780)
        self.assertEqual(v["state"],"RESOURCE_PREFLIGHT_ONLY");self.assertFalse(v["deployment_authorized"])
        for change in ({"available_mib":779},{"free_mib":6143},{"verify_active":True},{"existing_active":None},{"python_version":(3,14)},{"python_version":(3,14,3)},{"python_version":(3,15,0)}):
            self.assertEqual(evaluate(**{**kw,**change})["state"],"BLOCKED")

    def test_exact_founder_runtime_candidate_not_authority(self):
        v=evaluate(available_mib=790,free_mib=13*1024,cpu_count=1,python_version=(3,14,4),existing_active=True,verify_active=False)
        self.assertEqual(v["state"],"RESOURCE_PREFLIGHT_ONLY")
        self.assertFalse(v["deployment_authorized"])
        self.assertFalse(v["private_data_authorized"])
