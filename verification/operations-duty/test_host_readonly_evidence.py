import unittest,tempfile,sqlite3
from pathlib import Path
import host_readonly_evidence as h
class Evidence(unittest.TestCase):
    def test_parse_and_interval(self):
        self.assertEqual(h.memory("MemTotal: 1000 kB\nMemAvailable: 500 kB\n")["MemAvailable"],512000)
        self.assertEqual(h.cpu("cpu 10 0 5 80 5 0 0 0 0 0"),(100,85,0))
        a={"mono":0,"cpu":(100,85,0),"net":(100,200),"memory":{}}
        b={"mono":10,"cpu":(200,165,2),"net":(110,240),"memory":{}}
        v=h.delta(a,b);self.assertEqual(v["cpu_busy_pct"],20);self.assertEqual(v["tx_bytes"],40)
    def test_readonly_spool(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"s.sqlite"
            db=sqlite3.connect(p)
            db.execute("CREATE TABLE hq_outbox(hour INTEGER,state TEXT,secret TEXT)")
            db.execute("INSERT INTO hq_outbox VALUES(123,'DELIVERY_UNKNOWN','DO_NOT_EXPORT')")
            db.commit();db.close();before=p.read_bytes()
            out=h.spool(p);self.assertEqual(out["hq_unknown"],1)
            self.assertNotIn("DO_NOT_EXPORT",str(out));self.assertEqual(before,p.read_bytes())
            (Path(str(p)+"-wal")).touch();self.assertEqual(h.spool(p)["state"],"UNKNOWN_WAL")
