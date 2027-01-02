import sqlite3,tempfile,threading,unittest
from pathlib import Path
from budget_ledger import candidate_init,candidate_reserve,candidate_settle
class Candidate(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.path=Path(self.tmp.name)/"cost.sqlite"
        self.db=sqlite3.connect(self.path);self.addCleanup(self.db.close);candidate_init(self.db)
    def reserve(self,id,at="2026-11-02T12:00:00+09:00",amount=300000,**kw):
        return candidate_reserve(self.db,request_id=id,department=kw.get("department","fundamental"),case_id=kw.get("case",id),event_id=kw.get("event",id),max_micro_usd=amount,at=at,environment=kw.get("env","SCENARIO"))
    def test_accrual_and_authority(self):
        with self.assertRaisesRegex(ValueError,"CANDIDATE_ONLY"):self.reserve("real",env="LIVE")
        with self.assertRaisesRegex(ValueError,"BUDGET"):self.reserve("a","2026-11-01T12:00:00+09:00")
        self.assertFalse(self.reserve("a")["external_call_authorized"])
        self.assertTrue(self.reserve("a")["replayed"])
        self.assertEqual(candidate_settle(self.db,"a",actual_micro_usd=100000,receipt_sha="a"*64),"REPORTED")
        self.assertEqual(candidate_settle(self.db,"a",actual_micro_usd=100000,receipt_sha="a"*64),"REPORTED")
        self.reserve("b",amount=200000)
    def test_unknown_freezes_even_next_month(self):
        self.reserve("a");self.assertEqual(candidate_settle(self.db,"a"),"UNKNOWN")
        with self.assertRaisesRegex(ValueError,"UNRECONCILED"):self.reserve("b","2026-12-31T12:00:00+09:00")
    def test_event_and_case(self):
        self.reserve("a","2026-11-10T01:00:00+09:00",event="x",case="c")
        with self.assertRaisesRegex(ValueError,"COOLDOWN"):self.reserve("b","2026-11-10T06:59:00+09:00",event="x",case="c")
        self.reserve("b","2026-11-10T07:00:00+09:00",event="x",case="c")
        self.reserve("c","2026-11-10T13:00:00+09:00",event="x",case="c")
        with self.assertRaisesRegex(ValueError,"CASE_LIMIT"):self.reserve("d","2026-11-11T13:00:00+09:00",case="c")
    def test_month_boundary(self):
        self.reserve("a","2026-11-30T12:00:00+09:00",amount=1000000)
        with self.assertRaisesRegex(ValueError,"BUDGET"):self.reserve("b","2026-12-01T12:00:00+09:00",amount=300000)
    def test_concurrent_reservation(self):
        barrier=threading.Barrier(2);results=[]
        def run(id):
            db=sqlite3.connect(self.path,timeout=5)
            try:
                barrier.wait()
                candidate_reserve(db,request_id=id,department="fundamental",case_id=id,event_id=id,max_micro_usd=300000,at="2026-11-02T12:00:00+09:00",environment="SCENARIO")
                results.append("OK")
            except ValueError:results.append("BLOCKED")
            finally:db.close()
        threads=[threading.Thread(target=run,args=(x,)) for x in ("a","b")]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertCountEqual(results,["OK","BLOCKED"])
