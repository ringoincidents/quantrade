import sqlite3,unittest
import defect_reference as d
class Defect(unittest.TestCase):
    def test_lifecycle_recurrence_and_high_severity_block(self):
        db=sqlite3.connect(":memory:");self.addCleanup(db.close);d.init(db)
        kw=dict(ident="a",fingerprint="HQ",severity="A2",scope="public",owner="ops",at="2026-11-29T01:00:00Z",evidence_sha="a"*64,environment="SCENARIO")
        self.assertEqual(d.discover(db,**kw),"a")
        self.assertEqual(d.discover(db,**{**kw,"ident":"b"}),"a")
        fix=dict(owner="ops",at=kw["at"],root_cause_sha="a"*64,fix_sha="b"*64,prevention_sha="c"*64)
        d.corrective(db,"a",**fix)
        close=dict(reviewer="aud",at=kw["at"],evidence_sha="d"*64,scope="public",result="PASS",environment="SCENARIO")
        with self.assertRaises(ValueError):d.close_fixture(db,"a",**{**close,"reviewer":"ops"})
        d.discover(db,**{**kw,"ident":"b"})
        with self.assertRaises(ValueError):d.close_fixture(db,"a",**close)
        d.corrective(db,"a",**fix)
        self.assertFalse(d.close_fixture(db,"a",**close)["reactivation_authorized"])
        self.assertEqual(d.discover(db,**{**kw,"ident":"c"}),"c")
        self.assertEqual(db.execute("SELECT prior_id FROM audit_defect_reference WHERE id='c'").fetchone()[0],"a")
        d.discover(db,**{**kw,"ident":"x","fingerprint":"veto","severity":"A4"});d.corrective(db,"x",**fix)
        with self.assertRaises(ValueError):d.close_fixture(db,"x",**close)
