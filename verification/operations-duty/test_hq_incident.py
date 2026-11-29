import unittest,sqlite3
import duty as core
import hq_bridge as h
import audit_bridge as b
import operations_audit as a
import hq_incident as i
import public_duty as p
from test_public_duty import at,fixture
from test_hq_bridge import API
class Incident(unittest.TestCase):
    def test_unknown_and_transport_not_final(self):
        s=core.open_db(":memory:");p.init(s);h.init(s);p.tick(s,at(7,10),fixture);p.tick(s,at(8),fixture)
        ad=sqlite3.connect(":memory:");ad.execute("CREATE TABLE audits(at INTEGER,body TEXT,digest TEXT)")
        o=sqlite3.connect(":memory:");b.init(o)
        api=API();api.fail=True
        try:
            with self.assertRaises(TimeoutError):h.publish(s,api,at(8),77)
            sha=h.prepare(s)["digest"]
            v=i.inspect(s,ad,o);self.assertEqual(v["public_unknown_count"],1);self.assertFalse(v["defect_closed"])
            h.reconcile(s,sha,api,at(8),77,apply=True,expected_comment_id=123)
            v=i.inspect(s,ad,o)
            self.assertEqual(v["public_unknown_count"],0);self.assertEqual(len(v["transport_reconciled"]),1)
            self.assertFalse(v["holdings_acceptance_verified"]);self.assertFalse(v["defect_closed"])
        finally:
            for db in (s,ad,o):db.close()
