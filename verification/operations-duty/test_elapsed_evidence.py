import sqlite3
import unittest
import elapsed_evidence as e
import public_duty as pub
import handoff
import duty
from test_public_duty import at

class Elapsed(unittest.TestCase):
    def test_no_time_or_source_completion_claim(self):
        source=duty.open_db(":memory:");pub.init(source);handoff.init(source)
        assurance=sqlite3.connect(":memory:")
        assurance.execute("CREATE TABLE audits(at INTEGER,body TEXT,digest TEXT)")
        start=at(7,0)
        with source:
            source.execute("INSERT INTO public_meta VALUES('coverage_start',?)",(start,))
            source.execute("INSERT INTO public_meta VALUES('audit_activation',?)",(start,))
        try:
            x=e.evaluate(source,assurance,start,start+3600)
            self.assertEqual([v["state"] for v in x["windows"]],["PENDING_ELAPSED"]*3)
            y=e.evaluate(source,assurance,start,start+86400)
            self.assertEqual(y["windows"][0]["state"],"BLOCKED")
            self.assertFalse(y["release_accepted"])
        finally:source.close();assurance.close()
