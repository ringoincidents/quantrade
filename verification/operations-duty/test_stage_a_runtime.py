import tempfile,unittest,os,time
from pathlib import Path
import stage_a_runtime as r
class Runtime(unittest.TestCase):
    def test_calendar_failure_is_persistent_no_retry(self):
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as d:
            source=r.pull.Source(Path(d),b"a"*48,b"b"*48,"SCENARIO",lambda n:{})
            calls=[]
            def fail():calls.append(1);raise OSError()
            now=int(time.time())
            r.calendar_tick(source,now,fail)
            r.calendar_tick(source,now,fail)
            self.assertEqual(calls,[1])
            self.assertEqual(r.calendar_view(source,now)["state"],"BLOCKED")

    def test_research_bounded_partial_and_no_retry(self):
        with tempfile.TemporaryDirectory(prefix="qt-stage-a-") as d:
            source=r.pull.Source(Path(d),b"a"*48,b"b"*48,"SCENARIO",lambda n:{})
            calls=[]
            def fetch(n):
                calls.append(n)
                if n==133:return {"number":133,"state":"DRAFT","updated_at":"2026-01-01T00:00:00Z"}
                raise OSError()
            now=int(time.time())
            r.research_tick(source,now,fetch);r.research_tick(source,now,fetch)
            self.assertEqual(calls,list(r.pull.RESEARCH_PRS))
            self.assertEqual(r.research_view(source,now)["state"],"PARTIAL")
