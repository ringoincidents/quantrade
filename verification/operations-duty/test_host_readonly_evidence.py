import unittest,tempfile,sqlite3
from pathlib import Path
from unittest.mock import patch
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

    def test_release_counts_preserve_uncertainty_and_redact_malformed_time(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"s.sqlite"
            db=sqlite3.connect(p)
            db.executescript("""
                CREATE TABLE audit_hq_outbox(state TEXT,body TEXT);
                INSERT INTO audit_hq_outbox VALUES ('READY','PRIVATE'),('DELIVERY_UNKNOWN','PRIVATE');
                CREATE TABLE audit_hq_continuation(approval_ref TEXT);
                INSERT INTO audit_hq_continuation VALUES ('PRIVATE');
                CREATE TABLE duty_reviews(state TEXT);
                INSERT INTO duty_reviews VALUES ('PENDING_GOVERNANCE');
                CREATE TABLE audits(at INTEGER);
                INSERT INTO audits VALUES ('PRIVATE');
                CREATE TABLE public_reports(hour INTEGER);
                INSERT INTO public_reports VALUES ('PRIVATE');
                CREATE TABLE hq_outbox(hour INTEGER,state TEXT);
                INSERT INTO hq_outbox VALUES ('PRIVATE','SENT');
            """)
            db.close()
            before=p.read_bytes()
            self.assertNotIn("audit_hq_ready_rows",h.spool(p))
            out=h.spool(p,release=True)
            self.assertEqual(out["audit_hq_ready_rows"],1)
            self.assertEqual(out["audit_hq_continuation_rows"],1)
            self.assertEqual(out["audit_hq_unknown"],1)
            self.assertEqual(out["pending_reviews"],1)
            self.assertIsNone(out["latest_audit_at"])
            self.assertNotIn("PRIVATE",str(out))
            self.assertEqual(before,p.read_bytes())
            self.assertEqual(list(Path(d).iterdir()),[p])
            Path(str(p)+"-journal").touch()
            self.assertEqual(h.spool(p,release=True)["state"],"UNKNOWN_JOURNAL")

    def test_release_units_exclude_command_and_config_details(self):
        with patch.object(h,"command",return_value="ExecMainStatus=0\nEnvironment=PRIVATE\nExecStartPost=PRIVATE\n") as run:
            self.assertEqual(set(h.units()),set(h.UNITS))
            run.reset_mock()
            out=h.units(release=True)
            self.assertEqual(sum(name.endswith(".timer") for name in out),8)
            self.assertEqual(run.call_count,16)
            self.assertEqual(out["qt-sop-local.service"]["ExecMainStatus"],0)
            self.assertNotIn("PRIVATE",str(out))
            for call in run.call_args_list:
                args=call.args[0]
                self.assertEqual(args[:2],["/usr/bin/systemctl","show"])
                self.assertIn(args[2],h.RELEASE_UNITS)
                self.assertFalse(any(k.startswith(("--property=Environment","--property=ExecStart")) for k in args))
        with patch.object(h,"command",side_effect=PermissionError):
            self.assertEqual(h.units(release=True)["qt-sop-local.service"]["ActiveState"],"unknown")

    def test_release_cli_has_no_arbitrary_paths_and_no_success_inference(self):
        data={"mono":1,"at":1,"cpu":(100,85,0),"net":(100,200),"memory":{}}
        with (patch("sys.argv",["host_readonly_evidence.py","--release","--seconds","1"]),
              patch.object(h,"sample",return_value=data), patch.object(h.time,"sleep"),
              patch.object(h,"units",return_value={"qt-sop-local.service":{"ExecMainStatus":0}}),
              patch.object(h,"spool",return_value={"state":"UNKNOWN"}) as spools,
              patch.object(h,"disk",return_value={}), patch("builtins.print") as output):
            h.main()
        result=h.json.loads(output.call_args.args[0])
        self.assertEqual(spools.call_count,3)
        self.assertEqual(set(result["spools"]),set(h.RELEASE_SPOOLS))
        self.assertFalse(result["publisher_verified"])
        self.assertFalse(result["release_authorized"])
