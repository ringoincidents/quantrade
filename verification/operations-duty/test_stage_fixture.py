import unittest
from pathlib import Path
from stage_fixture import build_command,UNIT
class StageFixture(unittest.TestCase):
    def test_fixed_one_shot_bounds_and_no_existing_mutation(self):
        v=build_command(Path("/opt/quantrade-verify-fixture"),"/usr/bin/python3.12")
        for expected in ("--unit="+UNIT,"--property=MemoryMax=96M","--property=CPUQuota=20%","--property=PrivateNetwork=yes","--property=User=qt-verify","-i"):self.assertIn(expected,v)
        self.assertNotIn("enable",v);self.assertNotIn("restart",v)
