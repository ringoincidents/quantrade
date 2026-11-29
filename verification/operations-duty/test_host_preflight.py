import unittest
from host_preflight import evaluate
class Preflight(unittest.TestCase):
    def test_full_concurrency_budget(self):
        kw=dict(available_mib=790,free_mib=13*1024,cpu_count=1,python_version=(3,12),existing_active=True,verify_active=False)
        v=evaluate(**kw);self.assertEqual(v["required_available_mib"],780)
        self.assertEqual(v["state"],"RESOURCE_PREFLIGHT_ONLY");self.assertFalse(v["deployment_authorized"])
        for change in ({"available_mib":779},{"free_mib":6143},{"verify_active":True},{"existing_active":None},{"python_version":(3,14)}):
            self.assertEqual(evaluate(**{**kw,**change})["state"],"BLOCKED")
