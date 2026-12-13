import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from quantrade.workbench import local_report
import test_ui_authenticated


class ReportSheet(unittest.TestCase):
    def test_owner_only_private_report_and_storage_loss(self):
        office = test_ui_authenticated.AuthUI()
        office.setUp()
        self.addCleanup(office.tearDown)
        route = "/workspace/detail?path=%2Freports"
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, QT_ENTRY_REPORT_ENABLED="1"):
            folder = Path(directory)
            office.server.manual_db = folder / "manual.sqlite"
            doc = local_report.demo()
            doc["quotes"][0]["source"] = "<em>fixture</em>"
            result = local_report.evaluate(doc)
            local_report.save_run(folder, doc, result, local_report.utcnow())
            self.assertEqual(office.request(route)[0], 401)
            office.login()
            def sheet():
                status, headers, body = office.request(route)
                self.assertEqual(status, 200)
                self.assertIn("no-store", headers["Cache-Control"])
                return json.loads(body)["html"]
            self.assertIn("발행 상태", sheet())
            local_report.publish_run(folder, result["run_id"])
            html = sheet()
            for text in ("REVIEW", "WAIT", "BLOCKED", "합성 시험", "&lt;em&gt;fixture", "기준 80", "2026-11-27"):
                self.assertIn(text, html)
            self.assertNotIn("<em>fixture", html)
            self.assertIn("종가 검토 보고서", office.request("/workspace?space=office")[2])
            office.server.require_encrypted = True
            self.assertIn("암호화 확인", sheet())
            self.assertNotIn("DEMO_A", sheet())
            with patch.dict(os.environ, QT_ENTRY_REPORT_ENABLED="0"):
                self.assertNotIn("종가 검토 ·", sheet())


class LocalPreflight(unittest.TestCase):
    def test_sibling_gate_and_read_only_receipt(self):
        import entry_report
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            manual=folder/"manual.sqlite"
            doc=local_report.demo()
            result=local_report.evaluate(doc)
            local_report.save_run(folder,doc,result,local_report.utcnow())
            local_report.publish_run(folder,result["run_id"])
            db=folder/"runs.sqlite3"
            before=db.read_bytes()
            now=int(datetime.now(timezone.utc).timestamp())
            class Gate:
                def __init__(self,denied=None):
                    self.denied=denied
                    self.checked=[]
                def check(self,path):
                    self.checked.append(Path(path))
                    return {"private_access":Path(path)!=self.denied}
            env={"QT_MANUAL_PORTFOLIO_ENABLED":"1","QT_ENTRY_REPORT_ENABLED":"1",
                 "QT_MANUAL_PORTFOLIO_DB":str(manual),"QT_PRIVATE_STORAGE_ACCEPTED":"1"}
            gate=Gate()
            with patch("storage_layout.runtime_gate",return_value=gate):
                receipt=entry_report.preflight(env,now)
                self.assertEqual(receipt["state"],"SYNTHETIC_ONLY")
                self.assertTrue(receipt["report_verified"])
                self.assertFalse(receipt["deployment_authorized"])
                self.assertFalse(receipt["trade_authorized"])
                self.assertEqual(gate.checked,[manual,db,manual,db])
                self.assertNotIn(str(folder),json.dumps(receipt))
                self.assertNotIn("DEMO_A",json.dumps(receipt))
            for denied in (manual,db):
                class ChangingGate(Gate):
                    def check(self,path):
                        if len(self.checked)==2:
                            self.denied=denied
                        return super().check(path)
                with patch("storage_layout.runtime_gate",return_value=ChangingGate()):
                    receipt=entry_report.preflight(env,now)
                    self.assertFalse(receipt["storage_verified"])
                    self.assertFalse(receipt["report_verified"])
                html=entry_report.panel(manual,now,private_gate=ChangingGate())
                self.assertIn("BLOCKED",html)
                self.assertNotIn("DEMO_A",html)
            gate=Gate(db)
            with patch("storage_layout.runtime_gate",return_value=gate), patch.object(entry_report,"detached_report") as read:
                self.assertEqual(entry_report.preflight(env,now)["state"],"BLOCKED")
                self.assertIn("BLOCKED",entry_report.panel(manual,now,private_gate=gate))
                read.assert_not_called()
            self.assertEqual(db.read_bytes(),before)
            self.assertEqual(entry_report.preflight({},now)["state"],"FEATURE_DISABLED")
            self.assertEqual(entry_report.preflight(dict(env,QT_STAGE_A_PULL_ENABLED="1"),now)["state"],"STAGE_A_PRIVATE_DATA_PROHIBITED")
            with patch("storage_layout.runtime_gate",return_value=None):
                self.assertEqual(entry_report.preflight(env,now)["state"],"MOUNT_GATE_UNAVAILABLE")
            with patch("storage_layout.runtime_gate",return_value=Gate()):
                sidecar=Path(str(db)+"-wal")
                sidecar.touch()
                try:
                    self.assertEqual(entry_report.preflight(env,now)["state"],"STORE_BUSY_OR_WAL")
                    html=entry_report.panel(manual,now,private_gate=Gate())
                    self.assertIn("BLOCKED",html)
                    self.assertNotIn("DEMO_A",html)
                finally:
                    sidecar.unlink()
            self.assertEqual(db.read_bytes(),before)

    def test_concurrent_wal_switch_never_opens_live_database(self):
        import entry_report
        import sqlite3
        from datetime import datetime, timezone
        from contextlib import closing
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            manual=folder/"manual.sqlite"
            doc=local_report.demo()
            result=local_report.evaluate(doc)
            local_report.save_run(folder,doc,result,local_report.utcnow())
            local_report.publish_run(folder,result["run_id"])
            db=folder/"runs.sqlite3"
            now=int(datetime.now(timezone.utc).timestamp())
            env={"QT_MANUAL_PORTFOLIO_ENABLED":"1","QT_ENTRY_REPORT_ENABLED":"1",
                 "QT_MANUAL_PORTFOLIO_DB":str(manual),"QT_PRIVATE_STORAGE_ACCEPTED":"1"}
            class Gate:
                def check(self,path):
                    return {"private_access":True}
            original=entry_report.read_latest_connection
            def switch(con):
                # Reproduce another connection changing mode AFTER the probe
                # has copied the rollback-mode image.
                with closing(sqlite3.connect(db)) as writer:
                    self.assertEqual(writer.execute("PRAGMA journal_mode=WAL").fetchone()[0],"wal")
                self.assertFalse(entry_report.sidecars(db))
                return original(con)
            with patch("storage_layout.runtime_gate",return_value=Gate()), patch.object(entry_report,"read_latest_connection",side_effect=switch):
                receipt=entry_report.preflight(env,now)
                self.assertEqual(receipt["state"],"STORE_CHANGED")
                self.assertFalse(receipt["report_verified"])
            self.assertFalse(entry_report.sidecars(db))
            with patch("storage_layout.runtime_gate",return_value=Gate()):
                self.assertEqual(entry_report.preflight(env,now)["state"],"STORE_FORMAT_UNVERIFIED")
            self.assertFalse(entry_report.sidecars(db))
